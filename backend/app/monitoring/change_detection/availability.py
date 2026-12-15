"""Deterministic product availability transition detection."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

from app.analytics.common import ensure_utc
from app.models.monitoring import MonitoringCheckpoint
from app.models.product import Product
from app.monitoring.change_detection.pricing import (
    DetectedChangeCandidate,
    build_change_fingerprint,
)

_AVAILABLE_STATES = {"in_stock", "available", "instock"}
_UNAVAILABLE_STATES = {"out_of_stock", "unavailable", "sold_out", "discontinued", "outofstock"}


def _norm_avail(value: str | None) -> str | None:
    if not value:
        return None
    cleaned = value.strip().lower().replace("-", "_").replace(" ", "_")
    return cleaned or None


def detect_availability_changes(
    *,
    organization_id: UUID,
    config_id: UUID,
    execution_id: UUID | None,
    target_type: str,
    product: Product,
    checkpoint: MonitoringCheckpoint,
    source_succeeded: bool,
    current_availability: str | None,
    detected_at: datetime | None = None,
) -> list[DetectedChangeCandidate]:
    """Compare verified availability states cleanly without treating source errors as stockouts."""
    if not source_succeeded:
        return []

    prev = _norm_avail(checkpoint.last_availability)
    curr = _norm_avail(current_availability)
    if prev is None and curr is None:
        return []
    if prev == curr or prev is None:
        return []

    now = detected_at or datetime.now(UTC)
    target_id = str(product.id)
    obs_ts = ensure_utc(product.collected_at)

    if curr is None:
        change_type = "availability_information_disappeared"
        severity = "low"
        summary = f"Availability attribute disappeared on {product.title} (previously '{prev}')."
    elif prev in _UNAVAILABLE_STATES and curr in _AVAILABLE_STATES:
        change_type = "product_became_available"
        severity = "medium"
        summary = f"{product.title} returned to stock ('{prev}' -> '{curr}')."
    elif prev in _AVAILABLE_STATES and curr in _UNAVAILABLE_STATES:
        change_type = "product_became_unavailable"
        severity = "high"
        summary = f"{product.title} went out of stock ('{prev}' -> '{curr}')."
    else:
        change_type = "availability_status_changed"
        severity = "low"
        summary = f"{product.title} availability changed from '{prev}' to '{curr}'."

    prev_payload = {"availability": prev}
    new_payload = {"availability": curr}
    fp = build_change_fingerprint(
        config_id=config_id,
        target_id=target_id,
        change_type=change_type,
        previous_value=prev_payload,
        new_value=new_payload,
        observation_id=None,
    )
    return [
        DetectedChangeCandidate(
            organization_id=organization_id,
            monitoring_config_id=config_id,
            monitoring_execution_id=execution_id,
            target_id=target_id,
            target_type=target_type,
            product_id=product.id,
            competitor_id=product.competitor_id,
            market_id=product.market_id,
            change_category="availability",
            change_type=change_type,
            severity=severity,
            previous_value=prev_payload,
            new_value=new_payload,
            absolute_diff=None,
            percentage_diff=None,
            currency_code=None,
            fx_source=None,
            exchange_rate_used=None,
            exchange_rate_timestamp=None,
            source_url=product.source_url,
            evidence_ref=product.source_url,
            observation_timestamp=obs_ts,
            detected_at=now,
            confidence=Decimal("0.970"),
            verification_status="verified",
            summary=summary,
            change_fingerprint=fp,
        )
    ]
