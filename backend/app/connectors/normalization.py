"""Unified normalization layer preserving raw provider payloads and provenance origins."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from app.analytics.currency_conversion import round_monetary_amount
from app.collectors.base import ExtractedProductCandidate
from app.collectors.normalization.currency_normalizer import CurrencyNormalizer
from app.collectors.normalization.product_normalizer import ProductNormalizer
from app.connectors.contracts import NormalizedReviewRecord, ProvenanceOrigin


@dataclass(frozen=True, slots=True)
class NormalizedPriceEnvelope:
    """Normalized Decimal price paired cleanly with raw provider input & provenance."""

    decimal_price: Decimal
    original_decimal_price: Decimal | None
    currency_code: str
    availability: str
    is_discounted: bool
    raw_value: str
    provenance_origin: ProvenanceOrigin


class UnifiedNormalizationPipeline:
    """Standardizes products, merchants, prices, and reviews without overwriting raw evidence."""

    TRANSFORMATION_VERSION = "phase8-norm-v1.0"

    def __init__(self) -> None:
        self._product_normalizer = ProductNormalizer()

    def normalize_product(
        self,
        candidate: ExtractedProductCandidate,
        *,
        provenance_origin: ProvenanceOrigin,
    ) -> ExtractedProductCandidate:
        """Normalize candidate fields in-place while retaining raw_attributes & origin metadata."""
        raw_snapshot = {
            "raw_title": candidate.title,
            "raw_brand": candidate.brand,
            "raw_gtin": candidate.gtin,
            "raw_sku": candidate.sku,
            "raw_availability": candidate.availability,
            "raw_prices": [
                {
                    "raw_price": str(p.raw_price),
                    "currency_code": p.currency_code,
                    "availability": p.availability,
                }
                for p in candidate.prices
            ],
        }
        normalized = self._product_normalizer.normalize(candidate)
        if isinstance(normalized.raw_attributes, dict):
            normalized.raw_attributes.setdefault("_phase8_original", raw_snapshot)
            normalized.raw_attributes["provenance_origin"] = provenance_origin.value
            normalized.raw_attributes["transformation_version"] = self.TRANSFORMATION_VERSION
        return normalized

    @staticmethod
    def normalize_price(
        raw_amount: Decimal | str | float | int,
        *,
        currency_code: str,
        raw_original_amount: Decimal | str | float | int | None = None,
        availability: str | None = None,
        provenance_origin: ProvenanceOrigin = ProvenanceOrigin.DIRECTLY_OBSERVED,
    ) -> NormalizedPriceEnvelope | None:
        """Parse & round monetary price via ISO-4217 rules without fabricating zero prices."""
        try:
            parsed = CurrencyNormalizer.parse_decimal_amount(raw_amount)
        except ValueError:
            return None
        try:
            curr = CurrencyNormalizer.resolve_currency_code(currency_code, fallback_country="US")
        except ValueError:
            curr = "USD"
        rounded = round_monetary_amount(parsed, curr)
        orig_parsed: Decimal | None = None
        if raw_original_amount is not None:
            try:
                orig_parsed = CurrencyNormalizer.parse_decimal_amount(raw_original_amount)
            except ValueError:
                orig_parsed = None
        orig_rounded = round_monetary_amount(orig_parsed, curr) if orig_parsed is not None else None
        avail = ProductNormalizer._normalize_availability(availability) or "unknown"
        is_disc = orig_rounded is not None and orig_rounded > rounded
        return NormalizedPriceEnvelope(
            decimal_price=rounded,
            original_decimal_price=orig_rounded,
            currency_code=curr,
            availability=avail,
            is_discounted=is_disc,
            raw_value=str(raw_amount),
            provenance_origin=provenance_origin,
        )

    @staticmethod
    def normalize_review(record: NormalizedReviewRecord) -> NormalizedReviewRecord:
        """Enforce non-fabrication and PII boundary rules on ingested reviews."""
        if not record.text_access_permitted:
            record.review_text = None
            record.review_title = None
        else:
            if record.review_text is not None:
                record.review_text = " ".join(record.review_text.split()).strip() or None
            if record.review_title is not None:
                record.review_title = " ".join(record.review_title.split()).strip() or None
        if record.language:
            record.language = record.language.strip().lower()[:16] or None
        return record
