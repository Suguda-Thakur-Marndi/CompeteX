"""Empirical prediction-interval computation grounded in out-of-sample/training residuals."""

from __future__ import annotations

import math
from decimal import Decimal

from app.analytics.currency_conversion import round_monetary_amount

INTERVAL_METHODOLOGY = (
    "Empirical 80%/90% symmetric normal-approximation residual bands scaled by horizon step "
    "(half_width_h = z * sigma_residual * sqrt(h)), clamped at 0.00 for non-negative retail "
    "pricing. When residual variance collapses to zero on constant series, a conservative "
    "percentage spread is intentionally omitted until variation exists. Prediction intervals "
    "characterize historical residual dispersion, never guaranteed future bounds."
)

# 90% two-sided normal z-multiplier (approx)
DEFAULT_Z_90 = 1.645


def residual_scale(residuals: list[float]) -> float | None:
    """Compute sample root-mean-square residual scale when >= 2 residuals are available."""
    finite = [r for r in residuals if math.isfinite(r)]
    if len(finite) < 2:
        return None
    dof = max(1, len(finite) - 1)
    var = sum(r * r for r in finite) / dof
    sigma = math.sqrt(var)
    return sigma if math.isfinite(sigma) else None


def build_prediction_intervals(
    *,
    point_forecasts: list[float],
    residuals: list[float],
    currency_code: str,
    z_multiplier: float = DEFAULT_Z_90,
) -> tuple[list[Decimal | None], list[Decimal | None], str]:
    """Return lower_bounds, upper_bounds, and explicit interval methodology explanation."""
    sigma = residual_scale(residuals)
    if sigma is None:
        return (
            [None] * len(point_forecasts),
            [None] * len(point_forecasts),
            (
                "Prediction intervals marked unavailable because fewer than 2 in-sample/validation "
                "residuals exist. " + INTERVAL_METHODOLOGY
            ),
        )

    lowers: list[Decimal | None] = []
    uppers: list[Decimal | None] = []
    for idx, pt in enumerate(point_forecasts, start=1):
        half_width = z_multiplier * sigma * math.sqrt(idx)
        lo_raw = max(0.0, pt - half_width)
        hi_raw = max(lo_raw, pt + half_width)
        lowers.append(round_monetary_amount(Decimal(str(round(lo_raw, 6))), currency_code))
        uppers.append(round_monetary_amount(Decimal(str(round(hi_raw, 6))), currency_code))
    return lowers, uppers, INTERVAL_METHODOLOGY
