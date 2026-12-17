"""Frankfurter v2 and configured FX providers with Redis, PG persistence, and retries."""

from __future__ import annotations

import asyncio
import json
import logging
import random
from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any, Literal
from uuid import UUID

import httpx
from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.analytics.currency_conversion import (
    FallbackPolicy,
    validate_currency_code,
    validate_positive_finite_rate,
)
from app.core.config import Settings
from app.models.exchange_rate import ExchangeRateObservation

logger = logging.getLogger(__name__)

RATE_SCALE = Decimal("0.00000001")
_NON_RETRYABLE_STATUS_CODES = frozenset({400, 404, 422})


class FrankfurterApiError(RuntimeError):
    """Raised only when callers explicitly request exceptions from Frankfurter v2 client methods."""

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True, slots=True)
class FrankfurterCurrencyMeta:
    """Currency metadata returned by Frankfurter v2 GET /currencies."""

    iso_code: str
    iso_numeric: str | None
    name: str
    symbol: str | None
    currency_type: str | None
    start_date: date | None
    end_date: date | None


@dataclass(frozen=True, slots=True)
class FrankfurterProviderMeta:
    """Data provider metadata returned by Frankfurter v2 GET /providers."""

    key: str
    name: str
    country_code: str | None
    rate_type: str | None
    pivot_currency: str | None
    data_url: str | None
    terms_url: str | None
    start_date: date | None
    end_date: date | None
    publish_cadence: str | None
    frequency: str | None
    currencies: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ExchangeRateQuote:
    """Point-in-time or historical currency conversion quote with full v2 source attribution."""

    base_currency: str
    quote_currency: str
    rate: Decimal | None
    fx_source: str | None
    rate_timestamp: datetime | None
    is_available: bool
    unavailable_reason: str | None = None
    observation_date: date | None = None
    provider_key: str = "blended"
    rate_type: str = "blended"
    api_version: str = "v2"
    provider_attribution: tuple[dict[str, Any], ...] | None = None
    freshness_status: str = "fresh"
    fallback_applied: bool = False
    fallback_reason: str | None = None
    exchange_rate_observation_id: UUID | None = None
    http_status: int | None = None


def _parse_iso_date(raw: Any) -> date | None:
    if isinstance(raw, date) and not isinstance(raw, datetime):
        return raw
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        return date.fromisoformat(raw.strip()[:10])
    except ValueError:
        return None


def _date_to_ecb_utc(obs_date: date | None) -> datetime | None:
    if obs_date is None:
        return None
    return datetime(obs_date.year, obs_date.month, obs_date.day, 16, 0, tzinfo=UTC)


def _quantize_rate(rate: Decimal) -> Decimal:
    scaled = rate.quantize(RATE_SCALE, rounding=ROUND_HALF_UP)
    return rate if scaled <= Decimal("0") else scaled


def _format_v2_source(*, provider_key: str, rate_type: str) -> str:
    if rate_type == "provider_specific" and provider_key:
        if provider_key.upper() == "ECB":
            return "ECB / Frankfurter API v2"
        return f"{provider_key} / Frankfurter API v2"
    return "Frankfurter API v2 (Blended)"


def _normalize_providers_arg(providers: list[str] | str | None) -> tuple[str, ...]:
    if not providers:
        return ()
    if isinstance(providers, str):
        items = [p.strip().upper() for p in providers.split(",") if p.strip()]
    else:
        items = [str(p).strip().upper() for p in providers if str(p).strip()]
    return tuple(dict.fromkeys(items))


class BaseExchangeRateProvider(ABC):
    """Abstract interface for non-hardcoded FX conversion providers."""

    @abstractmethod
    async def get_rate(
        self,
        *,
        from_currency: str,
        to_currency: str,
        observation_date: date | None = None,
        provider: str | None = None,
        providers: list[str] | str | None = None,
        expand_providers: bool = False,
        fallback_policy: FallbackPolicy | None = None,
    ) -> ExchangeRateQuote:
        """Return conversion multiplier: amount_in_to = amount_in_from * rate."""


class DisabledExchangeRateProvider(BaseExchangeRateProvider):
    """Marks cross-currency conversion unavailable when FX is disabled."""

    async def get_rate(
        self,
        *,
        from_currency: str,
        to_currency: str,
        observation_date: date | None = None,
        provider: str | None = None,
        providers: list[str] | str | None = None,
        expand_providers: bool = False,
        fallback_policy: FallbackPolicy | None = None,
    ) -> ExchangeRateQuote:
        _ = (provider, providers, expand_providers, fallback_policy)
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
                observation_date=observation_date or datetime.now(UTC).date(),
                provider_key="identity",
                rate_type="identity",
                api_version="identity",
            )
        return ExchangeRateQuote(
            base_currency=src,
            quote_currency=dst,
            rate=None,
            fx_source=None,
            rate_timestamp=None,
            is_available=False,
            unavailable_reason="FX conversion provider is disabled.",
            observation_date=observation_date,
            provider_key="disabled",
            rate_type="disabled",
            api_version="none",
        )


