"""Country metadata, locale-aware decimal parsing, and currency preservation."""

import re
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation

_NUMBER_FRAGMENT_RE = re.compile(r"[-+]?[\d.,\s\u00a0]+")


@dataclass(frozen=True, slots=True)
class CountryMarketProfile:
    """Canonical country and currency attributes for supported markets."""

    country_code: str
    name: str
    currency_code: str
    default_locale: str


DEFAULT_COUNTRY_PROFILES: dict[str, CountryMarketProfile] = {
    "IN": CountryMarketProfile("IN", "India", "INR", "en-IN"),
    "US": CountryMarketProfile("US", "United States", "USD", "en-US"),
    "GB": CountryMarketProfile("GB", "United Kingdom", "GBP", "en-GB"),
    "DE": CountryMarketProfile("DE", "Germany", "EUR", "de-DE"),
}

CURRENCY_SYMBOL_MAP: dict[str, str] = {
    "₹": "INR",
    "RS": "INR",
    "RS.": "INR",
    "INR": "INR",
    "$": "USD",
    "US$": "USD",
    "USD": "USD",
    "£": "GBP",
    "GBP": "GBP",
    "€": "EUR",
    "EUR": "EUR",
}


@dataclass(frozen=True, slots=True)
class NormalizedPrice:
    """Decimal-safe price representation retaining original currency and FX state."""

    price_amount: Decimal
    original_price_amount: Decimal | None
    currency_code: str
    normalized_currency_code: str | None
    normalized_price_amount: Decimal | None
    exchange_rate_used: Decimal | None
    exchange_rate_timestamp: datetime | None
    conversion_status: str


class CurrencyNormalizer:
    """Parses locale-formatted prices into Decimal without fabricating FX rates."""

    def __init__(self, *, target_currency: str | None = None) -> None:
        self.target_currency = target_currency.strip().upper() if target_currency else None

    @staticmethod
    def resolve_currency_code(
        raw_currency: str | None, *, fallback_country: str | None = None
    ) -> str:
        """Resolve an ISO 4217 currency code from symbols or ISO strings."""
        if raw_currency:
            cleaned = raw_currency.strip().upper()
            if cleaned in CURRENCY_SYMBOL_MAP:
                return CURRENCY_SYMBOL_MAP[cleaned]
            if len(cleaned) == 3 and cleaned.isalpha():
                return cleaned
        if fallback_country:
            profile = DEFAULT_COUNTRY_PROFILES.get(fallback_country.strip().upper())
            if profile:
                return profile.currency_code
        raise ValueError(f"Unsupported or missing currency identifier: {raw_currency!r}")

    @staticmethod
    def parse_decimal_amount(
        raw_value: Decimal | str | float | int,
        *,
        locale: str | None = None,
    ) -> Decimal:
        """Parse numeric or locale-formatted price strings into a 4-dp quantized Decimal."""
        if isinstance(raw_value, Decimal):
            return raw_value.quantize(Decimal("0.0001"))
        if isinstance(raw_value, (int, float)):
            return Decimal(str(raw_value)).quantize(Decimal("0.0001"))

        text = str(raw_value).strip()
        match = _NUMBER_FRAGMENT_RE.search(text)
        if not match:
            raise ValueError(f"Unable to extract numeric price from {raw_value!r}")

        token = match.group(0).replace("\u00a0", "").replace(" ", "")
        normalized_token = CurrencyNormalizer._normalize_separators(token, locale=locale)
        try:
            return Decimal(normalized_token).quantize(Decimal("0.0001"))
        except InvalidOperation as exc:
            raise ValueError(f"Invalid decimal value {raw_value!r}") from exc

    @staticmethod
    def _normalize_separators(token: str, *, locale: str | None = None) -> str:
        has_comma = "," in token
        has_dot = "." in token

        if has_comma and has_dot:
            # Whichever separator appears last is the decimal separator.
            if token.rfind(",") > token.rfind("."):
                return token.replace(".", "").replace(",", ".")
            return token.replace(",", "")

        if has_comma and not has_dot:
            parts = token.split(",")
            # European decimal comma (e.g., "19,95" or "2,5") vs thousands comma ("1,299")
            if len(parts) == 2 and (
                len(parts[1]) in (1, 2) or (locale and locale.startswith("de"))
            ):
                return token.replace(",", ".")
            return token.replace(",", "")

        if has_dot and token.count(".") > 1:
            # Multiple dots indicate thousands separators (e.g., "1.299.000")
            return token.replace(".", "")

        return token

    def normalize(
        self,
        *,
        raw_price: Decimal | str | float | int,
        raw_original_price: Decimal | str | float | int | None,
        raw_currency: str | None,
        country_code: str | None = None,
        locale: str | None = None,
    ) -> NormalizedPrice:
        """Normalize monetary values while preserving original currency and FX unavailability."""
        resolved_locale = locale
        if resolved_locale is None and country_code:
            profile = DEFAULT_COUNTRY_PROFILES.get(country_code.strip().upper())
            resolved_locale = profile.default_locale if profile else None

        currency_code = self.resolve_currency_code(raw_currency, fallback_country=country_code)
        amount = self.parse_decimal_amount(raw_price, locale=resolved_locale)
        original_amount = (
            self.parse_decimal_amount(raw_original_price, locale=resolved_locale)
            if raw_original_price is not None
            else None
        )

        if self.target_currency and self.target_currency == currency_code:
            return NormalizedPrice(
                price_amount=amount,
                original_price_amount=original_amount,
                currency_code=currency_code,
                normalized_currency_code=currency_code,
                normalized_price_amount=amount,
                exchange_rate_used=Decimal("1.00000000"),
                exchange_rate_timestamp=None,
                conversion_status="native",
            )

        if self.target_currency and self.target_currency != currency_code:
            # No exchange-rate provider is configured in Phase 2; retain original currency.
            return NormalizedPrice(
                price_amount=amount,
                original_price_amount=original_amount,
                currency_code=currency_code,
                normalized_currency_code=None,
                normalized_price_amount=None,
                exchange_rate_used=None,
                exchange_rate_timestamp=None,
                conversion_status="unavailable",
            )

        return NormalizedPrice(
            price_amount=amount,
            original_price_amount=original_amount,
            currency_code=currency_code,
            normalized_currency_code=currency_code,
            normalized_price_amount=amount,
            exchange_rate_used=Decimal("1.00000000"),
            exchange_rate_timestamp=None,
            conversion_status="native",
        )
