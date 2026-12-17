"""Evidence provenance helpers for Phase 7 simulations."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from app.models.price_observation import PriceObservation
from app.models.product import Product
from app.strategic_intelligence.evidence import (
    dedup_evidence,
    make_price_evidence,
    make_product_evidence,
)
from app.strategic_intelligence.schemas import EvidenceItem


def build_simulation_evidence(
    *,
    products: list[Product],
    observations: list[PriceObservation],
    extra_evidence: list[EvidenceItem] | None = None,
) -> list[EvidenceItem]:
    """Assemble deduplicated provenance links backing a simulation baseline."""
    items: list[EvidenceItem] = []
    title_by_id = {prod.id: prod.title for prod in products}
    for prod in products[:15]:
        items.append(make_product_evidence(prod))
    for obs in observations[:20]:
        items.append(make_price_evidence(obs, product_title=title_by_id.get(obs.product_id)))
    if extra_evidence:
        items.extend(extra_evidence)
    return dedup_evidence(items, limit=30)


def summarize_metric_evidence(
    *,
    inputs: dict[str, Any],
    source_urls: list[str],
    baseline_reference: str | None = None,
    calculated_at: datetime | None = None,
    missing_reason: str | None = None,
) -> dict[str, Any]:
    """Build compact JSON metadata persisted on each simulation_results row."""
    payload: dict[str, Any] = {
        "inputs": inputs,
        "source_references": [u for u in dict.fromkeys(source_urls) if u][:10],
        "baseline_reference": baseline_reference,
    }
    if calculated_at is not None:
        payload["calculated_at"] = calculated_at.isoformat()
    if missing_reason:
        payload["missing_reason"] = missing_reason
    return payload