class ConfiguredExchangeRateProvider(BaseExchangeRateProvider):
    """Resolves runtime operator-configured JSON FX rates without static rates in code.

    Expected JSON schema (FX_RATES_JSON):
      {
        "source": "Corporate Treasury Feed",
        "timestamp": "2026-12-14T00:00:00Z",
        "base": "USD",
        "rates": {"EUR": "0.92", "INR": "84.50", "GBP": "0.79"},
        "historical_rates": {
          "2026-12-01": {"EUR": "0.91"}
        }
      }
    """

    def __init__(self, raw_json: str) -> None:
        self._source = "Configured FX Feed"
        self._timestamp: datetime | None = None
        self._base = "USD"
        self._rates_from_base: dict[str, Decimal] = {}
        self._historical_rates: dict[date, dict[str, Decimal]] = {}
        self._parse_config(raw_json)

    def _parse_rate_map(self, raw_rates: Any) -> dict[str, Decimal]:
        out: dict[str, Decimal] = {self._base: Decimal("1")}
        if not isinstance(raw_rates, dict):
            return out
        for k, v in raw_rates.items():
            try:
                code = validate_currency_code(str(k))
                rate = validate_positive_finite_rate(v)
            except ValueError:
                continue
            out[code] = rate
        return out

    def _parse_config(self, raw_json: str) -> None:
        cleaned = (raw_json or "").strip()
        if not cleaned:
            return
        try:
            payload = json.loads(cleaned, parse_float=Decimal)
        except json.JSONDecodeError:
            logger.warning("Invalid FX_RATES_JSON payload; configured FX rates unavailable")
            return
        if not isinstance(payload, dict):
            return

        if isinstance(payload.get("source"), str) and payload["source"].strip():
            self._source = payload["source"].strip()[:160]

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

        try:
            self._base = validate_currency_code(str(payload.get("base") or "USD"))
        except ValueError:
            self._base = "USD"
        self._rates_from_base = self._parse_rate_map(payload.get("rates"))

        raw_hist = payload.get("historical_rates")
        if isinstance(raw_hist, dict):
            for date_str, table in raw_hist.items():
                parsed_date = _parse_iso_date(date_str)
                if parsed_date is not None:
                    self._historical_rates[parsed_date] = self._parse_rate_map(table)

    async def get_rate(
        self,
        *,
        from_currency: str,
        to_currency: str,
        observation_date: date | None = None,
        provider: str | None = None,
        providers: list[str] | str | None = None,
        expand_providers: bool = False,
        fallback_policy: FallbackPolicy | None = None,
    ) -> ExchangeRateQuote:
        _ = (provider, providers, expand_providers)
        try:
            src = validate_currency_code(from_currency)
            dst = validate_currency_code(to_currency)
        except ValueError as exc:
            return ExchangeRateQuote(
                base_currency=from_currency.strip().upper()[:12],
                quote_currency=to_currency.strip().upper()[:12],
                rate=None,
                fx_source=None,
                rate_timestamp=None,
                is_available=False,
                unavailable_reason=str(exc),
                observation_date=observation_date,
                provider_key="configured",
                rate_type="configured",
                api_version="configured",
            )

        if src == dst:
            return ExchangeRateQuote(
                base_currency=src,
                quote_currency=dst,
                rate=Decimal("1.00000000"),
                fx_source="identity",
                rate_timestamp=datetime.now(UTC),
                is_available=True,
                observation_date=observation_date or datetime.now(UTC).date(),
                provider_key="identity",
                rate_type="identity",
                api_version="identity",
            )

        active_table = self._rates_from_base
        eff_date = observation_date or (self._timestamp.date() if self._timestamp else None)
        eff_ts = self._timestamp

        if observation_date is not None and self._historical_rates:
            if observation_date in self._historical_rates:
                active_table = self._historical_rates[observation_date]
                eff_date = observation_date
                eff_ts = _date_to_ecb_utc(observation_date)
            elif fallback_policy == "prior_available":
                earlier = [d for d in self._historical_rates if d < observation_date]
                if not earlier:
                    return ExchangeRateQuote(
                        base_currency=src,
                        quote_currency=dst,
                        rate=None,
                        fx_source=self._source,
                        rate_timestamp=None,
                        is_available=False,
                        unavailable_reason=(
                            f"No configured historical FX rate on or before "
                            f"{observation_date.isoformat()}."
                        ),
                        observation_date=observation_date,
                        provider_key="configured",
                        rate_type="configured",
                        api_version="configured",
                    )
                chosen = max(earlier)
                active_table = self._historical_rates[chosen]
                eff_date = chosen
                eff_ts = _date_to_ecb_utc(chosen)
            else:
                return ExchangeRateQuote(
                    base_currency=src,
                    quote_currency=dst,
                    rate=None,
                    fx_source=self._source,
                    rate_timestamp=None,
                    is_available=False,
                    unavailable_reason=(
                        f"Configured historical FX table lacks exact date "
                        f"{observation_date.isoformat()}."
                    ),
                    observation_date=observation_date,
                    provider_key="configured",
                    rate_type="configured",
                    api_version="configured",
                )

        if src in active_table and dst in active_table:
            rate = _quantize_rate(active_table[dst] / active_table[src])
            return ExchangeRateQuote(
                base_currency=src,
                quote_currency=dst,
                rate=rate,
                fx_source=self._source,
                rate_timestamp=eff_ts,
                is_available=True,
                observation_date=eff_date,
                provider_key="configured",
                rate_type="configured",
                api_version="configured",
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
            observation_date=eff_date,
            provider_key="configured",
            rate_type="configured",
            api_version="configured",
        )


