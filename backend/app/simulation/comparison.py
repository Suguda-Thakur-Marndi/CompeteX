"""Deterministic multi-scenario comparability validation and side-by-side matrix engine."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from app.core.exceptions import AppError
from app.models.simulation import AssumptionSourceType
from app.simulation.schemas import SimulationComparisonRowOut, SimulationRunOut

COMPARISON_METHODOLOGY = (
    "Compares persisted SimulationRuns pinned to immutable baseline_snapshot and "
    "assumptions_snapshot payloads. Enforces currency consistency across compared monetary metrics "
    "and surfaces baseline/market/product alignment warnings when cohorts differ."
)


def build_comparison_summary(
    *,
    runs: list[SimulationRunOut],
    target_currency: str | None = None,
) -> tuple[list[SimulationComparisonRowOut], list[dict[str, Any]], list[str]]:
    """Validate comparability across runs and compute structured alignment rows & metric matrix."""
    if len(runs) < 2:
        raise AppError(
            "Select at least 2 completed simulation runs to build a comparison.",
            code="COMPARISON_TOO_FEW_RUNS",
            status_code=422,
        )

    currencies = {
        (r.baseline_snapshot.target_currency or r.baseline_snapshot.observed_currency or "").upper()
        for r in runs
        if (r.baseline_snapshot.target_currency or r.baseline_snapshot.observed_currency)
    }
    if target_currency and currencies and currencies != {target_currency.upper()}:
        raise AppError(
            f"Runs use currencies {sorted(currencies)} which differ from requested target_currency "
            f"'{target_currency.upper()}'. Re-run scenarios in '{target_currency.upper()}' first.",
            code="COMPARISON_CURRENCY_MISMATCH",
            status_code=422,
        )
    if len(currencies) > 1:
        raise AppError(
            f"Cannot combine simulation runs evaluated in conflicting currencies: "
            f"{sorted(currencies)}. Execute runs against a shared target_currency via "
            "Frankfurter FX normalization first.",
            code="COMPARISON_CURRENCY_MISMATCH",
            status_code=422,
        )

    warnings: list[str] = []
    products = {r.baseline_snapshot.product_id for r in runs if r.baseline_snapshot.product_id}
    markets = {
        r.baseline_snapshot.market_country_code
        for r in runs
        if r.baseline_snapshot.market_country_code
    }
    if len(products) > 1:
        warnings.append(
            "Compared scenarios target multiple distinct products; inspect product identity "
            "before direct comparison."
        )
    if len(markets) > 1:
        warnings.append(f"Compared scenarios span distinct markets ({', '.join(sorted(markets))}).")

    rows: list[SimulationComparisonRowOut] = []
    metrics_by_key: dict[str, dict[str, Any]] = defaultdict(lambda: {"values_by_run": {}})

    for idx, run in enumerate(runs):
        primary_metric = next(
            (
                m
                for m in run.results
                if m.value_status != "unavailable" and m.simulated_value is not None
            ),
            run.results[0] if run.results else None,
        )
        user_assumptions = [
            f"{a.assumption_key}={a.assumption_value}{' ' + a.currency if a.currency else ''}"
            for a in run.assumptions_snapshot
            if a.source_type == AssumptionSourceType.USER_INPUT
        ]
        rows.append(
            SimulationComparisonRowOut(
                simulation_run_id=str(run.id),
                scenario_id=str(run.scenario_id),
                scenario_name=run.scenario_name or str(run.scenario_id)[:8],
                scenario_type=run.scenario_type.value if run.scenario_type else "unknown",
                display_order=idx,
                market_country_code=run.baseline_snapshot.market_country_code,
                currency=run.baseline_snapshot.target_currency
                or run.baseline_snapshot.observed_currency,
                baseline_price=run.baseline_snapshot.observed_price_target_currency
                or run.baseline_snapshot.observed_price,
                simulated_primary_value=primary_metric.simulated_value if primary_metric else None,
                primary_metric_key=primary_metric.metric_key if primary_metric else None,
                primary_delta=primary_metric.difference_value if primary_metric else None,
                primary_pct_delta=primary_metric.percentage_difference if primary_metric else None,
                confidence_score=run.confidence_score,
                confidence_tier=run.confidence_tier,
                assumptions_count=len(user_assumptions),
                key_assumptions=user_assumptions[:6],
                warnings=list(run.warnings),
            )
        )
        for m in run.results:
            entry = metrics_by_key[m.metric_key]
            entry["metric_key"] = m.metric_key
            entry["metric_label"] = m.metric_label
            entry["unit"] = m.unit
            entry["currency"] = m.currency
            entry["values_by_run"][str(run.id)] = {
                "baseline_value": m.baseline_value,
                "simulated_value": m.simulated_value,
                "difference_value": m.difference_value,
                "percentage_difference": m.percentage_difference,
                "display_value": m.display_value,
                "value_status": m.value_status.value,
            }

    return rows, list(metrics_by_key.values()), list(dict.fromkeys(warnings))
