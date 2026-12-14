"""Product field normalization preserving original extracted values."""

import re

from app.collectors.base import ExtractedProductCandidate

_WHITESPACE_RE = re.compile(r"\s+")
_GTIN_RE = re.compile(r"^\d{8}|\d{12}|\d{13}|\d{14}$")


class ProductNormalizer:
    """Cleans and standardizes extracted product candidates without guessing missing fields."""

    def normalize(self, candidate: ExtractedProductCandidate) -> ExtractedProductCandidate:
        """Return a normalized copy/update of an ExtractedProductCandidate."""
        candidate.title = self._clean_text(candidate.title) or ""
        candidate.brand = self._clean_text(candidate.brand)
        candidate.description = self._clean_text(candidate.description)
        candidate.category = self._clean_text(candidate.category)
        candidate.model_number = self._clean_text(candidate.model_number)
        candidate.sku = self._clean_text(candidate.sku)
        candidate.gtin = self._normalize_gtin(candidate.gtin)
        candidate.country_code = candidate.country_code.strip().upper()
        candidate.availability = self._normalize_availability(candidate.availability)
        candidate.image_urls = self._dedupe_urls(candidate.image_urls)
        candidate.competitor_name = self._clean_text(candidate.competitor_name)

        for price in candidate.prices:
            price.availability = self._normalize_availability(price.availability)
            price.competitor_name = self._clean_text(price.competitor_name)
            if price.country_code:
                price.country_code = price.country_code.strip().upper()

        return candidate

    @staticmethod
    def _clean_text(value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = _WHITESPACE_RE.sub(" ", value).strip()
        return cleaned or None

    @staticmethod
    def _normalize_gtin(value: str | None) -> str | None:
        if value is None:
            return None
        digits = re.sub(r"[^0-9]", "", value)
        if not digits:
            return None
        if len(digits) in (8, 12, 13, 14) and _GTIN_RE.match(digits):
            return digits
        return value.strip()

    @staticmethod
    def _normalize_availability(value: str | None) -> str | None:
        if value is None:
            return None
        lowered = value.strip().lower()
        if not lowered:
            return None
        if "outofstock" in lowered or "out_of_stock" in lowered or "unavailable" in lowered:
            return "out_of_stock"
        if "instock" in lowered or "in_stock" in lowered or "available" in lowered:
            return "in_stock"
        if "limited" in lowered:
            return "limited"
        if "preorder" in lowered or "pre_order" in lowered:
            return "preorder"
        return "unknown"

    @staticmethod
    def _dedupe_urls(urls: list[str]) -> list[str]:
        seen: set[str] = set()
        result: list[str] = []
        for url in urls:
            cleaned = url.strip()
            if cleaned and cleaned not in seen:
                seen.add(cleaned)
                result.append(cleaned)
        return result
