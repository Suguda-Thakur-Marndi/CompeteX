"""Deterministic configurable parameter sensitivity sweeps for Phase 7 runs."""

from __future__ import annotations

from copy import deepcopy
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from uuid import UUID

from app.core.exceptions import AppError
from app.models.simulation import SimulationScenarioType, SimulationValueStatus
from app.simulation.calculations import _d, calculate_scenario_results
from app.simulation.scenario_validator import validate_sensitivity_variables
from app.simulation.schemas import (
    SensitivityAnalysisOut,
    SensitivityAnalysisRequest,
    SensitivityDriverImpact,
    SensitivityPointOut,
    SimulationAssumptionOut,
    SimulationBaselineOut,
)

SENSITIVITY_METHODOLOGY = (
    "Evaluates deterministic single-factor sweeps across caller-specified parameter bounds using "
    "identical Decimal formulas as the primary simulation run, holding all non-swept inputs fixed."
)
SENSITIVITY_DISCLAIMER = (
    "Sensitivity points show mathematical responsiveness across explicit user-defined parameter "
    "ranges; they do not represent probabilities, forecasts, or empirical demand curves."
)


def _apply_sweep_override(
    *,
    scenario_type: SimulationScenarioType,
    base_config: dict[str, Any],
    base_assumptions: list[SimulationAssumptionOut],
    baseline: SimulationBaselineOut,
    parameter_key: str,
    value: Decimal,
) -> tuple[dict[str, Any], list[SimulationAssumptionOut], SimulationBaselineOut]:
    cfg = deepcopy(base_config)
    assumptions = deepcopy(base_assumptions)
    bl = deepcopy(baseline)

    baseline_price = (
        _d(bl.observed_price_target_currency)
        or _d(bl.observed_price)
        or _d(cfg.get("baseline_price"))
    )
    if parameter_key == "price_change_pct":
        if baseline_price is not None:
            new_price = baseline_price * (Decimal("1") + value / Decimal("100"))
            cfg["proposed_price"] = str(new_price)
            cfg["adjustment_percent"] = str(value)
        else:
            cfg["adjustment_percent"] = str(value)
        # Update matching assumptions cleanly if present
        assumptions = [
            a
            for a in assumptions
            if a.assumption_key not in ("proposed_price", "adjustment_percent")
        ]
    elif parameter_key == "discount_percentage":
        cfg["discount_percentage"] = str(value)
        cfg.pop("discount_amount", None)
        assumptions = [
            a
            for a in assumptions
            if a.assumption_key not in ("discount_percentage", "discount_amount")
        ]
    elif parameter_key == "competitor_delta_pct":
        peer_med = _d(bl.peer_median_price)
        cfg["competitor_delta_percent"] = str(value)
        if peer_med is not None:
            cfg["competitor_proposed_price"] = str(
                peer_med * (Decimal("1") + value / Decimal("100"))
            )
        assumptions = [
            a
            for a in assumptions
            if a.assumption_key not in ("competitor_proposed_price", "competitor_delta_percent")
        ]
    elif parameter_key == "fx_rate_shock_pct":
        shock_factor = Decimal("1") + value / Decimal("100")
        if bl.peer_median_price is not None:
            bl.peer_median_price = str(_d(bl.peer_median_price) * shock_factor)  # type: ignore[operator]
        if (
            bl.observed_price_target_currency is not None
            and bl.observed_currency != bl.target_currency
        ):
            bl.observed_price_target_currency = str(
                _d(bl.observed_price_target_currency) * shock_factor  # type: ignore[operator]
            )
    elif parameter_key == "shipping_cost_delta":
        base_ship = _d(cfg.get("shipping_cost")) or Decimal("0")
        cfg["shipping_cost"] = str(max(Decimal("0"), base_ship + value))
        assumptions = [a for a in assumptions if a.assumption_key != "shipping_cost"]
    elif parameter_key == "unit_cost_delta":
        base_cost = _d(cfg.get("unit_cost")) or Decimal("0")
        cfg["unit_cost"] = str(max(Decimal("0"), base_cost + value))
        assumptions = [a for a in assumptions if a.assumption_key != "unit_cost"]

    return cfg, assumptions, bl


