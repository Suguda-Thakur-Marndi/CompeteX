"""Configurable FX conversion providers with source and timestamp provenance."""

from __future__ import annotations

import contextlib
import json
import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx
from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.core.config import Settings

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class ExchangeRateQuote:
    """Point-in-time currency conversion quote with full source attribution."""

    base_currency: str
    quote_currency: str
    rate: Decimal | None
    fx_source: str | None
    rate_timestamp: datetime | None
    is_available: bool
    unavailable_reason: str | None = None


class BaseExchangeRateProvider(ABC):
    """Abstract interface for non-hardcoded FX conversion providers."""

    @abstractmethod
    async def get_rate(
        self,
        *,
        from_currency: str,
        to_currency: str,
    ) -> ExchangeRateQuote:
        """Return conversion multiplier: amount_in_to = amount_in_from * rate."""


class DisabledExchangeRateProvider(BaseExchangeRateProvider):
    """Marks cross-currency conversion unavailable when FX is disabled."""

    async def get_rate(
        self,
        *,
        from_currency: str,
        to_currency: str,
    ) -> ExchangeRateQuote:
        src = from_currency.strip().upper()
        dst = to_currency.strip().upper()
        if src == dst:
            return ExchangeRateQuote(
                base_currency=src,
                quote_currency=dst,
                rate=Decimal("1.00000000"),
                fx_source="identity",
                rate_timestamp=datetime.now(UTC),
                is_available=True,
            )
        return ExchangeRateQuote(
            base_currency=src,
            quote_currency=dst,
            rate=None,
            fx_source=None,
            rate_timestamp=None,
            is_available=False,
            unavailable_reason="FX conversion provider is disabled.",
        )


class ConfiguredExchangeRateProvider(BaseExchangeRateProvider):
    """Resolves runtime operator-configured JSON FX rates without static rates in code.

    Expected JSON schema (FX_RATES_JSON):
      {
        "source": "Corporate Treasury Feed",
        "timestamp": "2026-12-14T00:00:00Z",
        "base": "USD",
        "rates": {"EUR": "0.92", "INR": "84.50", "GBP": "0.79"}
      }
    """

    def __init__(self, raw_json: str) -> None:
        self._source = "Configured FX Feed"
        self._timestamp: datetime | None = None
        self._base = "USD"
        self._rates_from_base: dict[str, Decimal] = {}
        self._parse_config(raw_json)

    def _parse_config(self, raw_json: str) -> None:
        cleaned = (raw_json or "").strip()
        if not cleaned:
            return
        try:
            payload = json.loads(cleaned)
        except json.JSONDecodeError:
            logger.warning("Invalid FX_RATES_JSON payload; configured FX rates unavailable")
            return
        if not isinstance(payload, dict):
            return

        if isinstance(payload.get("source"), str) and payload["source"].strip():
            self._source = payload["source"].strip()[:120]

        raw_ts = payload.get("timestamp")
        if isinstance(raw_ts, str) and raw_ts.strip():
            try:
                parsed_ts = datetime.fromisoformat(raw_ts.strip().replace("Z", "+00:00"))
                self._timestamp = (
                    parsed_ts.replace(tzinfo=UTC)
                    if parsed_ts.tzinfo is None
                    else parsed_ts.astimezone(UTC)
                )
            except ValueError:
                self._timestamp = None
        if self._timestamp is None:
            self._timestamp = datetime.now(UTC)

        base = str(payload.get("base") or "USD").strip().upper()
        if len(base) == 3 and base.isalpha():
            self._base = base
        self._rates_from_base[self._base] = Decimal("1")

        raw_rates = payload.get("rates")
        if isinstance(raw_rates, dict):
            for k, v in raw_rates.items():
                code = str(k).strip().upper()
                if len(code) != 3 or not code.isalpha():
                    continue
                try:
                    rate = Decimal(str(v))
                except (InvalidOperation, ValueError):
                    continue
                if rate > Decimal("0"):
                    self._rates_from_base[code] = rate

    async def get_rate(
        self,
        *,
        from_currency: str,
        to_currency: str,
    ) -> ExchangeRateQuote:
        src = from_currency.strip().upper()
        dst = to_currency.strip().upper()
        if src == dst:
            return ExchangeRateQuote(
                base_currency=src,
                quote_currency=dst,
                rate=Decimal("1.00000000"),
                fx_source="identity",
                rate_timestamp=datetime.now(UTC),
                is_available=True,
            )

        if src in self._rates_from_base and dst in self._rates_from_base:
            rate = (self._rates_from_base[dst] / self._rates_from_base[src]).quantize(
                Decimal("0.00000001")
            )
            return ExchangeRateQuote(
                base_currency=src,
                quote_currency=dst,
                rate=rate,
                fx_source=self._source,
                rate_timestamp=self._timestamp,
                is_available=True,
            )

        return ExchangeRateQuote(
            base_currency=src,
            quote_currency=dst,
            rate=None,
            fx_source=None,
            rate_timestamp=None,
            is_available=False,
            unavailable_reason=(
                f"Configured FX table does not contain conversion pair {src}->{dst}."
            ),
        )