class FrankfurterExchangeRateProvider(BaseExchangeRateProvider):
    """Async Frankfurter API v2 client with Decimal parsing, Redis/PG caching, and retries."""

    def __init__(
        self,
        *,
        base_url: str = "https://api.frankfurter.dev/v2",
        timeout_seconds: float = 10.0,
        cache_ttl_seconds: int = 3600,
        historical_cache_ttl_seconds: int = 2592000,
        metadata_cache_ttl_seconds: int = 86400,
        providers: str | list[str] | None = None,
        max_retries: int = 2,
        historical_fallback_policy: FallbackPolicy = "strict",
        redis_client: Redis | None = None,
        session_factory: async_sessionmaker[AsyncSession] | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        sleep_fn: Callable[[float], Any] | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout = max(1.0, float(timeout_seconds))
        self._cache_ttl = max(60, int(cache_ttl_seconds))
        self._historical_cache_ttl = max(300, int(historical_cache_ttl_seconds))
        self._metadata_cache_ttl = max(300, int(metadata_cache_ttl_seconds))
        self._default_providers = _normalize_providers_arg(providers)
        self._max_retries = max(0, int(max_retries))
        self._historical_fallback_policy: FallbackPolicy = historical_fallback_policy
        self._redis = redis_client
        self._session_factory = session_factory
        self._transport = transport
        self._sleep = sleep_fn or asyncio.sleep

        self._memory_cache: dict[str, tuple[datetime, ExchangeRateQuote]] = {}
        self._currencies_mem: tuple[datetime, list[FrankfurterCurrencyMeta]] | None = None
        self._providers_mem: tuple[datetime, list[FrankfurterProviderMeta]] | None = None
        self._inflight_locks: dict[str, asyncio.Lock] = {}

    def _get_lock(self, key: str) -> asyncio.Lock:
        if len(self._inflight_locks) > 1024:
            idle = [k for k, lk in self._inflight_locks.items() if not lk.locked()]
            for k in idle[:512]:
                self._inflight_locks.pop(k, None)
        lock = self._inflight_locks.get(key)
        if lock is None:
            lock = asyncio.Lock()
            self._inflight_locks[key] = lock
        return lock

    def _resolve_provider_ctx(
        self,
        *,
        provider: str | None = None,
        providers: list[str] | str | None = None,
    ) -> tuple[str | None, tuple[str, ...], str, str]:
        if provider and provider.strip():
            clean_p = provider.strip().upper()
            return clean_p, (clean_p,), clean_p, "provider_specific"
        norm_list = _normalize_providers_arg(providers) or self._default_providers
        if len(norm_list) == 1:
            return None, norm_list, norm_list[0], "provider_specific"
        if len(norm_list) > 1:
            joined = ",".join(norm_list)
            return None, norm_list, joined, "provider_specific"
        return None, (), "blended", "blended"

    async def _request_json(
        self,
        path: str,
        *,
        params: dict[str, str] | None = None,
    ) -> tuple[Any | None, int | None, str | None]:
        url = f"{self._base_url}{path}"
        last_status: int | None = None
        last_error: str | None = None

        async with httpx.AsyncClient(
            timeout=self._timeout,
            transport=self._transport,
        ) as client:
            for attempt in range(self._max_retries + 1):
                try:
                    resp = await client.get(url, params=params)
                except httpx.TimeoutException:
                    last_error = f"Frankfurter v2 request timed out after {self._timeout:.1f}s."
                    if attempt < self._max_retries:
                        backoff = min(0.2 * (2**attempt) + random.uniform(0.0, 0.15), 4.0)
                        await self._sleep(backoff)
                        continue
                    return None, None, last_error
                except httpx.HTTPError as exc:
                    last_error = f"Frankfurter v2 transport error: {exc.__class__.__name__}"
                    if attempt < self._max_retries:
                        backoff = min(0.2 * (2**attempt) + random.uniform(0.0, 0.15), 4.0)
                        await self._sleep(backoff)
                        continue
                    return None, None, last_error

                last_status = resp.status_code
                if resp.status_code == 200:
                    try:
                        payload = json.loads(resp.text, parse_float=Decimal)
                        return payload, 200, None
                    except (ValueError, InvalidOperation):
                        return None, 200, "Frankfurter v2 returned invalid JSON payload."

                safe_detail = self._extract_error_detail(resp)
                if resp.status_code in _NON_RETRYABLE_STATUS_CODES or (
                    400 <= resp.status_code < 500 and resp.status_code != 429
                ):
                    msg = f"Frankfurter v2 returned HTTP {resp.status_code}"
                    if safe_detail:
                        msg = f"{msg}: {safe_detail}"
                    return None, resp.status_code, msg

                if resp.status_code == 429:
                    last_error = "Frankfurter v2 rate limited (HTTP 429)."
                    if attempt < self._max_retries:
                        retry_after = self._parse_retry_after(resp.headers.get("Retry-After"))
                        delay = (
                            retry_after
                            if retry_after is not None
                            else min(0.35 * (2**attempt) + random.uniform(0.0, 0.2), 5.0)
                        )
                        await self._sleep(delay)
                        continue
                    return None, 429, last_error

                if resp.status_code >= 500:
                    last_error = f"Frankfurter v2 server error (HTTP {resp.status_code})."
                    if attempt < self._max_retries:
                        backoff = min(0.2 * (2**attempt) + random.uniform(0.0, 0.15), 4.0)
                        await self._sleep(backoff)
                        continue
                    return None, resp.status_code, last_error

        return None, last_status, last_error or "Frankfurter v2 request failed."

    @staticmethod
    def _extract_error_detail(resp: httpx.Response) -> str | None:
        try:
            body = resp.json()
        except ValueError:
            return None
        if isinstance(body, dict):
            msg = body.get("message") or body.get("detail") or body.get("error")
            if isinstance(msg, str) and msg.strip():
                return msg.strip()[:160]
        return None

    @staticmethod
    def _parse_retry_after(raw: str | None) -> float | None:
        if not raw or not raw.strip():
            return None
        try:
            sec = float(raw.strip())
            if sec >= 0:
                return min(max(sec, 0.05), 5.0)
        except ValueError:
            return None
        return None

    def _parse_rate_item(
        self,
        item: Any,
        *,
        expected_base: str | None = None,
        provider_key: str = "blended",
        rate_type: str = "blended",
        requested_date: date | None = None,
        fallback_applied: bool = False,
        fallback_reason: str | None = None,
    ) -> ExchangeRateQuote | None:
        if not isinstance(item, dict):
            return None
        raw_base = item.get("base") or expected_base
        raw_quote = item.get("quote")
        raw_rate = item.get("rate")
        raw_date = item.get("date")
        if not raw_base or not raw_quote or raw_rate is None:
            return None
        try:
            src = validate_currency_code(str(raw_base))
            dst = validate_currency_code(str(raw_quote))
            rate = _quantize_rate(validate_positive_finite_rate(raw_rate))
        except ValueError:
            return None

        obs_date = _parse_iso_date(raw_date) or requested_date
        obs_ts = _date_to_ecb_utc(obs_date) or datetime.now(UTC)
        attribution: tuple[dict[str, Any], ...] | None = None
        raw_provs = item.get("providers")
        if isinstance(raw_provs, list):
            parsed_attrs: list[dict[str, Any]] = []
            for p_entry in raw_provs:
                if not isinstance(p_entry, dict):
                    continue
                p_rate = p_entry.get("rate")
                parsed_attrs.append(
                    {
                        "key": str(p_entry.get("key") or ""),
                        "date": str(p_entry.get("date") or ""),
                        "rate": str(p_rate) if p_rate is not None else None,
                        "excluded": bool(p_entry.get("excluded", False)),
                    }
                )
            attribution = tuple(parsed_attrs)

        freshness = "historical" if requested_date is not None else "fresh"
        return ExchangeRateQuote(
            base_currency=src,
            quote_currency=dst,
            rate=rate,
            fx_source=_format_v2_source(provider_key=provider_key, rate_type=rate_type),
            rate_timestamp=obs_ts,
            is_available=True,
            observation_date=obs_date,
            provider_key=provider_key,
            rate_type=rate_type,
            api_version="v2",
            provider_attribution=attribution,
            freshness_status=freshness,
            fallback_applied=fallback_applied,
            fallback_reason=fallback_reason,
            http_status=200,
        )

    @staticmethod
    def _serialize_quote(quote: ExchangeRateQuote) -> str:
        return json.dumps(
            {
                "base_currency": quote.base_currency,
                "quote_currency": quote.quote_currency,
                "rate": str(quote.rate) if quote.rate is not None else None,
                "fx_source": quote.fx_source,
                "rate_timestamp": (
                    quote.rate_timestamp.isoformat() if quote.rate_timestamp else None
                ),
                "is_available": quote.is_available,
                "unavailable_reason": quote.unavailable_reason,
                "observation_date": (
                    quote.observation_date.isoformat() if quote.observation_date else None
                ),
                "provider_key": quote.provider_key,
                "rate_type": quote.rate_type,
                "api_version": quote.api_version,
                "provider_attribution": list(quote.provider_attribution)
                if quote.provider_attribution is not None
                else None,
                "freshness_status": quote.freshness_status,
                "fallback_applied": quote.fallback_applied,
                "fallback_reason": quote.fallback_reason,
                "exchange_rate_observation_id": (
                    str(quote.exchange_rate_observation_id)
                    if quote.exchange_rate_observation_id
                    else None
                ),
                "http_status": quote.http_status,
            }
        )

    @staticmethod
    def _deserialize_quote(raw_payload: Any) -> ExchangeRateQuote | None:
        try:
            text = (
                raw_payload.decode("utf-8") if isinstance(raw_payload, bytes) else str(raw_payload)
            )
            data = json.loads(text)
            if not isinstance(data, dict) or not data.get("is_available") or not data.get("rate"):
                return None
            rate_dec = validate_positive_finite_rate(data["rate"])
            obs_ts = (
                datetime.fromisoformat(data["rate_timestamp"])
                if data.get("rate_timestamp")
                else None
            )
            obs_date = _parse_iso_date(data.get("observation_date"))
            raw_attr = data.get("provider_attribution")
            attr_tuple = tuple(raw_attr) if isinstance(raw_attr, list) else None
            obs_uuid = (
                UUID(str(data["exchange_rate_observation_id"]))
                if data.get("exchange_rate_observation_id")
                else None
            )
            return ExchangeRateQuote(
                base_currency=str(data["base_currency"]),
                quote_currency=str(data["quote_currency"]),
                rate=rate_dec,
                fx_source=data.get("fx_source"),
                rate_timestamp=obs_ts,
                is_available=True,
                observation_date=obs_date,
                provider_key=str(data.get("provider_key") or "blended"),
                rate_type=str(data.get("rate_type") or "blended"),
                api_version=str(data.get("api_version") or "v2"),
                provider_attribution=attr_tuple,
                freshness_status=str(data.get("freshness_status") or "fresh"),
                fallback_applied=bool(data.get("fallback_applied", False)),
                fallback_reason=data.get("fallback_reason"),
                exchange_rate_observation_id=obs_uuid,
                http_status=data.get("http_status"),
            )
        except (ValueError, TypeError, KeyError, InvalidOperation):
            return None

    async def _db_lookup_rate(
        self,
        *,
        src: str,
        dst: str,
        obs_date: date,
        provider_key: str,
        rate_type: str,
        require_attribution: bool,
    ) -> ExchangeRateQuote | None:
        if self._session_factory is None:
            return None
        try:
            async with self._session_factory() as session:
                stmt = select(ExchangeRateObservation).where(
                    ExchangeRateObservation.base_currency == src,
                    ExchangeRateObservation.quote_currency == dst,
                    ExchangeRateObservation.observation_date == obs_date,
                    ExchangeRateObservation.provider_key == provider_key,
                    ExchangeRateObservation.rate_type == rate_type,
                )
                row = (await session.execute(stmt)).scalar_one_or_none()
                if row is None:
                    return None
                if require_attribution and row.provider_attribution is None:
                    return None
                attr_tuple = (
                    tuple(row.provider_attribution)
                    if isinstance(row.provider_attribution, list)
                    else None
                )
                return ExchangeRateQuote(
                    base_currency=row.base_currency,
                    quote_currency=row.quote_currency,
                    rate=_quantize_rate(Decimal(row.rate)),
                    fx_source=row.fx_source,
                    rate_timestamp=_date_to_ecb_utc(row.observation_date) or row.retrieved_at,
                    is_available=True,
                    observation_date=row.observation_date,
                    provider_key=row.provider_key,
                    rate_type=row.rate_type,
                    api_version=row.api_version,
                    provider_attribution=attr_tuple,
                    freshness_status=row.freshness_status,
                    exchange_rate_observation_id=row.id,
                    http_status=200,
                )
        except Exception as exc:
            logger.warning("FX PostgreSQL historical lookup skipped (%s)", exc)
            return None

    async def _db_persist_quotes(self, quotes: list[ExchangeRateQuote]) -> list[ExchangeRateQuote]:
        if self._session_factory is None or not quotes:
            return quotes
        valid_quotes = [
            q
            for q in quotes
            if q.is_available and q.rate is not None and q.observation_date is not None
        ]
        if not valid_quotes:
            return quotes

        now_utc = datetime.now(UTC)
        try:
            async with self._session_factory() as session:
                bind = session.get_bind()
                dialect_name = bind.dialect.name if bind is not None else "postgresql"

                id_map: dict[tuple[str, str, date, str, str], UUID] = {}
                for q in valid_quotes:
                    assert q.observation_date is not None
                    assert q.rate is not None
                    values = {
                        "base_currency": q.base_currency,
                        "quote_currency": q.quote_currency,
                        "rate": q.rate,
                        "observation_date": q.observation_date,
                        "provider_key": q.provider_key,
                        "rate_type": q.rate_type,
                        "fx_source": q.fx_source or "Frankfurter API v2",
                        "api_version": q.api_version,
                        "retrieved_at": now_utc,
                        "provider_attribution": (
                            list(q.provider_attribution)
                            if q.provider_attribution is not None
                            else None
                        ),
                        "freshness_status": q.freshness_status,
                    }
                    if dialect_name == "postgresql":
                        ins = (
                            pg_insert(ExchangeRateObservation)
                            .values(**values)
                            .on_conflict_do_nothing(constraint="uq_fx_obs_pair_date_provider_type")
                        )
                        await session.execute(ins)
                    else:
                        existing = (
                            await session.execute(
                                select(ExchangeRateObservation.id).where(
                                    ExchangeRateObservation.base_currency == q.base_currency,
                                    ExchangeRateObservation.quote_currency == q.quote_currency,
                                    ExchangeRateObservation.observation_date == q.observation_date,
                                    ExchangeRateObservation.provider_key == q.provider_key,
                                    ExchangeRateObservation.rate_type == q.rate_type,
                                )
                            )
                        ).scalar_one_or_none()
                        if existing is None:
                            row = ExchangeRateObservation(**values)
                            session.add(row)
                            await session.flush()

                    row_id = (
                        await session.execute(
                            select(ExchangeRateObservation.id).where(
                                ExchangeRateObservation.base_currency == q.base_currency,
                                ExchangeRateObservation.quote_currency == q.quote_currency,
                                ExchangeRateObservation.observation_date == q.observation_date,
                                ExchangeRateObservation.provider_key == q.provider_key,
                                ExchangeRateObservation.rate_type == q.rate_type,
                            )
                        )
                    ).scalar_one_or_none()
                    if row_id is not None:
                        id_map[
                            (
                                q.base_currency,
                                q.quote_currency,
                                q.observation_date,
                                q.provider_key,
                                q.rate_type,
                            )
                        ] = row_id

                await session.commit()
                enriched: list[ExchangeRateQuote] = []
                for q in quotes:
                    if q.observation_date is not None:
                        k = (
                            q.base_currency,
                            q.quote_currency,
                            q.observation_date,
                            q.provider_key,
                            q.rate_type,
                        )
                        if k in id_map:
                            enriched.append(replace(q, exchange_rate_observation_id=id_map[k]))
                            continue
                    enriched.append(q)
                return enriched
        except Exception as exc:
            logger.warning("FX PostgreSQL persistence skipped (%s)", exc)
            return quotes

    async def get_rate(
        self,
        *,
        from_currency: str,
        to_currency: str,
        observation_date: date | None = None,
        provider: str | None = None,
        providers: list[str] | str | None = None,
        expand_providers: bool = False,
        fallback_policy: FallbackPolicy | None = None,
    ) -> ExchangeRateQuote:
        """Fetch latest or exact historical exchange rate via Frankfurter v2."""
        eff_policy = fallback_policy or self._historical_fallback_policy
        try:
            src = validate_currency_code(from_currency)
            dst = validate_currency_code(to_currency)
        except ValueError as exc:
            return ExchangeRateQuote(
                base_currency=from_currency.strip().upper()[:12],
                quote_currency=to_currency.strip().upper()[:12],
                rate=None,
                fx_source=None,
                rate_timestamp=None,
                is_available=False,
                unavailable_reason=str(exc),
                observation_date=observation_date,
            )

        if src == dst:
            return ExchangeRateQuote(
                base_currency=src,
                quote_currency=dst,
                rate=Decimal("1.00000000"),
                fx_source="identity",
                rate_timestamp=datetime.now(UTC),
                is_available=True,
                observation_date=observation_date or datetime.now(UTC).date(),
                provider_key="identity",
                rate_type="identity",
                api_version="identity",
            )

        provider_path, providers_filter, provider_key, rate_type = self._resolve_provider_ctx(
            provider=provider, providers=providers
        )
        date_token = observation_date.isoformat() if observation_date else "latest"
        attr_token = "exp" if expand_providers else "std"
        cache_key = f"competex:fx:v2:rate:{src}:{dst}:{date_token}:{provider_key}:{attr_token}"
        ttl = (
            self._historical_cache_ttl
            if (observation_date is not None and observation_date < datetime.now(UTC).date())
            else self._cache_ttl
        )

        # Singleflight lock ensures duplicate concurrent requests share one upstream call
        async with self._get_lock(cache_key):
            now_utc = datetime.now(UTC)
            mem_entry = self._memory_cache.get(cache_key)
            if mem_entry is not None:
                cached_at, cached_quote = mem_entry
                if (now_utc - cached_at).total_seconds() < ttl:
                    return cached_quote

            if self._redis is not None:
                try:
                    raw = await self._redis.get(cache_key)
                    if raw:
                        deserialized = self._deserialize_quote(raw)
                        if deserialized is not None:
                            self._memory_cache[cache_key] = (now_utc, deserialized)
                            return deserialized
                except Exception as exc:
                    logger.warning("Redis FX read error (%s); continuing without cache", exc)

            if observation_date is not None:
                db_hit = await self._db_lookup_rate(
                    src=src,
                    dst=dst,
                    obs_date=observation_date,
                    provider_key=provider_key,
                    rate_type=rate_type,
                    require_attribution=expand_providers,
                )
                if db_hit is not None:
                    self._memory_cache[cache_key] = (now_utc, db_hit)
                    if self._redis is not None:
                        try:
                            await self._redis.set(cache_key, self._serialize_quote(db_hit), ex=ttl)
                        except Exception as exc:
                            logger.warning("Redis FX write error (%s)", exc)
                    return db_hit

            quote = await self._fetch_single_rate_from_v2(
                src=src,
                dst=dst,
                observation_date=observation_date,
                provider_path=provider_path,
                providers_filter=providers_filter,
                provider_key=provider_key,
                rate_type=rate_type,
                expand_providers=expand_providers,
                fallback_policy=eff_policy,
            )
            if not quote.is_available:
                return quote

            persisted = await self._db_persist_quotes([quote])
            final_quote = persisted[0]
            self._memory_cache[cache_key] = (now_utc, final_quote)
            if self._redis is not None:
                try:
                    await self._redis.set(cache_key, self._serialize_quote(final_quote), ex=ttl)
                except Exception as exc:
                    logger.warning("Redis FX write error (%s)", exc)
            return final_quote

    async def _fetch_single_rate_from_v2(
        self,
        *,
        src: str,
        dst: str,
        observation_date: date | None,
        provider_path: str | None,
        providers_filter: tuple[str, ...],
        provider_key: str,
        rate_type: str,
        expand_providers: bool,
        fallback_policy: FallbackPolicy,
    ) -> ExchangeRateQuote:
        params: dict[str, str] = {}
        if observation_date is not None:
            params["date"] = observation_date.isoformat()

        if expand_providers:
            path = f"/providers/{provider_path}/rates" if provider_path else "/rates"
            params["base"] = src
            params["quotes"] = dst
            params["expand"] = "providers"
            if not provider_path and providers_filter:
                params["providers"] = ",".join(providers_filter)
        else:
            if provider_path:
                path = f"/providers/{provider_path}/rate/{src}/{dst}"
            else:
                path = f"/rate/{src}/{dst}"
                if providers_filter:
                    params["providers"] = ",".join(providers_filter)

        payload, status_code, err_msg = await self._request_json(path, params=params or None)
        if payload is None:
            return ExchangeRateQuote(
                base_currency=src,
                quote_currency=dst,
                rate=None,
                fx_source=None,
                rate_timestamp=None,
                is_available=False,
                unavailable_reason=err_msg or f"Frankfurter v2 unavailable for {src}->{dst}.",
                observation_date=observation_date,
                provider_key=provider_key,
                rate_type=rate_type,
                http_status=status_code,
            )

        rate_item: Any
        if isinstance(payload, list):
            rate_item = next(
                (
                    row
                    for row in payload
                    if isinstance(row, dict) and str(row.get("quote") or "").upper() == dst
                ),
                payload[0] if payload else None,
            )
        elif isinstance(payload, dict):
            rate_item = payload
        else:
            rate_item = None

        quote = self._parse_rate_item(
            rate_item,
            expected_base=src,
            provider_key=provider_key,
            rate_type=rate_type,
            requested_date=observation_date,
        )
        if quote is None:
            return ExchangeRateQuote(
                base_currency=src,
                quote_currency=dst,
                rate=None,
                fx_source=None,
                rate_timestamp=None,
                is_available=False,
                unavailable_reason=f"Frankfurter v2 response omitted valid rate for {src}->{dst}.",
                observation_date=observation_date,
                provider_key=provider_key,
                rate_type=rate_type,
                http_status=status_code,
            )

        if (
            observation_date is not None
            and quote.observation_date is not None
            and quote.observation_date != observation_date
        ):
            if quote.observation_date > observation_date:
                return ExchangeRateQuote(
                    base_currency=src,
                    quote_currency=dst,
                    rate=None,
                    fx_source=quote.fx_source,
                    rate_timestamp=None,
                    is_available=False,
                    unavailable_reason=(
                        f"Frankfurter v2 returned future date {quote.observation_date.isoformat()} "
                        f"for historical request {observation_date.isoformat()}."
                    ),
                    observation_date=observation_date,
                    provider_key=provider_key,
                    rate_type=rate_type,
                    http_status=status_code,
                )
            if fallback_policy == "strict":
                return ExchangeRateQuote(
                    base_currency=src,
                    quote_currency=dst,
                    rate=None,
                    fx_source=quote.fx_source,
                    rate_timestamp=None,
                    is_available=False,
                    unavailable_reason=(
                        f"Exact historical FX rate for {observation_date.isoformat()} is "
                        f"unavailable (latest prior date {quote.observation_date.isoformat()})."
                    ),
                    observation_date=quote.observation_date,
                    provider_key=provider_key,
                    rate_type=rate_type,
                    http_status=status_code,
                )
            quote = replace(
                quote,
                fallback_applied=True,
                fallback_reason=(
                    f"Prior available rate from {quote.observation_date.isoformat()} applied for "
                    f"{observation_date.isoformat()} under prior_available policy."
                ),
            )

        return quote

    async def get_rates(
        self,
        *,
        base_currency: str = "EUR",
        quote_currencies: list[str] | None = None,
        observation_date: date | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
        provider: str | None = None,
        providers: list[str] | str | None = None,
        group: Literal["week", "month"] | None = None,
        expand_providers: bool = False,
        raise_on_error: bool = False,
    ) -> list[ExchangeRateQuote]:
        """Query GET /rates or GET /providers/{provider}/rates with v2 filters."""
        base = validate_currency_code(base_currency)
        quotes_norm = (
            [validate_currency_code(q) for q in quote_currencies] if quote_currencies else []
        )
        provider_path, providers_filter, provider_key, rate_type = self._resolve_provider_ctx(
            provider=provider, providers=providers
        )

        params: dict[str, str] = {"base": base}
        if quotes_norm:
            params["quotes"] = ",".join(quotes_norm)
        if observation_date is not None:
            params["date"] = observation_date.isoformat()
        if date_from is not None:
            params["from"] = date_from.isoformat()
        if date_to is not None:
            params["to"] = date_to.isoformat()
        if not provider_path and providers_filter:
            params["providers"] = ",".join(providers_filter)
        if group in ("week", "month"):
            params["group"] = group
        if expand_providers:
            params["expand"] = "providers"

        path = f"/providers/{provider_path}/rates" if provider_path else "/rates"
        cache_key = f"competex:fx:v2:rates:{path}:" + ":".join(
            f"{k}={v}" for k, v in sorted(params.items())
        )

        is_hist = observation_date is not None or (
            date_to is not None and date_to < datetime.now(UTC).date()
        )
        ttl = self._historical_cache_ttl if is_hist else self._cache_ttl

        async with self._get_lock(cache_key):
            if self._redis is not None:
                try:
                    raw_cached = await self._redis.get(cache_key)
                    if raw_cached:
                        raw_str = (
                            raw_cached.decode("utf-8")
                            if isinstance(raw_cached, bytes)
                            else raw_cached
                        )
                        items = json.loads(raw_str)
                        if isinstance(items, list):
                            parsed = [
                                q
                                for item in items
                                if (q := self._deserialize_quote(json.dumps(item))) is not None
                            ]
                            if parsed:
                                return parsed
                except Exception as exc:
                    logger.warning("Redis FX batch read error (%s)", exc)

            payload, status_code, err_msg = await self._request_json(path, params=params)
            if payload is None:
                if raise_on_error:
                    raise FrankfurterApiError(
                        err_msg or "Frankfurter v2 /rates failed.", status_code=status_code
                    )
                return []

            if not isinstance(payload, list):
                if raise_on_error:
                    raise FrankfurterApiError(
                        "Frankfurter v2 /rates expected a JSON array.", status_code=status_code
                    )
                return []

            results: list[ExchangeRateQuote] = []
            for row in payload:
                parsed = self._parse_rate_item(
                    row,
                    expected_base=base,
                    provider_key=provider_key,
                    rate_type=rate_type,
                    requested_date=observation_date,
                )
                if parsed is not None:
                    results.append(parsed)

            results = await self._db_persist_quotes(results)
            if self._redis is not None and results:
                try:
                    serialized = json.dumps([json.loads(self._serialize_quote(q)) for q in results])
                    await self._redis.set(cache_key, serialized, ex=ttl)
                except Exception as exc:
                    logger.warning("Redis FX batch write error (%s)", exc)
            return results

    async def get_time_series(
        self,
        *,
        base_currency: str = "EUR",
        quote_currencies: list[str] | None = None,
        date_from: date,
        date_to: date,
        provider: str | None = None,
        providers: list[str] | str | None = None,
        group: Literal["week", "month"] | None = None,
        expand_providers: bool = False,
        raise_on_error: bool = False,
    ) -> list[ExchangeRateQuote]:
        """Convenience wrapper for historical time-series queries GET /rates?from=...&to=..."""
        if date_from > date_to:
            raise ValueError("date_from must be less than or equal to date_to.")
        return await self.get_rates(
            base_currency=base_currency,
            quote_currencies=quote_currencies,
            date_from=date_from,
            date_to=date_to,
            provider=provider,
            providers=providers,
            group=group,
            expand_providers=expand_providers,
            raise_on_error=raise_on_error,
        )

    async def get_currencies(
        self,
        *,
        scope: Literal["all"] | None = None,
        providers: list[str] | str | None = None,
        raise_on_error: bool = False,
    ) -> list[FrankfurterCurrencyMeta]:
        """Fetch supported currencies metadata from GET /currencies."""
        norm_provs = _normalize_providers_arg(providers)
        params: dict[str, str] = {}
        if scope == "all":
            params["scope"] = "all"
        if norm_provs:
            params["providers"] = ",".join(norm_provs)

        use_simple_cache = not params
        cache_key = "competex:fx:v2:currencies:" + (
            "default" if not params else "&".join(f"{k}={v}" for k, v in sorted(params.items()))
        )

        async with self._get_lock(cache_key):
            now_utc = datetime.now(UTC)
            if use_simple_cache and self._currencies_mem is not None:
                ts, cached_list = self._currencies_mem
                if (now_utc - ts).total_seconds() < self._metadata_cache_ttl:
                    return cached_list

            if self._redis is not None:
                try:
                    raw = await self._redis.get(cache_key)
                    if raw:
                        items = json.loads(raw.decode("utf-8") if isinstance(raw, bytes) else raw)
                        parsed = self._parse_currencies_payload(items)
                        if parsed:
                            if use_simple_cache:
                                self._currencies_mem = (now_utc, parsed)
                            return parsed
                except Exception as exc:
                    logger.warning("Redis FX currencies cache error (%s)", exc)

            payload, status_code, err_msg = await self._request_json(
                "/currencies", params=params or None
            )
            if payload is None or not isinstance(payload, list):
                if raise_on_error:
                    raise FrankfurterApiError(
                        err_msg or "Frankfurter v2 /currencies unavailable.",
                        status_code=status_code,
                    )
                return []

            parsed = self._parse_currencies_payload(payload)
            if use_simple_cache and parsed:
                self._currencies_mem = (now_utc, parsed)
            if self._redis is not None and parsed:
                try:
                    await self._redis.set(
                        cache_key, json.dumps(payload, default=str), ex=self._metadata_cache_ttl
                    )
                except Exception as exc:
                    logger.warning("Redis FX currencies cache write error (%s)", exc)
            return parsed

    @staticmethod
    def _parse_currencies_payload(payload: Any) -> list[FrankfurterCurrencyMeta]:
        if not isinstance(payload, list):
            return []
        out: list[FrankfurterCurrencyMeta] = []
        for row in payload:
            if not isinstance(row, dict) or not row.get("iso_code") or not row.get("name"):
                continue
            out.append(
                FrankfurterCurrencyMeta(
                    iso_code=str(row["iso_code"]).strip().upper(),
                    iso_numeric=(
                        str(row["iso_numeric"]).strip()
                        if row.get("iso_numeric") is not None
                        else None
                    ),
                    name=str(row["name"]).strip(),
                    symbol=str(row["symbol"]).strip() if row.get("symbol") is not None else None,
                    currency_type=(
                        str(row["type"]).strip() if row.get("type") is not None else None
                    ),
                    start_date=_parse_iso_date(row.get("start_date")),
                    end_date=_parse_iso_date(row.get("end_date")),
                )
            )
        return out

    async def get_providers(
        self,
        *,
        raise_on_error: bool = False,
    ) -> list[FrankfurterProviderMeta]:
        """Fetch institutional FX data providers metadata from GET /providers."""
        cache_key = "competex:fx:v2:providers"
        async with self._get_lock(cache_key):
            now_utc = datetime.now(UTC)
            if self._providers_mem is not None:
                ts, cached = self._providers_mem
                if (now_utc - ts).total_seconds() < self._metadata_cache_ttl:
                    return cached

            if self._redis is not None:
                try:
                    raw = await self._redis.get(cache_key)
                    if raw:
                        items = json.loads(raw.decode("utf-8") if isinstance(raw, bytes) else raw)
                        parsed = self._parse_providers_payload(items)
                        if parsed:
                            self._providers_mem = (now_utc, parsed)
                            return parsed
                except Exception as exc:
                    logger.warning("Redis FX providers cache error (%s)", exc)

            payload, status_code, err_msg = await self._request_json("/providers")
            if payload is None or not isinstance(payload, list):
                if raise_on_error:
                    raise FrankfurterApiError(
                        err_msg or "Frankfurter v2 /providers unavailable.",
                        status_code=status_code,
                    )
                return []

            parsed = self._parse_providers_payload(payload)
            if parsed:
                self._providers_mem = (now_utc, parsed)
            if self._redis is not None and parsed:
                try:
                    await self._redis.set(
                        cache_key, json.dumps(payload, default=str), ex=self._metadata_cache_ttl
                    )
                except Exception as exc:
                    logger.warning("Redis FX providers cache write error (%s)", exc)
            return parsed

    @staticmethod
    def _parse_providers_payload(payload: Any) -> list[FrankfurterProviderMeta]:
        if not isinstance(payload, list):
            return []
        out: list[FrankfurterProviderMeta] = []
        for row in payload:
            if not isinstance(row, dict) or not row.get("key") or not row.get("name"):
                continue
            currs = tuple(str(c).strip().upper() for c in (row.get("currencies") or []) if c)
            out.append(
                FrankfurterProviderMeta(
                    key=str(row["key"]).strip(),
                    name=str(row["name"]).strip(),
                    country_code=(
                        str(row["country_code"]).strip()
                        if row.get("country_code") is not None
                        else None
                    ),
                    rate_type=(
                        str(row["rate_type"]).strip() if row.get("rate_type") is not None else None
                    ),
                    pivot_currency=(
                        str(row["pivot_currency"]).strip().upper()
                        if row.get("pivot_currency") is not None
                        else None
                    ),
                    data_url=(
                        str(row["data_url"]).strip() if row.get("data_url") is not None else None
                    ),
                    terms_url=(
                        str(row["terms_url"]).strip() if row.get("terms_url") is not None else None
                    ),
                    start_date=_parse_iso_date(row.get("start_date")),
                    end_date=_parse_iso_date(row.get("end_date")),
                    publish_cadence=(
                        str(row["publish_cadence"]).strip()
                        if row.get("publish_cadence") is not None
                        else None
                    ),
                    frequency=(
                        str(row["frequency"]).strip() if row.get("frequency") is not None else None
                    ),
                    currencies=currs,
                )
            )
        return out


class CompositeExchangeRateProvider(BaseExchangeRateProvider):
    """Chains configured FX overrides ahead of live Frankfurter v2 fallback."""

    def __init__(self, providers: list[BaseExchangeRateProvider]) -> None:
        self._providers = providers

    async def get_rate(
        self,
        *,
        from_currency: str,
        to_currency: str,
        observation_date: date | None = None,
        provider: str | None = None,
        providers: list[str] | str | None = None,
        expand_providers: bool = False,
        fallback_policy: FallbackPolicy | None = None,
    ) -> ExchangeRateQuote:
        last_quote: ExchangeRateQuote | None = None
        for fx_prov in self._providers:
            quote = await fx_prov.get_rate(
                from_currency=from_currency,
                to_currency=to_currency,
                observation_date=observation_date,
                provider=provider,
                providers=providers,
                expand_providers=expand_providers,
                fallback_policy=fallback_policy,
            )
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
            observation_date=observation_date,
        )


