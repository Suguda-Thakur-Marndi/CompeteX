"""Deterministic Decimal currency conversion engine with ISO-4217 validation and provenance."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import TYPE_CHECKING, Any, Literal
from uuid import UUID

if TYPE_CHECKING:
    from app.analytics.fx_provider import BaseExchangeRateProvider, ExchangeRateQuote

ZERO_DECIMAL_CURRENCIES: frozenset[str] = frozenset(
    {
        "BIF",
        "CLP",
        "DJF",
        "GNF",
        "ISK",
        "JPY",
        "KMF",
        "KRW",
        "PYG",
        "RWF",
        "UGX",
        "VND",
        "VUV",
        "XAF",
        "XOF",
        "XPF",
    }
)

THREE_DECIMAL_CURRENCIES: frozenset[str] = frozenset(
    {
        "BHD",
        "IQD",
        "JOD",
        "KWD",
        "LYD",
        "OMR",
        "TND",
    }
)

ANALYTICS_SCALE = Decimal("0.0001")
FallbackPolicy = Literal["strict", "prior_available"]


def validate_currency_code(code: str) -> str:
    """Validate and normalize a strict 3-letter uppercase ISO-4217 currency code."""
    if not isinstance(code, str):
        raise ValueError("Currency code must be a string.")
    cleaned = code.strip().upper()
    if len(cleaned) != 3 or not cleaned.isascii() or not cleaned.isalpha():
        raise ValueError(f"Invalid ISO-4217 currency code: {code!r}")
    return cleaned


def validate_positive_finite_rate(value: Any) -> Decimal:
    """Validate that an exchange rate is finite, positive Decimal without binary float drift."""
    if isinstance(value, bool) or value is None:
        raise ValueError(f"Invalid exchange rate value: {value!r}")
    try:
        dec = value if isinstance(value, Decimal) else Decimal(str(value).strip())
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError(f"Non-numeric exchange rate value: {value!r}") from exc
    if not dec.is_finite() or dec <= Decimal("0"):
        raise ValueError(f"Exchange rate must be positive and finite, got {value!r}")
    return dec


def validate_monetary_amount(
    amount: Any,
    *,
    allow_zero: bool = True,
    allow_negative: bool = False,
) -> Decimal:
    """Validate monetary input using Decimal arithmetic."""
    if isinstance(amount, bool) or amount is None:
        raise ValueError(f"Invalid monetary amount: {amount!r}")
    try:
        dec = amount if isinstance(amount, Decimal) else Decimal(str(amount).strip())
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError(f"Non-numeric monetary amount: {amount!r}") from exc
    if not dec.is_finite():
        raise ValueError(f"Monetary amount must be finite, got {amount!r}")
    if not allow_negative and dec < Decimal("0"):
        raise ValueError(f"Monetary amount cannot be negative: {dec}")
    if not allow_zero and dec == Decimal("0"):
        raise ValueError("Monetary amount cannot be zero.")
    return dec


def get_currency_decimal_places(currency_code: str) -> int:
    """Return standard ISO-4217 minor-unit decimal places for a validated currency."""
    code = validate_currency_code(currency_code)
    if code in ZERO_DECIMAL_CURRENCIES:
        return 0
    if code in THREE_DECIMAL_CURRENCIES:
        return 3
    return 2


def round_monetary_amount(
    amount: Decimal,
    currency_code: str,
    *,
    decimal_places: int | None = None,
) -> Decimal:
    """Round a Decimal monetary amount using ISO currency precision and ROUND_HALF_UP."""
    if not isinstance(amount, Decimal) or not amount.is_finite():
        raise ValueError(f"Cannot round non-finite Decimal amount: {amount!r}")
    places = (
        get_currency_decimal_places(currency_code)
        if decimal_places is None
        else max(0, int(decimal_places))
    )
    quantizer = Decimal("1") if places == 0 else Decimal(f"1e-{places}")
    return amount.quantize(quantizer, rounding=ROUND_HALF_UP)


@dataclass(frozen=True, slots=True)
class ConversionResult:
    """Auditable Decimal conversion output retaining full FX provenance and fallback state."""

    original_amount: Decimal
    original_currency: str
    target_currency: str
    converted_amount: Decimal | None
    converted_amount_analytics: Decimal | None
    currency_decimal_places: int
    exchange_rate: Decimal | None
    observation_date: date | None
    rate_timestamp: datetime | None
    fx_source: str | None
    rate_type: str | None
    provider_key: str | None
    api_version: str | None
    provider_attribution: tuple[dict[str, Any], ...] | None
    conversion_status: Literal["native", "converted", "unavailable"]
    fallback_applied: bool
    fallback_policy: FallbackPolicy
    fallback_reason: str | None
    unavailable_reason: str | None
    exchange_rate_observation_id: UUID | None = None


def apply_exchange_rate_quote(
    *,
    amount: Any,
    from_currency: str,
    to_currency: str,
    quote: ExchangeRateQuote,
    requested_date: date | None = None,
    fallback_policy: FallbackPolicy = "strict",
    allow_zero: bool = True,
    allow_negative: bool = False,
) -> ConversionResult:
    """Deterministically apply an ExchangeRateQuote with validation and date-policy guards."""
    orig_amt = validate_monetary_amount(
        amount, allow_zero=allow_zero, allow_negative=allow_negative
    )
    src = validate_currency_code(from_currency)
    dst = validate_currency_code(to_currency)
    places = get_currency_decimal_places(dst)

    if src == dst:
        return ConversionResult(
            original_amount=orig_amt,
            original_currency=src,
            target_currency=dst,
            converted_amount=round_monetary_amount(orig_amt, dst, decimal_places=places),
            converted_amount_analytics=orig_amt.quantize(ANALYTICS_SCALE, rounding=ROUND_HALF_UP),
            currency_decimal_places=places,
            exchange_rate=Decimal("1.00000000"),
            observation_date=quote.observation_date or requested_date,
            rate_timestamp=quote.rate_timestamp,
            fx_source="identity",
            rate_type="identity",
            provider_key="identity",
            api_version="identity",
            provider_attribution=None,
            conversion_status="native",
            fallback_applied=False,
            fallback_policy=fallback_policy,
            fallback_reason=None,
            unavailable_reason=None,
            exchange_rate_observation_id=None,
        )

    if not quote.is_available or quote.rate is None:
        return ConversionResult(
            original_amount=orig_amt,
            original_currency=src,
            target_currency=dst,
            converted_amount=None,
            converted_amount_analytics=None,
            currency_decimal_places=places,
            exchange_rate=None,
            observation_date=quote.observation_date,
            rate_timestamp=quote.rate_timestamp,
            fx_source=quote.fx_source,
            rate_type=quote.rate_type,
            provider_key=quote.provider_key,
            api_version=quote.api_version,
            provider_attribution=quote.provider_attribution,
            conversion_status="unavailable",
            fallback_applied=quote.fallback_applied,
            fallback_policy=fallback_policy,
            fallback_reason=quote.fallback_reason,
            unavailable_reason=quote.unavailable_reason
            or f"Exchange rate unavailable for {src}->{dst}.",
            exchange_rate_observation_id=quote.exchange_rate_observation_id,
        )

    rate = validate_positive_finite_rate(quote.rate)

    fallback_applied = quote.fallback_applied
    fallback_reason = quote.fallback_reason

    # Never silently apply today's/future FX rates to historical price observations.
    if requested_date is not None and quote.observation_date is not None:
        if quote.observation_date > requested_date and quote.rate_type != "configured":
            return ConversionResult(
                original_amount=orig_amt,
                original_currency=src,
                target_currency=dst,
                converted_amount=None,
                converted_amount_analytics=None,
                currency_decimal_places=places,
                exchange_rate=None,
                observation_date=quote.observation_date,
                rate_timestamp=quote.rate_timestamp,
                fx_source=quote.fx_source,
                rate_type=quote.rate_type,
                provider_key=quote.provider_key,
                api_version=quote.api_version,
                provider_attribution=quote.provider_attribution,
                conversion_status="unavailable",
                fallback_applied=False,
                fallback_policy=fallback_policy,
                fallback_reason=None,
                unavailable_reason=(
                    f"Historical FX date mismatch: requested {requested_date.isoformat()}, "
                    f"got future quote date {quote.observation_date.isoformat()}."
                ),
                exchange_rate_observation_id=quote.exchange_rate_observation_id,
            )
        if quote.observation_date < requested_date and quote.rate_type != "configured":
            if fallback_policy == "strict":
                return ConversionResult(
                    original_amount=orig_amt,
                    original_currency=src,
                    target_currency=dst,
                    converted_amount=None,
                    converted_amount_analytics=None,
                    currency_decimal_places=places,
                    exchange_rate=None,
                    observation_date=quote.observation_date,
                    rate_timestamp=quote.rate_timestamp,
                    fx_source=quote.fx_source,
                    rate_type=quote.rate_type,
                    provider_key=quote.provider_key,
                    api_version=quote.api_version,
                    provider_attribution=quote.provider_attribution,
                    conversion_status="unavailable",
                    fallback_applied=False,
                    fallback_policy=fallback_policy,
                    fallback_reason=None,
                    unavailable_reason=(
                        f"Exact historical FX rate unavailable for {requested_date.isoformat()} "
                        f"(closest prior date {quote.observation_date.isoformat()} "
                        f"under strict policy)."
                    ),
                    exchange_rate_observation_id=quote.exchange_rate_observation_id,
                )
            fallback_applied = True
            fallback_reason = (
                f"Explicit prior_available policy used FX observation date "
                f"{quote.observation_date.isoformat()} for {requested_date.isoformat()}."
            )

    raw_converted = orig_amt * rate
    rounded_converted = round_monetary_amount(raw_converted, dst, decimal_places=places)
    analytics_converted = raw_converted.quantize(ANALYTICS_SCALE, rounding=ROUND_HALF_UP)

    return ConversionResult(
        original_amount=orig_amt,
        original_currency=src,
        target_currency=dst,
        converted_amount=rounded_converted,
        converted_amount_analytics=analytics_converted,
        currency_decimal_places=places,
        exchange_rate=rate,
        observation_date=quote.observation_date,
        rate_timestamp=quote.rate_timestamp,
        fx_source=quote.fx_source,
        rate_type=quote.rate_type,
        provider_key=quote.provider_key,
        api_version=quote.api_version,
        provider_attribution=quote.provider_attribution,
        conversion_status="converted",
        fallback_applied=fallback_applied,
        fallback_policy=fallback_policy,
        fallback_reason=fallback_reason,
        unavailable_reason=None,
        exchange_rate_observation_id=quote.exchange_rate_observation_id,
    )


class CurrencyConversionEngine:
    """High-level conversion orchestrator validating inputs and enforcing FX provenance."""

    def __init__(
        self,
        *,
        fx_provider: BaseExchangeRateProvider,
        fallback_policy: FallbackPolicy = "strict",
    ) -> None:
        self.fx_provider = fx_provider
        self.fallback_policy: FallbackPolicy = fallback_policy

    async def convert(
        self,
        *,
        amount: Any,
        from_currency: str,
        to_currency: str,
        observation_date: date | None = None,
        provider: str | None = None,
        providers: list[str] | str | None = None,
        expand_providers: bool = False,
        fallback_policy: FallbackPolicy | None = None,
        allow_zero: bool = True,
        allow_negative: bool = False,
        raise_on_validation_error: bool = False,
    ) -> ConversionResult:
        """Convert monetary amount using historical/latest quote with Decimal accuracy."""
        policy = fallback_policy or self.fallback_policy
        try:
            validated_amt = validate_monetary_amount(
                amount, allow_zero=allow_zero, allow_negative=allow_negative
            )
            src = validate_currency_code(from_currency)
            dst = validate_currency_code(to_currency)
        except ValueError as exc:
            if raise_on_validation_error:
                raise
            return ConversionResult(
                original_amount=Decimal("0"),
                original_currency=str(from_currency).strip().upper()[:12],
                target_currency=str(to_currency).strip().upper()[:12],
                converted_amount=None,
                converted_amount_analytics=None,
                currency_decimal_places=2,
                exchange_rate=None,
                observation_date=observation_date,
                rate_timestamp=None,
                fx_source=None,
                rate_type=None,
                provider_key=None,
                api_version=None,
                provider_attribution=None,
                conversion_status="unavailable",
                fallback_applied=False,
                fallback_policy=policy,
                fallback_reason=None,
                unavailable_reason=str(exc),
                exchange_rate_observation_id=None,
            )

        quote = await self.fx_provider.get_rate(
            from_currency=src,
            to_currency=dst,
            observation_date=observation_date,
            provider=provider,
            providers=providers,
            expand_providers=expand_providers,
            fallback_policy=policy,
        )
        return apply_exchange_rate_quote(
            amount=validated_amt,
            from_currency=src,
            to_currency=dst,
            quote=quote,
            requested_date=observation_date,
            fallback_policy=policy,
            allow_zero=allow_zero,
            allow_negative=allow_negative,
        )
