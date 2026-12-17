"""Validation rules for monetary price observations."""

import re
from decimal import Decimal

from app.collectors.base import ExtractedPriceCandidate, ValidationReport
from app.collectors.normalization.currency_normalizer import CurrencyNormalizer, NormalizedPrice
from app.collectors.validation.product_validator import is_valid_http_url
from app.models.product import DataQualityStatus

_CURRENCY_CODE_RE = re.compile(r"^[A-Z]{3}$")


class PriceValidator:
    """Validates numeric, non-negative, currency-attributed price observations."""

    def __init__(self, currency_normalizer: CurrencyNormalizer | None = None) -> None:
        self.currency_normalizer = currency_normalizer or CurrencyNormalizer()

    def validate_and_normalize(
        self,
        candidate: ExtractedPriceCandidate,
        *,
        expected_country: str | None = None,
    ) -> tuple[ValidationReport, NormalizedPrice | None]:
        """Validate price candidate and normalize amount into Decimal."""
        issues: list[str] = []

        if not is_valid_http_url(candidate.source_url):
            issues.append("Invalid price source URL")

        if candidate.observed_at.tzinfo is None:
            issues.append("Price observation timestamp must be timezone-aware (UTC)")

        country = candidate.country_code or expected_country
        if country and len(country.strip()) != 2:
            issues.append(f"Invalid ISO country code: {country}")

        normalized: NormalizedPrice | None = None
        try:
            normalized = self.currency_normalizer.normalize(
                raw_price=candidate.raw_price,
                raw_original_price=candidate.raw_original_price,
                raw_currency=candidate.currency_code,
                country_code=country,
            )
            if not _CURRENCY_CODE_RE.match(normalized.currency_code):
                issues.append(f"Invalid ISO currency code: {normalized.currency_code}")
            if normalized.price_amount < Decimal("0"):
                issues.append("Price cannot be negative")
            if (
                normalized.original_price_amount is not None
                and normalized.original_price_amount < Decimal("0")
            ):
                issues.append("Original price cannot be negative")
        except ValueError as exc:
            issues.append(str(exc))

        if issues or normalized is None:
            return (
                ValidationReport(status=DataQualityStatus.INVALID, is_valid=False, issues=issues),
                None,
            )

        if not candidate.is_verified_market_price:
            provenance_note = candidate.price_provenance or "Community-contributed price sighting"
            return (
                ValidationReport(
                    status=DataQualityStatus.PARTIAL,
                    is_valid=True,
                    issues=[
                        f"{provenance_note}: treated as unverified sighting, not a verified "
                        "retail market price"
                    ],
                ),
                normalized,
            )

        return (
            ValidationReport(status=DataQualityStatus.VALID, is_valid=True, issues=[]),
            normalized,
        )