class FrankfurterExchangeRateProvider(BaseExchangeRateProvider):
    """Fetches public European Central Bank reference rates via Frankfurter API."""

    def __init__(
        self,
        *,
        base_url: str = "https://api.frankfurter.dev/v1",
        timeout_seconds: float = 5.0,
        cache_ttl_seconds: int = 3600,
        redis_client: Redis | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout = max(1.0, float(timeout_seconds))
        self._cache_ttl = max(60, int(cache_ttl_seconds))
        self._redis = redis_client
        self._transport = transport
        self._memory_cache: dict[tuple[str, str], tuple[datetime, ExchangeRateQuote]] = {}

    async def get_rate(
        self,
        *,
        from_currency: str,
        to_currency: str,
    ) -> ExchangeRateQuote:
        src = from_currency.strip().upper()
        dst = to_currency.strip().upper()
        if src == dst:
            return ExchangeRateQuote(
                base_currency=src,
                quote_currency=dst,
                rate=Decimal("1.00000000"),
                fx_source="identity",
                rate_timestamp=datetime.now(UTC),
                is_available=True,
            )

        cache_key = (src, dst)
        now = datetime.now(UTC)
        cached = self._memory_cache.get(cache_key)
        if cached and cached[0] > now:
            return cached[1]

        if self._redis is not None:
            redis_key = f"competex:fx:{src}:{dst}"
            try:
                raw_cached = await self._redis.get(redis_key)
                if raw_cached:
                    parsed = json.loads(str(raw_cached))
                    quote = ExchangeRateQuote(
                        base_currency=src,
                        quote_currency=dst,
                        rate=Decimal(str(parsed["rate"])),
                        fx_source=str(parsed["fx_source"]),
                        rate_timestamp=datetime.fromisoformat(str(parsed["rate_timestamp"])),
                        is_available=True,
                    )
                    self._memory_cache[cache_key] = (
                        now + timedelta(seconds=self._cache_ttl),
                        quote,
                    )
                    return quote
            except (RedisError, OSError, ValueError, KeyError):
                pass

        try:
            async with httpx.AsyncClient(
                timeout=self._timeout,
                transport=self._transport,
            ) as client:
                resp = await client.get(
                    f"{self._base_url}/latest",
                    params={"base": src, "symbols": dst},
                )
                resp.raise_for_status()
                payload: dict[str, Any] = resp.json()
        except Exception as exc:
            logger.warning("Frankfurter FX lookup failed (%s->%s): %s", src, dst, exc)
            return ExchangeRateQuote(
                base_currency=src,
                quote_currency=dst,
                rate=None,
                fx_source="ECB / Frankfurter API",
                rate_timestamp=None,
                is_available=False,
                unavailable_reason=f"Live FX lookup failed: {type(exc).__name__}",
            )

        rates = payload.get("rates") if isinstance(payload, dict) else None
        raw_val = rates.get(dst) if isinstance(rates, dict) else None
        if raw_val is None:
            return ExchangeRateQuote(
                base_currency=src,
                quote_currency=dst,
                rate=None,
                fx_source="ECB / Frankfurter API",
                rate_timestamp=None,
                is_available=False,
                unavailable_reason=f"Currency pair {src}->{dst} not returned by ECB/Frankfurter.",
            )

        rate = Decimal(str(raw_val)).quantize(Decimal("0.00000001"))
        rate_ts = now
        raw_date = payload.get("date")
        if isinstance(raw_date, str) and raw_date.strip():
            try:
                parsed_date = date.fromisoformat(raw_date.strip())
                rate_ts = datetime(
                    parsed_date.year,
                    parsed_date.month,
                    parsed_date.day,
                    16,
                    0,
                    tzinfo=UTC,
                )
            except ValueError:
                pass

        quote = ExchangeRateQuote(
            base_currency=src,
            quote_currency=dst,
            rate=rate,
            fx_source="ECB / Frankfurter API",
            rate_timestamp=rate_ts,
            is_available=True,
        )
        self._memory_cache[cache_key] = (now + timedelta(seconds=self._cache_ttl), quote)
        if self._redis is not None:
            with contextlib.suppress(RedisError, OSError):
                await self._redis.setex(
                    f"competex:fx:{src}:{dst}",
                    self._cache_ttl,
                    json.dumps(
                        {
                            "rate": str(quote.rate),
                            "fx_source": quote.fx_source,
                            "rate_timestamp": rate_ts.isoformat(),
                        }
                    ),
                )
        return quote


class CompositeExchangeRateProvider(BaseExchangeRateProvider):
    """Chains configured FX overrides ahead of live provider fallback."""

    def __init__(self, providers: list[BaseExchangeRateProvider]) -> None:
        self._providers = providers

    async def get_rate(
        self,
        *,
        from_currency: str,
        to_currency: str,
    ) -> ExchangeRateQuote:
        last_quote: ExchangeRateQuote | None = None
        for provider in self._providers:
            quote = await provider.get_rate(from_currency=from_currency, to_currency=to_currency)
            if quote.is_available and quote.rate is not None:
                return quote
            last_quote = quote
        return last_quote or ExchangeRateQuote(
            base_currency=from_currency.strip().upper(),
            quote_currency=to_currency.strip().upper(),
            rate=None,
            fx_source=None,
            rate_timestamp=None,
            is_available=False,
            unavailable_reason="No configured exchange-rate provider produced a quote.",
        )


def build_exchange_rate_provider(
    settings: Settings,
    *,
    redis_client: Redis | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> BaseExchangeRateProvider:
    """Construct the active FX provider according to runtime Settings."""
    mode = settings.fx_provider_mode
    if mode == "disabled":
        return DisabledExchangeRateProvider()
    if mode == "configured":
        return ConfiguredExchangeRateProvider(settings.fx_rates_json)
    if mode == "frankfurter":
        return FrankfurterExchangeRateProvider(
            base_url=settings.fx_frankfurter_base_url,
            timeout_seconds=settings.fx_timeout_seconds,
            cache_ttl_seconds=settings.fx_cache_ttl_seconds,
            redis_client=redis_client,
            transport=transport,
        )

    # Auto mode: honor runtime configured table first, then live ECB/Frankfurter API
    providers: list[BaseExchangeRateProvider] = []
    if (settings.fx_rates_json or "").strip():
        providers.append(ConfiguredExchangeRateProvider(settings.fx_rates_json))
    providers.append(
        FrankfurterExchangeRateProvider(
            base_url=settings.fx_frankfurter_base_url,
            timeout_seconds=settings.fx_timeout_seconds,
            cache_ttl_seconds=settings.fx_cache_ttl_seconds,
            redis_client=redis_client,
            transport=transport,
        )
    )
    return CompositeExchangeRateProvider(providers)
