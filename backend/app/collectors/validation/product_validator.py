"""Validation rules for extracted product and evidence records."""

import re
from urllib.parse import urlparse

from app.collectors.base import ExtractedProductCandidate, RawEvidencePayload, ValidationReport
from app.models.product import DataQualityStatus

_GTIN_DIGITS_RE = re.compile(r"^\d{8}$|^\d{12}$|^\d{13}$|^\d{14}$")


def is_valid_http_url(url: str | None) -> bool:
    """Return True when a URL uses http/https and includes a network host."""
    if not url:
        return False
    parsed = urlparse(url.strip())
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


class ProductValidator:
    """Validates normalized product records before database persistence."""

    def validate(self, candidate: ExtractedProductCandidate) -> ValidationReport:
        issues: list[str] = []
        fatal = False

        if not candidate.source_key or not candidate.source_key.strip():
            issues.append("Missing required source identifier")
            fatal = True

        if not candidate.external_id or not candidate.external_id.strip():
            issues.append("Missing required external product identifier")
            fatal = True

        if not candidate.title or len(candidate.title.strip()) < 2:
            issues.append("Product title is missing or too short")
            fatal = True

        if not is_valid_http_url(candidate.product_url):
            issues.append("Invalid or missing product URL")
            fatal = True

        if not is_valid_http_url(candidate.source_url):
            issues.append("Invalid or missing source attribution URL")
            fatal = True

        if candidate.collected_at.tzinfo is None:
            issues.append("Collection timestamp must be timezone-aware (UTC)")
            fatal = True

        if candidate.gtin and not _GTIN_DIGITS_RE.match(candidate.gtin):
            issues.append(f"Non-standard GTIN/EAN/UPC format: {candidate.gtin}")

        if not candidate.brand:
            issues.append("Brand not provided by source")

        if not candidate.prices:
            issues.append("No price observations attached")

        if fatal:
            return ValidationReport(status=DataQualityStatus.INVALID, is_valid=False, issues=issues)

        if issues:
            return ValidationReport(status=DataQualityStatus.PARTIAL, is_valid=True, issues=issues)

        return ValidationReport(status=DataQualityStatus.VALID, is_valid=True, issues=[])


class EvidenceValidator:
    """Validates raw evidence metadata before storing external files."""

    @staticmethod
    def validate(evidence: RawEvidencePayload, *, source_key: str) -> ValidationReport:
        issues: list[str] = []
        if not source_key:
            issues.append("Missing source identifier")
        if not is_valid_http_url(evidence.source_url):
            issues.append("Invalid evidence source URL")
        if evidence.captured_at.tzinfo is None:
            issues.append("Evidence timestamp must be timezone-aware")
        if not evidence.extraction_status:
            issues.append("Missing extraction status")
        if not evidence.content:
            issues.append("Empty raw evidence payload")

        is_valid = len(issues) == 0
        return ValidationReport(
            status=DataQualityStatus.VALID if is_valid else DataQualityStatus.INVALID,
            is_valid=is_valid,
            issues=issues,
        )
