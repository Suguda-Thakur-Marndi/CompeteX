"""Cutoff-isolated deterministic feature extraction for historical price series."""

from __future__ import annotations

import math
from collections import Counter
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from app.forecasting.models import PreparedSeries


def _sample_std(values: list[float]) -> float | None:
    if len(values) < 2:
        return None
    mean = sum(values) / len(values)
    var = sum((v - mean) ** 2 for v in values) / (len(values) - 1)
    return math.sqrt(var)


def compute_feature_snapshot(series: PreparedSeries) -> dict[str, Any]:
    """Compute time-series features strictly from prepared points <= training_cutoff."""
    daily = series.daily_series
    valid = series.valid_points
    cutoff_asserted = all(pt.observed_at <= series.training_cutoff for pt in valid)
    if not cutoff_asserted:
        raise ValueError("Data leakage violation: feature computation saw post-cutoff points.")

    prices = [pt.price for pt in daily]
    pct_changes: list[float] = []
    abs_diffs: list[float] = []
    for idx in range(1, len(prices)):
        prev_p = prices[idx - 1]
        cur_p = prices[idx]
        abs_diffs.append(cur_p - prev_p)
        if prev_p > 1e-6:
            pct_changes.append(((cur_p - prev_p) / prev_p) * 100.0)

    rolling_7 = prices[-min(7, len(prices)) :] if prices else []
    rolling_mean = (sum(rolling_7) / len(rolling_7)) if rolling_7 else None
    rolling_std = _sample_std(rolling_7)
    volatility_pct = (
        round((rolling_std / rolling_mean) * 100.0, 4)
        if rolling_std is not None and rolling_mean and rolling_mean > 1e-6
        else None
    )

    discount_count = sum(1 for pt in valid if pt.is_discounted)
    discount_frequency = round(discount_count / len(valid), 4) if valid else None

    avail_known = [pt.availability for pt in valid if pt.availability]
    in_stock_count = sum(
        1 for a in avail_known if a.lower() in {"in_stock", "available", "instock", "yes", "true"}
    )
    availability_rate = round(in_stock_count / len(avail_known), 4) if avail_known else None

    dow_counts = Counter(pt.obs_date.strftime("%a") for pt in daily)
    month_counts = Counter(pt.obs_date.strftime("%Y-%m") for pt in daily)

    last_price = prices[-1] if prices else None
    prev_price = prices[-2] if len(prices) >= 2 else None
    latest_pct_change = (
        round(((last_price - prev_price) / prev_price) * 100.0, 4)
        if last_price is not None and prev_price is not None and prev_price > 1e-6
        else None
    )

    return {
        "training_cutoff": series.training_cutoff.astimezone(UTC).isoformat(),
        "observation_count": len(valid),
        "distinct_days": len(daily),
        "duplicate_timestamps_count": series.duplicate_timestamps_count,
        "missing_periods_count": series.missing_periods_count,
        "interpolated_points_count": series.interpolated_points_count,
        "zero_or_invalid_count": series.zero_or_invalid_count,
        "sampling_frequency_hours": (
            Decimal(str(round(series.sampling_frequency_hours, 2)))
            if series.sampling_frequency_hours is not None
            else None
        ),
        "volatility_pct": Decimal(str(volatility_pct)) if volatility_pct is not None else None,
        "discount_frequency": (
            Decimal(str(discount_frequency)) if discount_frequency is not None else None
        ),
        "availability_rate": (
            Decimal(str(availability_rate)) if availability_rate is not None else None
        ),
        "summary": {
            "latest_price": round(last_price, 4) if last_price is not None else None,
            "latest_diff": round(abs_diffs[-1], 4) if abs_diffs else None,
            "latest_pct_change": latest_pct_change,
            "rolling_7d_mean": round(rolling_mean, 4) if rolling_mean is not None else None,
            "rolling_7d_std": round(rolling_std, 4) if rolling_std is not None else None,
            "min_observed": round(min(prices), 4) if prices else None,
            "max_observed": round(max(prices), 4) if prices else None,
            "day_of_week_distribution": dict(dow_counts),
            "month_distribution": dict(month_counts),
            "cutoff_enforced_utc": datetime.now(UTC).isoformat(),
        },
        "source_observation_ids": [str(pt.observation_id) for pt in valid],
    }
