"""Deterministic product metadata, catalog membership, and data-quality change detection."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

from app.analytics.common import ensure_utc
from app.models.monitoring import MonitoringCheckpoint
from app.models.price_observation import PriceObservation
from app.models.product import Product, ProductVariant
from app.monitoring.change_detection.pricing import (
    DetectedChangeCandidate,
    build_change_fingerprint,
)


def hash_text(val: str | None) -> str | None:
    """Compute SHA-256 hex digest of normalized text."""
    if not val or not val.strip():
        return None
    return hashlib.sha256(val.strip().encode("utf-8")).hexdigest()


def hash_json(val: Any) -> str:
    """Compute canonical SHA-256 digest of JSON-serializable payloads."""
    encoded = json.dumps(val or {}, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def serialize_variants_signature(
    product: Product,
    variants: Sequence[ProductVariant] | None = None,
) -> list[dict[str, Any]]:
    """Build deterministic sorted variant digest list."""
    variant_rows = variants if variants is not None else (product.variants or [])
    items = [
        {
            "title": v.title,
            "sku": v.sku,
            "gtin": v.gtin,
            "availability": v.availability,
            "attributes": dict(v.attributes or {}),
        }
        for v in variant_rows
    ]
    return sorted(items, key=lambda item: (item["sku"] or "", item["title"] or ""))


def detect_product_metadata_changes(
    *,
    organization_id: UUID,
    config_id: UUID,
    execution_id: UUID | None,
    target_type: str,
    product: Product,
    checkpoint: MonitoringCheckpoint,
    variants: Sequence[ProductVariant] | None = None,
    detected_at: datetime | None = None,
) -> list[DetectedChangeCandidate]:
    """Detect changes to product title, description, specifications, and variants."""
    now = detected_at or datetime.now(UTC)
    obs_ts = ensure_utc(product.collected_at)
    target_id = str(product.id)
    changes: list[DetectedChangeCandidate] = []

    if checkpoint.last_title is not None and checkpoint.last_title.strip() != product.title.strip():
        prev_p = {"title": checkpoint.last_title}
        new_p = {"title": product.title}
        changes.append(
            DetectedChangeCandidate(
                organization_id=organization_id,
                monitoring_config_id=config_id,
                monitoring_execution_id=execution_id,
                target_id=target_id,
                target_type=target_type,
                product_id=product.id,
                competitor_id=product.competitor_id,
                market_id=product.market_id,
                change_category="product",
                change_type="product_title_changed",
                severity="low",
                previous_value=prev_p,
                new_value=new_p,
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
                confidence=Decimal("0.980"),
                verification_status="verified",
                summary=f"Product title updated: '{checkpoint.last_title}' -> '{product.title}'.",
                change_fingerprint=build_change_fingerprint(
                    config_id=config_id,
                    target_id=target_id,
                    change_type="product_title_changed",
                    previous_value=prev_p,
                    new_value=new_p,
                ),
            )
        )

    desc_hash = hash_text(product.description)
    if (
        checkpoint.last_description_hash is not None
        and desc_hash is not None
        and checkpoint.last_description_hash != desc_hash
    ):
        prev_p = {"description_sha256": checkpoint.last_description_hash}
        new_p = {"description_sha256": desc_hash}
        changes.append(
            DetectedChangeCandidate(
                organization_id=organization_id,
                monitoring_config_id=config_id,
                monitoring_execution_id=execution_id,
                target_id=target_id,
                target_type=target_type,
                product_id=product.id,
                competitor_id=product.competitor_id,
                market_id=product.market_id,
                change_category="product",
                change_type="product_description_changed",
                severity="informational",
                previous_value=prev_p,
                new_value=new_p,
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
                confidence=Decimal("0.950"),
                verification_status="verified",
                summary=f"Product description modified on {product.title}.",
                change_fingerprint=build_change_fingerprint(
                    config_id=config_id,
                    target_id=target_id,
                    change_type="product_description_changed",
                    previous_value=prev_p,
                    new_value=new_p,
                ),
            )
        )

    specs = dict(product.specifications or {})
    specs_hash = hash_json(specs)
    if checkpoint.last_specs_hash is not None and checkpoint.last_specs_hash != specs_hash:
        prev_specs = dict(checkpoint.last_specs_snapshot or {})
        diff_keys = sorted(
            {k for k in set(prev_specs) | set(specs) if prev_specs.get(k) != specs.get(k)}
        )
        prev_p = {k: prev_specs.get(k) for k in diff_keys}
        new_p = {k: specs.get(k) for k in diff_keys}
        changes.append(
            DetectedChangeCandidate(
                organization_id=organization_id,
                monitoring_config_id=config_id,
                monitoring_execution_id=execution_id,
                target_id=target_id,
                target_type=target_type,
                product_id=product.id,
                competitor_id=product.competitor_id,
                market_id=product.market_id,
                change_category="product",
                change_type="product_specifications_changed",
                severity="medium" if len(diff_keys) >= 2 else "low",
                previous_value=prev_p,
                new_value=new_p,
                absolute_diff=Decimal(len(diff_keys)),
                percentage_diff=None,
                currency_code=None,
                fx_source=None,
                exchange_rate_used=None,
                exchange_rate_timestamp=None,
                source_url=product.source_url,
                evidence_ref=product.source_url,
                observation_timestamp=obs_ts,
                detected_at=now,
                confidence=Decimal("0.960"),
                verification_status="verified",
                summary=(
                    f"Specifications updated on {product.title}: changed key(s) "
                    f"{', '.join(diff_keys[:6])}."
                ),
                change_fingerprint=build_change_fingerprint(
                    config_id=config_id,
                    target_id=target_id,
                    change_type="product_specifications_changed",
                    previous_value={"hash": checkpoint.last_specs_hash},
                    new_value={"hash": specs_hash},
                ),
            )
        )

    variants_sig = serialize_variants_signature(product, variants=variants)
    variants_hash = hash_json(variants_sig)
    if checkpoint.last_variants_hash is not None and checkpoint.last_variants_hash != variants_hash:
        prev_p = {"variants_sha256": checkpoint.last_variants_hash}
        new_p = {"variants_sha256": variants_hash, "variants_count": len(variants_sig)}
        changes.append(
            DetectedChangeCandidate(
                organization_id=organization_id,
                monitoring_config_id=config_id,
                monitoring_execution_id=execution_id,
                target_id=target_id,
                target_type=target_type,
                product_id=product.id,
                competitor_id=product.competitor_id,
                market_id=product.market_id,
                change_category="product",
                change_type="product_variants_changed",
                severity="medium",
                previous_value=prev_p,
                new_value=new_p,
                absolute_diff=Decimal(len(variants_sig)),
                percentage_diff=None,
                currency_code=None,
                fx_source=None,
                exchange_rate_used=None,
                exchange_rate_timestamp=None,
                source_url=product.source_url,
                evidence_ref=product.source_url,
                observation_timestamp=obs_ts,
                detected_at=now,
                confidence=Decimal("0.950"),
                verification_status="verified",
                summary=f"Product variants changed on {product.title} ({len(variants_sig)} now).",
                change_fingerprint=build_change_fingerprint(
                    config_id=config_id,
                    target_id=target_id,
                    change_type="product_variants_changed",
                    previous_value={"hash": checkpoint.last_variants_hash},
                    new_value={"hash": variants_hash},
                ),
            )
        )

    return changes


def detect_catalog_changes(
    *,
    organization_id: UUID,
    config_id: UUID,
    execution_id: UUID | None,
    target_id: str,
    target_type: str,
    checkpoint: MonitoringCheckpoint,
    current_products: list[Product],
    source_succeeded: bool,
    source_url: str | None = None,
    detected_at: datetime | None = None,
) -> list[DetectedChangeCandidate]:
    """Detect newly discovered or removed products only when the catalog fetch succeeded."""
    if not source_succeeded:
        return []

    now = detected_at or datetime.now(UTC)
    prev_ids = set(checkpoint.last_catalog_ids or [])
    if not prev_ids:
        return []

    curr_by_ext = {p.external_id: p for p in current_products if p.external_id}
    curr_ids = set(curr_by_ext.keys())

    changes: list[DetectedChangeCandidate] = []
    added = sorted(curr_ids - prev_ids)
    removed = sorted(prev_ids - curr_ids)

    for ext_id in added:
        prod = curr_by_ext[ext_id]
        new_p = {"external_id": ext_id, "title": prod.title, "product_id": str(prod.id)}
        changes.append(
            DetectedChangeCandidate(
                organization_id=organization_id,
                monitoring_config_id=config_id,
                monitoring_execution_id=execution_id,
                target_id=str(prod.id),
                target_type="product",
                product_id=prod.id,
                competitor_id=prod.competitor_id,
                market_id=prod.market_id,
                change_category="catalog",
                change_type="new_product_discovered",
                severity="medium",
                previous_value=None,
                new_value=new_p,
                absolute_diff=Decimal("1"),
                percentage_diff=None,
                currency_code=None,
                fx_source=None,
                exchange_rate_used=None,
                exchange_rate_timestamp=None,
                source_url=prod.source_url,
                evidence_ref=prod.source_url,
                observation_timestamp=ensure_utc(prod.collected_at),
                detected_at=now,
                confidence=Decimal("0.970"),
                verification_status="verified",
                summary=f"New catalog product discovered: '{prod.title}' ({ext_id}).",
                change_fingerprint=build_change_fingerprint(
                    config_id=config_id,
                    target_id=str(prod.id),
                    change_type="new_product_discovered",
                    previous_value=None,
                    new_value=new_p,
                ),
            )
        )

    for ext_id in removed:
        prev_p = {"external_id": ext_id}
        changes.append(
            DetectedChangeCandidate(
                organization_id=organization_id,
                monitoring_config_id=config_id,
                monitoring_execution_id=execution_id,
                target_id=f"{target_id}:{ext_id}",
                target_type=target_type,
                product_id=None,
                competitor_id=None,
                market_id=None,
                change_category="catalog",
                change_type="product_removed_from_catalog",
                severity="medium",
                previous_value=prev_p,
                new_value={"present": False},
                absolute_diff=Decimal("-1"),
                percentage_diff=None,
                currency_code=None,
                fx_source=None,
                exchange_rate_used=None,
                exchange_rate_timestamp=None,
                source_url=source_url,
                evidence_ref=source_url,
                observation_timestamp=now,
                detected_at=now,
                confidence=Decimal("0.880"),
                verification_status="verified",
                summary=f"Previously monitored catalog item '{ext_id}' omitted from latest feed.",
                change_fingerprint=build_change_fingerprint(
                    config_id=config_id,
                    target_id=f"{target_id}:{ext_id}",
                    change_type="product_removed_from_catalog",
                    previous_value=prev_p,
                    new_value={"present": False, "run_day": now.strftime("%Y-%m-%d")},
                ),
            )
        )

    return changes


def detect_data_quality_changes(
    *,
    organization_id: UUID,
    config_id: UUID,
    execution_id: UUID | None,
    target_id: str,
    target_type: str,
    source_failures: dict[str, str],
    products: list[Product],
    latest_prices: dict[UUID, PriceObservation | None],
    match_confidences: dict[UUID, Decimal],
    conflicting_gtins: list[str],
    checkpoints_by_key: dict[str, MonitoringCheckpoint],
    stale_days: int = 30,
    detected_at: datetime | None = None,
) -> list[DetectedChangeCandidate]:
    """Detect source outages, stale observations, missing currencies, match drops, and conflicts."""
    now = detected_at or datetime.now(UTC)
    changes: list[DetectedChangeCandidate] = []

    for src_key, err_msg in sorted(source_failures.items()):
        new_p = {"source_key": src_key, "error": err_msg[:300]}
        changes.append(
            DetectedChangeCandidate(
                organization_id=organization_id,
                monitoring_config_id=config_id,
                monitoring_execution_id=execution_id,
                target_id=f"source:{src_key}",
                target_type="source_catalog",
                product_id=None,
                competitor_id=None,
                market_id=None,
                change_category="data_quality",
                change_type="source_stopped_responding",
                severity="high",
                previous_value={"source_status": "ok"},
                new_value=new_p,
                absolute_diff=None,
                percentage_diff=None,
                currency_code=None,
                fx_source=None,
                exchange_rate_used=None,
                exchange_rate_timestamp=None,
                source_url=None,
                evidence_ref=src_key,
                observation_timestamp=now,
                detected_at=now,
                confidence=Decimal("1.000"),
                verification_status="verified",
                summary=f"Source '{src_key}' failed during monitoring run: {err_msg[:200]}.",
                change_fingerprint=build_change_fingerprint(
                    config_id=config_id,
                    target_id=f"source:{src_key}",
                    change_type="source_stopped_responding",
                    previous_value={"day": now.strftime("%Y-%m-%d-%H")},
                    new_value={"source_key": src_key},
                ),
            )
        )

    stale_cutoff = now - timedelta(days=max(1, stale_days))
    for prod in products:
        pid_key = f"product:{prod.id}"
        ckpt = checkpoints_by_key.get(pid_key)
        col_ts = ensure_utc(prod.collected_at)
        if col_ts is not None and col_ts < stale_cutoff:
            new_p = {"collected_at": col_ts.isoformat(), "stale_days_threshold": stale_days}
            changes.append(
                DetectedChangeCandidate(
                    organization_id=organization_id,
                    monitoring_config_id=config_id,
                    monitoring_execution_id=execution_id,
                    target_id=str(prod.id),
                    target_type=target_type,
                    product_id=prod.id,
                    competitor_id=prod.competitor_id,
                    market_id=prod.market_id,
                    change_category="data_quality",
                    change_type="observation_became_stale",
                    severity="medium",
                    previous_value={"status": "fresh"},
                    new_value=new_p,
                    absolute_diff=Decimal((now - col_ts).days),
                    percentage_diff=None,
                    currency_code=None,
                    fx_source=None,
                    exchange_rate_used=None,
                    exchange_rate_timestamp=None,
                    source_url=prod.source_url,
                    evidence_ref=prod.source_url,
                    observation_timestamp=col_ts,
                    detected_at=now,
                    confidence=Decimal("1.000"),
                    verification_status="verified",
                    summary=f"Monitored observation for '{prod.title}' exceeded {stale_days} days.",
                    change_fingerprint=build_change_fingerprint(
                        config_id=config_id,
                        target_id=str(prod.id),
                        change_type="observation_became_stale",
                        previous_value={"month": now.strftime("%Y-%m")},
                        new_value={"product_id": str(prod.id)},
                    ),
                )
            )

        obs = latest_prices.get(prod.id)
        if obs is not None and (not obs.currency_code or len(obs.currency_code.strip()) != 3):
            changes.append(
                DetectedChangeCandidate(
                    organization_id=organization_id,
                    monitoring_config_id=config_id,
                    monitoring_execution_id=execution_id,
                    target_id=str(prod.id),
                    target_type=target_type,
                    product_id=prod.id,
                    competitor_id=prod.competitor_id,
                    market_id=prod.market_id,
                    change_category="data_quality",
                    change_type="currency_information_missing",
                    severity="high",
                    previous_value=None,
                    new_value={"raw_currency": obs.currency_code},
                    absolute_diff=None,
                    percentage_diff=None,
                    currency_code=None,
                    fx_source=None,
                    exchange_rate_used=None,
                    exchange_rate_timestamp=None,
                    source_url=obs.source_url,
                    evidence_ref=str(obs.id),
                    observation_timestamp=ensure_utc(obs.observed_at),
                    detected_at=now,
                    confidence=Decimal("1.000"),
                    verification_status="verified",
                    summary=(
                        f"Missing valid ISO currency code on price observation for {prod.title}."
                    ),
                    change_fingerprint=build_change_fingerprint(
                        config_id=config_id,
                        target_id=str(prod.id),
                        change_type="currency_information_missing",
                        previous_value=None,
                        new_value={"observation_id": str(obs.id)},
                    ),
                )
            )

        curr_conf = match_confidences.get(prod.id)
        if (
            ckpt is not None
            and ckpt.last_match_confidence is not None
            and curr_conf is not None
            and curr_conf < Decimal(str(ckpt.last_match_confidence))
        ):
            prev_p = {"match_confidence": str(ckpt.last_match_confidence)}
            new_p = {"match_confidence": str(curr_conf)}
            changes.append(
                DetectedChangeCandidate(
                    organization_id=organization_id,
                    monitoring_config_id=config_id,
                    monitoring_execution_id=execution_id,
                    target_id=str(prod.id),
                    target_type=target_type,
                    product_id=prod.id,
                    competitor_id=prod.competitor_id,
                    market_id=prod.market_id,
                    change_category="data_quality",
                    change_type="match_confidence_decreased",
                    severity="medium",
                    previous_value=prev_p,
                    new_value=new_p,
                    absolute_diff=(curr_conf - Decimal(str(ckpt.last_match_confidence))),
                    percentage_diff=None,
                    currency_code=None,
                    fx_source=None,
                    exchange_rate_used=None,
                    exchange_rate_timestamp=None,
                    source_url=prod.source_url,
                    evidence_ref=prod.source_url,
                    observation_timestamp=col_ts,
                    detected_at=now,
                    confidence=Decimal("0.950"),
                    verification_status="verified",
                    summary=(
                        f"Product matching confidence dropped on '{prod.title}': "
                        f"{ckpt.last_match_confidence} -> {curr_conf}."
                    ),
                    change_fingerprint=build_change_fingerprint(
                        config_id=config_id,
                        target_id=str(prod.id),
                        change_type="match_confidence_decreased",
                        previous_value=prev_p,
                        new_value=new_p,
                    ),
                )
            )

    for gtin in conflicting_gtins:
        changes.append(
            DetectedChangeCandidate(
                organization_id=organization_id,
                monitoring_config_id=config_id,
                monitoring_execution_id=execution_id,
                target_id=f"gtin:{gtin}",
                target_type=target_type,
                product_id=None,
                competitor_id=None,
                market_id=None,
                change_category="data_quality",
                change_type="conflicting_identifiers_detected",
                severity="high",
                previous_value=None,
                new_value={"gtin": gtin},
                absolute_diff=None,
                percentage_diff=None,
                currency_code=None,
                fx_source=None,
                exchange_rate_used=None,
                exchange_rate_timestamp=None,
                source_url=None,
                evidence_ref=gtin,
                observation_timestamp=now,
                detected_at=now,
                confidence=Decimal("0.990"),
                verification_status="verified",
                summary=f"Conflicting brand attributes linked to shared GTIN '{gtin}'.",
                change_fingerprint=build_change_fingerprint(
                    config_id=config_id,
                    target_id=f"gtin:{gtin}",
                    change_type="conflicting_identifiers_detected",
                    previous_value={"month": now.strftime("%Y-%m")},
                    new_value={"gtin": gtin},
                ),
            )
        )

    return changes
