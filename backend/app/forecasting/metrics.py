"""Deterministic time-series accuracy metrics with strict zero/near-zero guards."""

from __future__ import annotations

import math
from decimal import Decimal

from app.analytics.currency_conversion import round_monetary_amount
from app.forecasting.models import MetricSummary

_NEAR_ZERO_EPS = 1e-6


def _to_dec(value: float | None, places: int = 4) -> Decimal | None:
    if value is None or not math.isfinite(value):
        return None
    q = Decimal("10") ** (-places)
    return Decimal(str(round(value, places + 2))).quantize(q)


def compute_forecast_metrics(
    *,
    actuals: list[float],
    predicted: list[float],
    currency_code: str,
    lowers: list[float | None] | None = None,
    uppers: list[float | None] | None = None,
) -> MetricSummary:
    """Compute MAE, RMSE, zero-guarded MAPE, sMAPE, WAPE, mean bias, and PI coverage."""
    if not actuals or len(actuals) != len(predicted):
        return MetricSummary(
            mae=None,
            rmse=None,
            mape=None,
            mape_note="No matched prediction/actual pairs available for evaluation.",
            smape=None,
            wape=None,
            mean_bias=None,
            pi_coverage=None,
            test_points=0,
        )

    n = len(actuals)
    abs_errors: list[float] = []
    sq_errors: list[float] = []
    signed_errors: list[float] = []
    smape_terms: list[float] = []
    abs_actual_sum = 0.0
    zero_or_near_zero_count = 0
    mape_terms: list[float] = []

    for a, p in zip(actuals, predicted, strict=True):
        err = p - a
        ae = abs(err)
        abs_errors.append(ae)
        sq_errors.append(err * err)
        signed_errors.append(err)
        abs_actual_sum += abs(a)

        denom_smape = abs(a) + abs(p)
        if denom_smape > _NEAR_ZERO_EPS:
            smape_terms.append((2.0 * ae / denom_smape) * 100.0)

        if abs(a) <= _NEAR_ZERO_EPS:
            zero_or_near_zero_count += 1
        else:
            mape_terms.append((ae / abs(a)) * 100.0)

    mae_val = sum(abs_errors) / n
    rmse_val = math.sqrt(sum(sq_errors) / n)
    bias_val = sum(signed_errors) / n
    smape_val = (sum(smape_terms) / len(smape_terms)) if smape_terms else None
    wape_val = (
        ((sum(abs_errors) / abs_actual_sum) * 100.0) if abs_actual_sum > _NEAR_ZERO_EPS else None
    )

    if zero_or_near_zero_count > 0:
        mape_val: float | None = None
        mape_note = (
            f"MAPE omitted because {zero_or_near_zero_count} evaluation observation(s) have "
            "zero or near-zero actual price; MAE, RMSE, and sMAPE are reported instead."
        )
    elif mape_terms:
        mape_val = sum(mape_terms) / len(mape_terms)
        mape_note = None
    else:
        mape_val = None
        mape_note = "MAPE unavailable due to empty non-zero evaluation slice."

    pi_cov: Decimal | None = None
    if lowers is not None and uppers is not None and len(lowers) == n and len(uppers) == n:
        hits = 0
        counted = 0
        for a, lo, hi in zip(actuals, lowers, uppers, strict=True):
            if lo is not None and hi is not None:
                counted += 1
                if lo <= a <= hi:
                    hits += 1
        if counted > 0:
            pi_cov = _to_dec(hits / counted, 4)

    # Quantize MAE/RMSE using money-safe 4dp precision while exposing Decimal
    _ = round_monetary_amount(Decimal("0.00"), currency_code)
    return MetricSummary(
        mae=_to_dec(mae_val, 4),
        rmse=_to_dec(rmse_val, 4),
        mape=_to_dec(mape_val, 4),
        mape_note=mape_note,
        smape=_to_dec(smape_val, 4),
        wape=_to_dec(wape_val, 4),
        mean_bias=_to_dec(bias_val, 4),
        pi_coverage=pi_cov,
        test_points=n,
    )
