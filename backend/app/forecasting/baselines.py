"""Deterministic baseline forecasting models (Naive and Seasonal Naive)."""

from __future__ import annotations

from app.forecasting.models import ModelFitOutput


def fit_naive(values: list[float], *, horizon: int) -> ModelFitOutput:
    """Random-walk Naive baseline: repeats last observed valid price across the horizon."""
    if len(values) < 2:
        return ModelFitOutput(
            model_key="naive",
            model_version="1.0.0",
            point_forecasts=[],
            in_sample_residuals=[],
            fitted_parameters={},
            validation_passed=False,
            failure_reason="Naive baseline requires at least 2 daily price observations.",
        )

    last_val = max(0.0, values[-1])
    residuals = [values[i] - values[i - 1] for i in range(1, len(values))]
    forecasts = [last_val for _ in range(horizon)]
    return ModelFitOutput(
        model_key="naive",
        model_version="1.0.0",
        point_forecasts=forecasts,
        in_sample_residuals=residuals,
        fitted_parameters={"last_observed": round(last_val, 6)},
        validation_passed=True,
    )


def fit_seasonal_naive(
    values: list[float],
    *,
    horizon: int,
    seasonal_period: int = 7,
) -> ModelFitOutput:
    """Seasonal Naive baseline requiring >= 2 complete seasonal cycles."""
    if len(values) < 2 * seasonal_period:
        return ModelFitOutput(
            model_key="seasonal_naive",
            model_version="1.0.0",
            point_forecasts=[],
            in_sample_residuals=[],
            fitted_parameters={"seasonal_period": seasonal_period},
            validation_passed=False,
            failure_reason=(
                f"Seasonal Naive requires at least {2 * seasonal_period} observations "
                f"(2 cycles of {seasonal_period}d); observed {len(values)}."
            ),
        )

    residuals = [
        values[i] - values[i - seasonal_period] for i in range(seasonal_period, len(values))
    ]
    forecasts = [
        max(0.0, values[len(values) - seasonal_period + (h % seasonal_period)])
        for h in range(horizon)
    ]
    return ModelFitOutput(
        model_key="seasonal_naive",
        model_version="1.0.0",
        point_forecasts=forecasts,
        in_sample_residuals=residuals,
        fitted_parameters={"seasonal_period": seasonal_period},
        validation_passed=True,
    )
