"""Evidence attribution and PII-redaction helpers for Phase 6 strategic intelligence."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any
from urllib.parse import urlparse

from app.analytics.common import ensure_utc
from app.models.monitoring import DetectedChange
from app.models.price_observation import PriceObservation
from app.models.product import Product
from app.strategic_intelligence.schemas import EvidenceItem

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(r"(?:\+?\d[\d\s\-\(\)]{7,}\d)")
_TOKEN_RE = re.compile(r"(sk-[A-Za-z0-9_\-]{6,}|AIza[A-Za-z0-9_\-]{6,}|Bearer\s+\S+)")


def redact_pii(text: str | None, *, max_length: int = 240) -> str:
    """Strip accidental emails, phone numbers, and secret tokens from excerpts."""
    if not text:
        return ""
    cleaned = _EMAIL_RE.sub("[redacted-email]", text)
    cleaned = _PHONE_RE.sub("[redacted-phone]", cleaned)
    cleaned = _TOKEN_RE.sub("[redacted-token]", cleaned)
    normalized = " ".join(cleaned.split())
    return normalized[:max_length]


def extract_domain(url: str | None) -> str | None:
    """Extract lowercase hostname from a URL safely without raising on malformed URLs."""
    if not url:
        return None
    try:
        host = urlparse(url.strip()).netloc.lower()
    except ValueError:
        return None
    return host.removeprefix("www.") or None


def make_product_evidence(
    product: Product,
    *,
    confidence: float | None = None,
) -> EvidenceItem:
    """Build an EvidenceItem from a persisted Product row."""
    return EvidenceItem(
        entity_type="product",
        entity_id=str(product.id),
        label=f"Product: {product.title[:120]}",
        source_url=product.source_url,
        source_key=product.source.source_key if product.source else None,
        observed_at=ensure_utc(product.collected_at),
        confidence=confidence,
    )


def make_price_evidence(
    obs: PriceObservation,
    *,
    product_title: str | None = None,
    confidence: float | None = None,
) -> EvidenceItem:
    """Build an EvidenceItem from a persisted PriceObservation row."""
    label_prefix = product_title[:70] if product_title else str(obs.product_id)
    return EvidenceItem(
        entity_type="price_observation",
        entity_id=str(obs.id),
        label=f"{label_prefix} ({obs.price_amount} {obs.currency_code})",
        source_url=obs.source_url,
        source_key=None,
        observed_at=ensure_utc(obs.observed_at),
        confidence=confidence,
    )


def make_change_evidence(change: DetectedChange) -> EvidenceItem:
    """Build an EvidenceItem from a verified Phase 5 DetectedChange row."""
    return EvidenceItem(
        entity_type="detected_change",
        entity_id=str(change.id),
        label=f"Change {change.change_type} ({change.severity})",
        source_url=change.source_url,
        source_key=None,
        observed_at=ensure_utc(change.observation_timestamp) or ensure_utc(change.detected_at),
        confidence=float(change.confidence),
    )


def dedup_evidence(items: list[EvidenceItem], *, limit: int = 12) -> list[EvidenceItem]:
    """Deduplicate EvidenceItems stably by (entity_type, entity_id, source_url)."""
    seen: set[tuple[str, str, str | None]] = set()
    result: list[EvidenceItem] = []
    for item in items:
        key = (item.entity_type, item.entity_id, item.source_url)
        if key in seen:
            continue
        seen.add(key)
        result.append(item)
        if len(result) >= limit:
            break
    return result


def serialize_evidence(items: list[EvidenceItem], *, limit: int = 12) -> list[dict[str, Any]]:
    """Serialize deduplicated evidence refs into JSON-safe dictionaries for ORM persistence."""
    return [item.model_dump(mode="json") for item in dedup_evidence(items, limit=limit)]


def parse_timestamp(value: datetime | str | None) -> datetime | None:
    """Parse ISO strings or normalize datetimes to UTC cleanly."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return ensure_utc(value)
    try:
        return ensure_utc(datetime.fromisoformat(value.replace("Z", "+00:00")))
    except ValueError:
        return None
