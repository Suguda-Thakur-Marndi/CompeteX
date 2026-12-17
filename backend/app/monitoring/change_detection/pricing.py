"""Deterministic pricing change detection with FX provenance."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from app.analytics.common import ensure_utc
from app.analytics.currency_conversion import apply_exchange_rate_quote
from app.analytics.fx_provider import BaseExchangeRateProvider
from app.models.monitoring import MonitoringCheckpoint
from app.models.price_observation import PriceObservation
from app.models.product import Product


@dataclass(slots=True)
class DetectedChangeCandidate:
    """Intermediate validated change candidate produced before persistence."""

    organization_id: UUID
    monitoring_config_id: UUID
    monitoring_execution_id: UUID | None
    target_id: str
    target_type: str
    product_id: UUID | None
    competitor_id: UUID | None
    market_id: UUID | None
    change_category: str
    change_type: str
    severity: str
    previous_value: dict[str, Any] | None
    new_value: dict[str, Any] | None
    absolute_diff: Decimal | None
    percentage_diff: Decimal | None
    currency_code: str | None
    fx_source: str | None
    exchange_rate_used: Decimal | None
    exchange_rate_timestamp: datetime | None
    source_url: str | None
    evidence_ref: str | None
    observation_timestamp: datetime | None
    detected_at: datetime
    confidence: Decimal
    verification_status: str
    summary: str
    change_fingerprint: str
    exchange_rate_date: date | None = None
    fx_rate_type: str | None = None
    fx_provider_key: str | None = None


def build_change_fingerprint(
    *,
    config_id: UUID,
    target_id: str,
    change_type: str,
    previous_value: dict[str, Any] | None,
    new_value: dict[str, Any] | None,
    observation_id: UUID | None = None,
) -> str:
    """Compute a stable SHA-256 fingerprint preventing duplicate identical change rows."""
    payload = {
        "config_id": str(config_id),
        "target_id": target_id,
        "change_type": change_type,
        "previous": previous_value,
        "new": new_value,
        "observation_id": str(observation_id) if observation_id else None,
    }
    encoded = json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


async def detect_pricing_changes(
    *,
    organization_id: UUID,
    config_id: UUID,
    execution_id: UUID | None,
    target_type: str,
    product: Product,
    checkpoint: MonitoringCheckpoint,
    latest_obs: PriceObservation | None,
    current_rank: int | None,
    fx_provider: BaseExchangeRateProvider,
    significant_pct: Decimal = Decimal("10.0"),
    detected_at: datetime | None = None,
) -> list[DetectedChangeCandidate]:
    """Detect Decimal pricing changes between persisted checkpoint state and latest observation."""
    if latest_obs is None:
        return []

    now = detected_at or datetime.now(UTC)
    target_id = str(product.id)
    new_amt = Decimal(str(latest_obs.price_amount)).quantize(Decimal("0.0001"))
    new_curr = latest_obs.currency_code.strip().upper()
    new_orig = (
        Decimal(str(latest_obs.original_price_amount)).quantize(Decimal("0.0001"))
        if latest_obs.original_price_amount is not None
        else None
    )
    new_disc = bool(latest_obs.is_discounted)
    obs_ts = ensure_utc(latest_obs.observed_at)
    changes: list[DetectedChangeCandidate] = []

    if (
        checkpoint.last_observation_id is not None
        and checkpoint.last_observation_id == latest_obs.id
        and checkpoint.last_price_amount is not None
        and checkpoint.last_currency_code
        and Decimal(str(checkpoint.last_price_amount)).quantize(Decimal("0.0001")) == new_amt
        and checkpoint.last_currency_code.strip().upper() == new_curr
    ):
        # Same persisted observation already checkpointed; FX updates never emit false alerts.
        return []

    if checkpoint.last_price_amount is not None and checkpoint.last_currency_code:
        prev_raw = Decimal(str(checkpoint.last_price_amount)).quantize(Decimal("0.0001"))
        prev_curr = checkpoint.last_currency_code.strip().upper()

        comparable_prev: Decimal | None = prev_raw
        fx_source: str | None = None
        fx_rate: Decimal | None = None
        fx_ts: datetime | None = None
        fx_date: date | None = None
        fx_rate_type: str | None = None
        fx_provider_key: str | None = None
        verification = "verified"
        change_basis = "native_merchant_price"

        if prev_curr != new_curr:
            change_basis = "converted_currency_comparison"
            today_utc = datetime.now(UTC).date()
            req_date = obs_ts.date() if (obs_ts is not None and obs_ts.date() < today_utc) else None
            quote = await fx_provider.get_rate(
                from_currency=prev_curr,
                to_currency=new_curr,
                observation_date=req_date,
            )
            conv = apply_exchange_rate_quote(
                amount=prev_raw,
                from_currency=prev_curr,
                to_currency=new_curr,
                quote=quote,
                requested_date=req_date,
            )
            if conv.converted_amount_analytics is not None and conv.exchange_rate is not None:
                comparable_prev = conv.converted_amount_analytics
                fx_source = conv.fx_source
                fx_rate = conv.exchange_rate
                fx_ts = conv.rate_timestamp
                fx_date = conv.observation_date
                fx_rate_type = conv.rate_type
                fx_provider_key = conv.provider_key
            else:
                comparable_prev = None
                fx_source = conv.fx_source
                verification = "unverified_fx"

        if comparable_prev is not None and comparable_prev != new_amt:
            abs_diff = (new_amt - comparable_prev).quantize(Decimal("0.0001"))
            pct_diff: Decimal | None = None
            if comparable_prev > Decimal("0"):
                pct_diff = ((abs_diff / comparable_prev) * Decimal("100")).quantize(Decimal("0.01"))

            change_type = "price_increased" if abs_diff > Decimal("0") else "price_decreased"
            abs_pct = abs(pct_diff) if pct_diff is not None else Decimal("0")
            severity = _price_severity(abs_pct, significant_pct=significant_pct)
            prev_payload: dict[str, Any] = {
                "price_amount": str(prev_raw),
                "currency_code": prev_curr,
                "change_basis": change_basis,
            }
            new_payload: dict[str, Any] = {
                "price_amount": str(new_amt),
                "currency_code": new_curr,
                "change_basis": change_basis,
            }
            if change_basis == "converted_currency_comparison":
                prev_payload["converted_comparison_amount"] = str(comparable_prev)
                if fx_date is not None:
                    new_payload["exchange_rate_date"] = fx_date.isoformat()
                if fx_rate_type is not None:
                    new_payload["fx_rate_type"] = fx_rate_type
            fp = build_change_fingerprint(
                config_id=config_id,
                target_id=target_id,
                change_type=change_type,
                previous_value=prev_payload,
                new_value=new_payload,
                observation_id=latest_obs.id,
            )
            direction = "increased" if abs_diff > Decimal("0") else "decreased"
            pct_note = f" ({pct_diff}%)" if pct_diff is not None else ""
            changes.append(
                DetectedChangeCandidate(
                    organization_id=organization_id,
                    monitoring_config_id=config_id,
                    monitoring_execution_id=execution_id,
                    target_id=target_id,
                    target_type=target_type,
                    product_id=product.id,
                    competitor_id=product.competitor_id,
                    market_id=latest_obs.market_id or product.market_id,
                    change_category="pricing",
                    change_type=change_type,
                    severity=severity,
                    previous_value=prev_payload,
                    new_value=new_payload,
                    absolute_diff=abs_diff,
                    percentage_diff=pct_diff,
                    currency_code=new_curr,
                    fx_source=fx_source,
                    exchange_rate_used=fx_rate,
                    exchange_rate_timestamp=fx_ts,
                    exchange_rate_date=fx_date,
                    fx_rate_type=fx_rate_type,
                    fx_provider_key=fx_provider_key,
                    source_url=latest_obs.source_url,
                    evidence_ref=str(latest_obs.id),
                    observation_timestamp=obs_ts,
                    detected_at=now,
                    confidence=Decimal("0.980"),
                    verification_status=verification,
                    summary=(
                        f"{product.title} price {direction} from {prev_raw} {prev_curr} "
                        f"to {new_amt} {new_curr}{pct_note}."
                    ),
                    change_fingerprint=fp,
                )
            )

            if abs_pct >= significant_pct:
                sig_fp = build_change_fingerprint(
                    config_id=config_id,
                    target_id=target_id,
                    change_type="significant_price_movement",
                    previous_value=prev_payload,
                    new_value=new_payload,
                    observation_id=latest_obs.id,
                )
                changes.append(
                    DetectedChangeCandidate(
                        organization_id=organization_id,
                        monitoring_config_id=config_id,
                        monitoring_execution_id=execution_id,
                        target_id=target_id,
                        target_type=target_type,
                        product_id=product.id,
                        competitor_id=product.competitor_id,
                        market_id=latest_obs.market_id or product.market_id,
                        change_category="pricing",
                        change_type="significant_price_movement",
                        severity="high" if abs_pct >= Decimal("20") else "medium",
                        previous_value=prev_payload,
                        new_value=new_payload,
                        absolute_diff=abs_diff,
                        percentage_diff=pct_diff,
                        currency_code=new_curr,
                        fx_source=fx_source,
                        exchange_rate_used=fx_rate,
                        exchange_rate_timestamp=fx_ts,
                        exchange_rate_date=fx_date,
                        fx_rate_type=fx_rate_type,
                        fx_provider_key=fx_provider_key,
                        source_url=latest_obs.source_url,
                        evidence_ref=str(latest_obs.id),
                        observation_timestamp=obs_ts,
                        detected_at=now,
                        confidence=Decimal("0.980"),
                        verification_status=verification,
                        summary=(
                            f"Significant price movement ({pct_diff}%) detected on "
                            f"{product.title}: {prev_raw} {prev_curr} -> {new_amt} {new_curr}."
                        ),
                        change_fingerprint=sig_fp,
                    )
                )
        elif comparable_prev is None and prev_curr != new_curr:
            prev_payload = {"price_amount": str(prev_raw), "currency_code": prev_curr}
            new_payload = {"price_amount": str(new_amt), "currency_code": new_curr}
            fp = build_change_fingerprint(
                config_id=config_id,
                target_id=target_id,
                change_type="currency_changed_fx_unavailable",
                previous_value=prev_payload,
                new_value=new_payload,
                observation_id=latest_obs.id,
            )
            changes.append(
                DetectedChangeCandidate(
                    organization_id=organization_id,
                    monitoring_config_id=config_id,
                    monitoring_execution_id=execution_id,
                    target_id=target_id,
                    target_type=target_type,
                    product_id=product.id,
                    competitor_id=product.competitor_id,
                    market_id=latest_obs.market_id or product.market_id,
                    change_category="pricing",
                    change_type="currency_changed_fx_unavailable",
                    severity="informational",
                    previous_value=prev_payload,
                    new_value=new_payload,
                    absolute_diff=None,
                    percentage_diff=None,
                    currency_code=new_curr,
                    fx_source=None,
                    exchange_rate_used=None,
                    exchange_rate_timestamp=None,
                    source_url=latest_obs.source_url,
                    evidence_ref=str(latest_obs.id),
                    observation_timestamp=obs_ts,
                    detected_at=now,
                    confidence=Decimal("0.700"),
                    verification_status="unverified",
                    summary=(
                        f"{product.title} observed in {new_curr} vs prior {prev_curr}; "
                        "percentage delta withheld because FX conversion rate is unavailable."
                    ),
                    change_fingerprint=fp,
                )
            )

    # Discount transitions
    if checkpoint.last_is_discounted is not None and checkpoint.last_is_discounted != new_disc:
        change_type = "discount_introduced" if new_disc else "discount_removed"
        prev_payload = {
            "is_discounted": checkpoint.last_is_discounted,
            "original_price": (
                str(checkpoint.last_original_price)
                if checkpoint.last_original_price is not None
                else None
            ),
        }
        new_payload = {
            "is_discounted": new_disc,
            "original_price": str(new_orig) if new_orig is not None else None,
            "current_price": str(new_amt),
        }
        fp = build_change_fingerprint(
            config_id=config_id,
            target_id=target_id,
            change_type=change_type,
            previous_value=prev_payload,
            new_value=new_payload,
            observation_id=latest_obs.id,
        )
        changes.append(
            DetectedChangeCandidate(
                organization_id=organization_id,
                monitoring_config_id=config_id,
                monitoring_execution_id=execution_id,
                target_id=target_id,
                target_type=target_type,
                product_id=product.id,
                competitor_id=product.competitor_id,
                market_id=latest_obs.market_id or product.market_id,
                change_category="pricing",
                change_type=change_type,
                severity="medium" if new_disc else "low",
                previous_value=prev_payload,
                new_value=new_payload,
                absolute_diff=None,
                percentage_diff=None,
                currency_code=new_curr,
                fx_source=None,
                exchange_rate_used=None,
                exchange_rate_timestamp=None,
                source_url=latest_obs.source_url,
                evidence_ref=str(latest_obs.id),
                observation_timestamp=obs_ts,
                detected_at=now,
                confidence=Decimal("0.960"),
                verification_status="verified",
                summary=(
                    f"{product.title} {'entered' if new_disc else 'exited'} "
                    f"discounted pricing at {new_amt} {new_curr}."
                ),
                change_fingerprint=fp,
            )
        )

    # Competitor price position rank transition
    if (
        checkpoint.last_price_position_rank is not None
        and current_rank is not None
        and checkpoint.last_price_position_rank != current_rank
    ):
        prev_payload = {"price_position_rank": checkpoint.last_price_position_rank}
        new_payload = {"price_position_rank": current_rank}
        fp = build_change_fingerprint(
            config_id=config_id,
            target_id=target_id,
            change_type="competitor_price_position_changed",
            previous_value=prev_payload,
            new_value=new_payload,
            observation_id=latest_obs.id,
        )
        changes.append(
            DetectedChangeCandidate(
                organization_id=organization_id,
                monitoring_config_id=config_id,
                monitoring_execution_id=execution_id,
                target_id=target_id,
                target_type=target_type,
                product_id=product.id,
                competitor_id=product.competitor_id,
                market_id=latest_obs.market_id or product.market_id,
                change_category="pricing",
                change_type="competitor_price_position_changed",
                severity="medium",
                previous_value=prev_payload,
                new_value=new_payload,
                absolute_diff=Decimal(current_rank - checkpoint.last_price_position_rank),
                percentage_diff=None,
                currency_code=new_curr,
                fx_source=None,
                exchange_rate_used=None,
                exchange_rate_timestamp=None,
                source_url=latest_obs.source_url,
                evidence_ref=str(latest_obs.id),
                observation_timestamp=obs_ts,
                detected_at=now,
                confidence=Decimal("0.920"),
                verification_status="verified",
                summary=(
                    f"Competitor price position rank for {product.title} shifted "
                    f"from #{checkpoint.last_price_position_rank} to #{current_rank}."
                ),
                change_fingerprint=fp,
            )
        )

    return changes


def _price_severity(abs_pct: Decimal, *, significant_pct: Decimal) -> str:
    if abs_pct >= Decimal("25"):
        return "critical"
    if abs_pct >= significant_pct:
        return "high"
    if abs_pct >= Decimal("5"):
        return "medium"
    if abs_pct >= Decimal("1"):
        return "low"
    return "informational"