def run_deterministic_sensitivity(
    *,
    run_id: UUID,
    scenario_id: UUID,
    scenario_type: SimulationScenarioType,
    config_payload: dict[str, Any],
    baseline: SimulationBaselineOut,
    assumptions: list[SimulationAssumptionOut],
    request: SensitivityAnalysisRequest,
) -> SensitivityAnalysisOut:
    """Compute bounded one-at-a-time deterministic sensitivity points and driver impact span."""
    validate_sensitivity_variables(request.variables)

    # Determine target metric from baseline evaluation first
    anchor_results = calculate_scenario_results(
        scenario_type=scenario_type,
        config_payload=config_payload,
        baseline=baseline,
        assumptions=assumptions,
    )
    calculable = [
        r
        for r in anchor_results
        if r.value_status != SimulationValueStatus.UNAVAILABLE and r.simulated_value is not None
    ]
    if not calculable:
        raise AppError(
            "No calculable numeric simulation metric is available for sensitivity sweeps.",
            code="SENSITIVITY_NO_CALCULABLE_METRIC",
            status_code=422,
        )

    target_metric = next(
        (
            r
            for r in calculable
            if request.target_metric_key and r.metric_key == request.target_metric_key
        ),
        calculable[0],
    )
    target_key = target_metric.metric_key
    currency = target_metric.currency

    points: list[SensitivityPointOut] = []
    drivers: list[SensitivityDriverImpact] = []
    limitations: list[str] = list(baseline.limitations)

    for var in request.variables:
        outcomes: list[Decimal] = []
        current = var.min_value
        guard = 0
        while current <= var.max_value and guard < 25:
            guard += 1
            cfg_step, assump_step, bl_step = _apply_sweep_override(
                scenario_type=scenario_type,
                base_config=config_payload,
                base_assumptions=assumptions,
                baseline=baseline,
                parameter_key=var.parameter_key,
                value=current,
            )
            step_results = calculate_scenario_results(
                scenario_type=scenario_type,
                config_payload=cfg_step,
                baseline=bl_step,
                assumptions=assump_step,
            )
            matched = next((m for m in step_results if m.metric_key == target_key), None)
            if matched is not None:
                points.append(
                    SensitivityPointOut(
                        parameter_key=var.parameter_key,
                        parameter_value=str(
                            current.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
                        ),
                        metric_key=target_key,
                        baseline_value=matched.baseline_value,
                        simulated_value=matched.simulated_value,
                        delta_value=matched.difference_value,
                        pct_delta=matched.percentage_difference,
                        currency=matched.currency,
                        unit=matched.unit,
                        value_status=matched.value_status,
                    )
                )
                if matched.simulated_value is not None:
                    dec_out = _d(matched.simulated_value)
                    if dec_out is not None:
                        outcomes.append(dec_out)
            current = current + var.step

        if outcomes:
            min_o = min(outcomes)
            max_o = max(outcomes)
            span = (max_o - min_o).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
            drivers.append(
                SensitivityDriverImpact(
                    parameter_key=var.parameter_key,
                    min_outcome=str(min_o),
                    max_outcome=str(max_o),
                    impact_span=str(span),
                    unit=target_metric.unit,
                    currency=currency,
                )
            )

    drivers.sort(key=lambda d: Decimal(d.impact_span), reverse=True)
    return SensitivityAnalysisOut(
        simulation_run_id=run_id,
        scenario_id=scenario_id,
        target_metric_key=target_key,
        currency=currency,
        methodology=SENSITIVITY_METHODOLOGY,
        disclaimer=SENSITIVITY_DISCLAIMER,
        points=points,
        ranked_drivers=drivers,
        limitations=list(dict.fromkeys(limitations)),
    )
