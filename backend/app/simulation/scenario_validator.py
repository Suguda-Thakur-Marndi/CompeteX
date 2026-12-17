"""Deterministic validation for simulation scenarios, currencies, ranges, and operations."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from app.analytics.currency_conversion import (
    validate_currency_code,
    validate_monetary_amount,
)
from app.core.exceptions import AppError
from app.models.simulation import SimulationScenarioType
from app.simulation.schemas import (
    SensitivitySweepVariable,
    SimulationAssumptionInput,
)

# Strict allow-listed deterministic operations permitted in custom scenarios.
CUSTOM_OPERATIONS_REGISTRY: dict[str, str] = {
    "price_delta": "Calculate proposed_price - baseline_price and percentage change.",
    "percentage_adjustment": "Apply signed percentage adjustment to baseline_price.",
    "cost_margin_delta": "Calculate unit gross margin and margin % given user unit_cost.",
    "fx_spread_check": "Compare price spread across currency-normalized peer prices.",
    "breakeven_price_floor": "Evaluate minimum viable price given unit_cost + shipping_cost.",
}

ALLOWED_POSITIONING_TIERS: frozenset[str] = frozenset(
    {
        "budget",
        "mid_range",
        "premium",
        "feature_led",
        "competitor_matching",
    }
)

ALLOWED_PRICING_MODES: frozenset[str] = frozenset(
    {
        "manual",
        "match_peer_median",
        "below_peer_median",
        "above_peer_median",
        "discount_percent",
    }
)

ALLOWED_COMPETITOR_CHANGES: frozenset[str] = frozenset(
    {
        "price_increase",
        "price_reduction",
        "discount_introduced",
        "availability_change",
    }
)

_FORBIDDEN_EXPRESSION_TOKENS = ("__", "eval", "exec", "import", "lambda", ";", "${")


def _as_decimal(
    value: Any, *, field_name: str, allow_zero: bool = True, allow_negative: bool = False
) -> Decimal:
    try:
        return validate_monetary_amount(
            value,
            allow_zero=allow_zero,
            allow_negative=allow_negative,
        )
    except ValueError as exc:
        raise AppError(
            f"Invalid numeric value for '{field_name}': {exc}",
            code="SIMULATION_VALIDATION_ERROR",
            status_code=422,
        ) from exc


def validate_scenario_payload(
    *,
    scenario_type: SimulationScenarioType,
    target_currency: str | None,
    config_payload: dict[str, Any],
    assumptions: list[SimulationAssumptionInput],
) -> tuple[str | None, dict[str, Any]]:
    """Validate scenario configuration, currencies, numeric bounds, and contradiction rules."""
    norm_currency: str | None = None
    if target_currency is not None and target_currency.strip():
        try:
            norm_currency = validate_currency_code(target_currency)
        except ValueError as exc:
            raise AppError(
                str(exc),
                code="INVALID_CURRENCY_CODE",
                status_code=422,
            ) from exc

    clean_config = dict(config_payload or {})
    assumption_map: dict[str, SimulationAssumptionInput] = {}
    for item in assumptions:
        key = item.assumption_key.strip().lower()
        if key in assumption_map:
            raise AppError(
                f"Duplicate assumption_key '{item.assumption_key}' in scenario payload.",
                code="DUPLICATE_ASSUMPTION_KEY",
                status_code=422,
            )
        if item.currency:
            try:
                validate_currency_code(item.currency)
            except ValueError as exc:
                raise AppError(str(exc), code="INVALID_CURRENCY_CODE", status_code=422) from exc
        assumption_map[key] = item

    # Guard against contradictory formula injection in any config field.
    for k, v in clean_config.items():
        if isinstance(v, str) and any(tok in v.lower() for tok in _FORBIDDEN_EXPRESSION_TOKENS):
            raise AppError(
                f"Unsupported expression token detected in config_payload['{k}'].",
                code="UNSAFE_EXPRESSION_REJECTED",
                status_code=422,
            )

    # Validate monetary / percentage assumption fields universally when present.
    for price_key in (
        "proposed_price",
        "baseline_price",
        "regular_price",
        "promotional_price",
        "competitor_proposed_price",
    ):
        if price_key in clean_config and clean_config[price_key] is not None:
            _as_decimal(clean_config[price_key], field_name=price_key, allow_zero=False)
        if price_key in assumption_map:
            _as_decimal(
                assumption_map[price_key].assumption_value,
                field_name=price_key,
                allow_zero=False,
            )

    for non_neg_key in (
        "unit_cost",
        "shipping_cost",
        "duties_cost",
        "operational_cost_per_unit",
        "discount_amount",
    ):
        if non_neg_key in clean_config and clean_config[non_neg_key] is not None:
            _as_decimal(clean_config[non_neg_key], field_name=non_neg_key, allow_zero=True)
        if non_neg_key in assumption_map:
            _as_decimal(
                assumption_map[non_neg_key].assumption_value,
                field_name=non_neg_key,
                allow_zero=True,
            )

    if "effective_date" in clean_config and clean_config["effective_date"] is not None:
        raw_eff = str(clean_config["effective_date"]).strip()
        try:
            date.fromisoformat(raw_eff[:10])
        except ValueError as exc:
            raise AppError(
                f"Invalid ISO date for effective_date: {raw_eff!r}",
                code="INVALID_EFFECTIVE_DATE",
                status_code=422,
            ) from exc

    # Scenario-specific domain checks
    if scenario_type == SimulationScenarioType.PRICING_ADJUSTMENT:
        pricing_mode = str(clean_config.get("pricing_mode", "manual")).strip().lower()
        if pricing_mode not in ALLOWED_PRICING_MODES:
            allowed = sorted(ALLOWED_PRICING_MODES)
            raise AppError(
                f"Unsupported pricing_mode {pricing_mode!r}. Allowed: {allowed}",
                code="SIMULATION_VALIDATION_ERROR",
                status_code=422,
            )
        has_proposed = (
            clean_config.get("proposed_price") is not None or "proposed_price" in assumption_map
        )
        has_adj = (
            clean_config.get("adjustment_percent") is not None
            or "adjustment_percent" in assumption_map
        )
        if pricing_mode == "manual" and not has_proposed and not has_adj:
            raise AppError(
                "Manual pricing adjustment requires 'proposed_price' or 'adjustment_percent'.",
                code="SIMULATION_VALIDATION_ERROR",
                status_code=422,
            )
        if "adjustment_percent" in clean_config and clean_config["adjustment_percent"] is not None:
            adj = _as_decimal(
                clean_config["adjustment_percent"],
                field_name="adjustment_percent",
                allow_zero=True,
                allow_negative=True,
            )
            if adj <= Decimal("-100") or adj > Decimal("500"):
                raise AppError(
                    "adjustment_percent must be strictly between -100 and 500.",
                    code="SIMULATION_VALIDATION_ERROR",
                    status_code=422,
                )

    elif scenario_type == SimulationScenarioType.DISCOUNT_CAMPAIGN:
        pct = clean_config.get("discount_percentage") or (
            assumption_map["discount_percentage"].assumption_value
            if "discount_percentage" in assumption_map
            else None
        )
        amt = clean_config.get("discount_amount") or (
            assumption_map["discount_amount"].assumption_value
            if "discount_amount" in assumption_map
            else None
        )
        if pct is None and amt is None:
            raise AppError(
                "Discount campaign requires 'discount_percentage' or 'discount_amount'.",
                code="SIMULATION_VALIDATION_ERROR",
                status_code=422,
            )
        if pct is not None and amt is not None:
            raise AppError(
                "Provide either 'discount_percentage' or 'discount_amount', not both together.",
                code="CONTRADICTORY_ASSUMPTIONS",
                status_code=422,
            )
        if pct is not None:
            d_pct = _as_decimal(pct, field_name="discount_percentage", allow_zero=False)
            if d_pct > Decimal("95"):
                raise AppError(
                    "discount_percentage cannot exceed 95%.",
                    code="SIMULATION_VALIDATION_ERROR",
                    status_code=422,
                )
        duration = clean_config.get("campaign_duration_days", 14)
        try:
            dur_int = int(duration)
        except (TypeError, ValueError) as exc:
            raise AppError(
                "campaign_duration_days must be an integer.",
                code="SIMULATION_VALIDATION_ERROR",
                status_code=422,
            ) from exc
        if dur_int < 1 or dur_int > 365:
            raise AppError(
                "campaign_duration_days must be between 1 and 365.",
                code="SIMULATION_VALIDATION_ERROR",
                status_code=422,
            )

    elif scenario_type == SimulationScenarioType.COMPETITOR_PRICE_CHANGE:
        chg_type = (
            str(clean_config.get("competitor_change_type", "price_reduction")).strip().lower()
        )
        if chg_type not in ALLOWED_COMPETITOR_CHANGES:
            raise AppError(
                f"Unsupported competitor_change_type {chg_type!r}.",
                code="SIMULATION_VALIDATION_ERROR",
                status_code=422,
            )
        if chg_type != "availability_change":
            has_comp_input = any(
                clean_config.get(k) is not None or k in assumption_map
                for k in (
                    "competitor_proposed_price",
                    "competitor_delta_percent",
                    "competitor_discount_percent",
                )
            )
            if not has_comp_input:
                raise AppError(
                    "Competitor price change requires 'competitor_proposed_price', "
                    "'competitor_delta_percent', or 'competitor_discount_percent'.",
                    code="SIMULATION_VALIDATION_ERROR",
                    status_code=422,
                )

    elif scenario_type == SimulationScenarioType.PRODUCT_FEATURE_CHANGE:
        adds = clean_config.get("feature_additions") or []
        rems = clean_config.get("feature_removals") or []
        mods = clean_config.get("feature_modifications") or {}
        if not isinstance(adds, list) or not isinstance(rems, list) or not isinstance(mods, dict):
            raise AppError(
                "Feature change configuration requires list/dict feature collections.",
                code="SIMULATION_VALIDATION_ERROR",
                status_code=422,
            )
        overlap = {str(x).strip().lower() for x in adds} & {str(x).strip().lower() for x in rems}
        if overlap:
            raise AppError(
                f"Contradictory feature change: {sorted(overlap)} present in adds and removals.",
                code="CONTRADICTORY_ASSUMPTIONS",
                status_code=422,
            )
        if not adds and not rems and not mods:
            raise AppError(
                "Product feature change requires at least one addition, removal, or modification.",
                code="SIMULATION_VALIDATION_ERROR",
                status_code=422,
            )

    elif scenario_type == SimulationScenarioType.MARKET_ENTRY:
        if not (
            clean_config.get("target_country_code")
            or clean_config.get("proposed_price")
            or "proposed_price" in assumption_map
        ):
            raise AppError(
                "Market entry requires target_country_code / market_id and proposed_price.",
                code="SIMULATION_VALIDATION_ERROR",
                status_code=422,
            )

    elif scenario_type == SimulationScenarioType.POSITIONING_CHANGE:
        tier = str(clean_config.get("positioning_tier", "mid_range")).strip().lower()
        if tier not in ALLOWED_POSITIONING_TIERS:
            allowed_tiers = sorted(ALLOWED_POSITIONING_TIERS)
            raise AppError(
                f"Unsupported positioning_tier {tier!r}. Allowed: {allowed_tiers}",
                code="SIMULATION_VALIDATION_ERROR",
                status_code=422,
            )

    elif scenario_type == SimulationScenarioType.CUSTOM_SCENARIO:
        operations = clean_config.get("operations") or []
        if not isinstance(operations, list) or not operations:
            raise AppError(
                "Custom scenarios must declare registered operations in "
                "config_payload['operations'].",
                code="SIMULATION_VALIDATION_ERROR",
                status_code=422,
            )
        for op in operations:
            if not isinstance(op, dict):
                raise AppError(
                    "Each custom operation entry must be an object with 'operation_key'.",
                    code="SIMULATION_VALIDATION_ERROR",
                    status_code=422,
                )
            op_key = str(op.get("operation_key", "")).strip()
            if op_key not in CUSTOM_OPERATIONS_REGISTRY:
                raise AppError(
                    f"Operation {op_key!r} is not in CUSTOM_OPERATIONS_REGISTRY. "
                    f"Allowed: {sorted(CUSTOM_OPERATIONS_REGISTRY.keys())}",
                    code="UNSUPPORTED_CUSTOM_OPERATION",
                    status_code=422,
                )

    return norm_currency, clean_config


def validate_sensitivity_variables(variables: list[SensitivitySweepVariable]) -> None:
    """Ensure deterministic sweep steps are bounded and mathematically valid."""
    seen: set[str] = set()
    for var in variables:
        if var.parameter_key in seen:
            raise AppError(
                f"Duplicate sensitivity variable: {var.parameter_key}",
                code="SENSITIVITY_VALIDATION_ERROR",
                status_code=422,
            )
        seen.add(var.parameter_key)
        if var.max_value < var.min_value:
            raise AppError(
                f"max_value must be >= min_value for '{var.parameter_key}'.",
                code="SENSITIVITY_VALIDATION_ERROR",
                status_code=422,
            )
        step_count = int(((var.max_value - var.min_value) / var.step) + Decimal("1"))
        if step_count > 25:
            raise AppError(
                f"Sensitivity range for '{var.parameter_key}' produces {step_count} steps "
                "(maximum is 25).",
                code="SENSITIVITY_RANGE_TOO_LARGE",
                status_code=422,
            )