def build_exchange_rate_provider(
    settings: Settings,
    *,
    redis_client: Redis | None = None,
    session_factory: async_sessionmaker[AsyncSession] | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> BaseExchangeRateProvider:
    """Construct the active FX provider according to runtime Settings."""
    mode = settings.fx_provider_mode
    if mode == "disabled":
        return DisabledExchangeRateProvider()
    if mode == "configured":
        return ConfiguredExchangeRateProvider(settings.fx_rates_json)

    frankfurter = FrankfurterExchangeRateProvider(
        base_url=settings.fx_frankfurter_base_url,
        timeout_seconds=settings.fx_timeout_seconds,
        cache_ttl_seconds=settings.fx_cache_ttl_seconds,
        historical_cache_ttl_seconds=settings.fx_historical_cache_ttl_seconds,
        metadata_cache_ttl_seconds=settings.fx_metadata_cache_ttl_seconds,
        providers=settings.fx_frankfurter_providers or None,
        max_retries=settings.fx_max_retries,
        historical_fallback_policy=settings.fx_historical_fallback_policy,
        redis_client=redis_client,
        session_factory=session_factory,
        transport=transport,
    )
    if mode == "frankfurter":
        return frankfurter

    # Auto mode: honor runtime configured table first, then live Frankfurter v2 API
    chain: list[BaseExchangeRateProvider] = []
    if (settings.fx_rates_json or "").strip():
        chain.append(ConfiguredExchangeRateProvider(settings.fx_rates_json))
    chain.append(frankfurter)
    return CompositeExchangeRateProvider(chain)
