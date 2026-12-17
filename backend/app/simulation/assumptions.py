"""Assumption normalization and provenance management for Phase 7 scenarios."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from app.models.simulation import AssumptionSourceType
from app.simulation.schemas import (
    SimulationAssumptionInput,
    SimulationAssumptionOut,
    SimulationBaselineOut,
)


def _try_decimal_str(raw: Any) -> Decimal | None:
    if isinstance(raw, bool) or raw is None:
        return None
    try:
        dec = raw if isinstance(raw, Decimal) else Decimal(str(raw).strip())
    except (InvalidOperation, ValueError, TypeError):
        return None
    return dec if dec.is_finite() else None


def normalize_assumptions(
    *,
    explicit_inputs: list[SimulationAssumptionInput],
    config_payload: dict[str, Any],
    baseline: SimulationBaselineOut,
    target_currency: str | None = None,
) -> list[SimulationAssumptionOut]:
    """Merge user assumptions and attributed observed parameters without blurring provenance."""
    now = datetime.now(UTC)
    by_key: dict[str, SimulationAssumptionOut] = {}

    for item in explicit_inputs:
        key = item.assumption_key.strip().lower()
        dec = _try_decimal_str(item.assumption_value)
        by_key[key] = SimulationAssumptionOut(
            assumption_key=key,
            assumption_value=str(item.assumption_value),
            numeric_value=str(dec) if dec is not None else None,
            unit=item.unit,
            currency=item.currency.upper() if item.currency else None,
            source_type=item.source_type,
            source_reference=item.source_reference or "user_declared_parameter",
            created_at=now,
            updated_at=now,
        )

    # Promote scenario config parameters not already listed cleanly as attributed user assumptions
    promoted_meta: dict[str, tuple[str | None, bool]] = {
        "proposed_price": ("currency", True),
        "regular_price": ("currency", True),
        "unit_cost": ("currency", True),
        "shipping_cost": ("currency", True),
        "duties_cost": ("currency", True),
        "operational_cost_per_unit": ("currency", True),
        "competitor_proposed_price": ("currency", True),
        "adjustment_percent": ("percent", False),
        "discount_percentage": ("percent", False),
        "discount_amount": ("currency", True),
        "competitor_delta_percent": ("percent", False),
        "competitor_discount_percent": ("percent", False),
        "campaign_duration_days": ("days", False),
        "baseline_daily_units": ("units_per_day", False),
        "positioning_tier": ("tier", False),
        "pricing_mode": ("mode", False),
        "target_country_code": ("country_code", False),
        "effective_date": ("iso_date", False),
    }

    default_curr = target_currency or baseline.target_currency or baseline.observed_currency
    for key, (unit, uses_currency) in promoted_meta.items():
        if key in by_key or key not in config_payload or config_payload[key] is None:
            continue
        raw_val = config_payload[key]
        dec = _try_decimal_str(raw_val)
        by_key[key] = SimulationAssumptionOut(
            assumption_key=key,
            assumption_value=str(raw_val),
            numeric_value=str(dec) if dec is not None else None,
            unit=unit,
            currency=default_curr if uses_currency else None,
            source_type=AssumptionSourceType.USER_INPUT,
            source_reference=f"scenario.config_payload.{key}",
            created_at=now,
            updated_at=now,
        )

    # Record baseline price strictly under OBSERVED_DATA so inputs and facts stay distinct
    if baseline.observed_price is not None and "observed_baseline_price" not in by_key:
        by_key["observed_baseline_price"] = SimulationAssumptionOut(
            assumption_key="observed_baseline_price",
            assumption_value=baseline.observed_price,
            numeric_value=baseline.observed_price,
            unit="currency",
            currency=baseline.observed_currency,
            source_type=AssumptionSourceType.OBSERVED_DATA,
            source_reference=f"product:{baseline.product_id}",
            created_at=baseline.observed_at or now,
            updated_at=baseline.observed_at or now,
        )

    return list(by_key.values())
