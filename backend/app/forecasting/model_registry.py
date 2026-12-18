"""Forecast model registry defining deterministic versions, bounds, and execution dispatch."""

from __future__ import annotations

from collections.abc import Callable

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError
from app.forecasting.baselines import fit_naive, fit_seasonal_naive
from app.forecasting.models import ModelFitOutput, ModelSpec
from app.forecasting.statistical_models import (
    fit_arima_differenced_ar,
    fit_holt_trend,
    fit_holt_winters_seasonal,
    fit_moving_average,
    fit_simple_exponential_smoothing,
)
from app.models.forecasting import ForecastModelRegistry, ForecastModelValidationStatus

FitFn = Callable[[list[float], int], ModelFitOutput]


MODEL_SPECS: tuple[ModelSpec, ...] = (
    ModelSpec(
        model_key="naive",
        model_version="1.0.0",
        display_name="Naive Random-Walk Baseline",
        category="baseline",
        requires_min_observations=3,
        requires_min_span_days=2,
        supports_seasonality=False,
        seasonal_period=None,
        complexity_rank=1,
        hyperparameters={"carry_last": True},
        description="Repeats the most recent valid daily price as a zero-drift benchmark.",
        limitations=["Assumes no trend or seasonality; flat horizon extrapolation."],
    ),
    ModelSpec(
        model_key="moving_average",
        model_version="1.0.0",
        display_name="Trailing Moving Average",
        category="smoothing",
        requires_min_observations=5,
        requires_min_span_days=4,
        supports_seasonality=False,
        seasonal_period=None,
        complexity_rank=2,
        hyperparameters={"max_window": 5},
        description="Equal-weight trailing mean dampening single-day price noise.",
        limitations=["Lags persistent directional price shifts."],
    ),
    ModelSpec(
        model_key="simple_exponential_smoothing",
        model_version="1.0.0",
        display_name="Simple Exponential Smoothing (SES)",
        category="exponential_smoothing",
        requires_min_observations=5,
        requires_min_span_days=4,
        supports_seasonality=False,
        seasonal_period=None,
        complexity_rank=3,
        hyperparameters={"alpha_grid": [0.15, 0.25, 0.35, 0.5, 0.65, 0.8]},
        description="Grid-tuned exponentially decaying level model for stationary level shifts.",
        limitations=["Flat multi-step forecasts; unsuitable for strong trending series."],
    ),
    ModelSpec(
        model_key="holt_trend",
        model_version="1.0.0",
        display_name="Holt Damped Linear Trend",
        category="exponential_smoothing",
        requires_min_observations=8,
        requires_min_span_days=7,
        supports_seasonality=False,
        seasonal_period=None,
        complexity_rank=4,
        hyperparameters={"damping_phi": 0.85},
        description="Additive damped local linear trend preventing long-horizon slope blowup.",
        limitations=["Does not capture recurring day-of-week promotional cycles."],
    ),
    ModelSpec(
        model_key="seasonal_naive",
        model_version="1.0.0",
        display_name="Weekly Seasonal Naive Baseline",
        category="baseline_seasonal",
        requires_min_observations=14,
        requires_min_span_days=13,
        supports_seasonality=True,
        seasonal_period=7,
        complexity_rank=5,
        hyperparameters={"seasonal_period": 7},
        description="Repeats prices observed one full 7-day cycle prior (>= 2 cycles required).",
        limitations=["Requires at least 14 daily observations across 2 weekly cycles."],
    ),
    ModelSpec(
        model_key="holt_winters",
        model_version="1.0.0",
        display_name="Holt-Winters Additive Damped Seasonal",
        category="exponential_smoothing_seasonal",
        requires_min_observations=14,
        requires_min_span_days=13,
        supports_seasonality=True,
        seasonal_period=7,
        complexity_rank=6,
        hyperparameters={"seasonal_period": 7, "damping_phi": 0.85},
        description="Jointly estimates damped level, slope, and weekly additive seasonality.",
        limitations=["Requires >= 2 full weekly cycles; sensitive to abrupt regimen changes."],
    ),
    ModelSpec(
        model_key="arima_210",
        model_version="1.0.0",
        display_name="ARIMA(2, 1, 0) Differenced AR",
        category="autoregressive",
        requires_min_observations=12,
        requires_min_span_days=11,
        supports_seasonality=False,
        seasonal_period=None,
        complexity_rank=7,
        hyperparameters={"p": 2, "d": 1, "q": 0, "ridge": 1e-3},
        description=(
            "First-differenced second-order autoregressive model solved via ridge OLS with "
            "explicit characteristic root stationarity validation."
        ),
        limitations=[
            "Fails safely to MODEL_VALIDATION_FAILED on non-stationary difference dynamics."
        ],
    ),
)

_SPEC_MAP: dict[str, ModelSpec] = {spec.model_key: spec for spec in MODEL_SPECS}


def get_model_spec(model_key: str) -> ModelSpec:
    spec = _SPEC_MAP.get(model_key.strip().lower())
    if spec is None:
        raise NotFoundError(f"Forecasting model '{model_key}' is not registered.")
    return spec


def run_model_fit(model_key: str, values: list[float], *, horizon: int) -> ModelFitOutput:
    """Dispatch deterministic pure-Python forecaster by registered model_key."""
    key = model_key.strip().lower()
    if key == "naive":
        return fit_naive(values, horizon=horizon)
    if key == "seasonal_naive":
        return fit_seasonal_naive(values, horizon=horizon, seasonal_period=7)
    if key == "moving_average":
        return fit_moving_average(values, horizon=horizon, window=5)
    if key == "simple_exponential_smoothing":
        return fit_simple_exponential_smoothing(values, horizon=horizon)
    if key == "holt_trend":
        return fit_holt_trend(values, horizon=horizon, damping_phi=0.85)
    if key == "holt_winters":
        return fit_holt_winters_seasonal(values, horizon=horizon, seasonal_period=7)
    if key == "arima_210":
        return fit_arima_differenced_ar(values, horizon=horizon)
    raise NotFoundError(f"Forecasting model '{model_key}' is not registered.")


async def sync_model_registry(session: AsyncSession) -> list[ForecastModelRegistry]:
    """Ensure canonical Phase 9 models exist in PostgreSQL without overwriting eval statuses."""
    existing_rows = list((await session.execute(select(ForecastModelRegistry))).scalars().all())
    by_key_ver = {(row.model_key, row.model_version): row for row in existing_rows}

    result: list[ForecastModelRegistry] = []
    for spec in MODEL_SPECS:
        row = by_key_ver.get((spec.model_key, spec.model_version))
        if row is None:
            row = ForecastModelRegistry(
                model_key=spec.model_key,
                model_version=spec.model_version,
                display_name=spec.display_name,
                category=spec.category,
                validation_status=ForecastModelValidationStatus.NOT_VALIDATED.value,
                requires_min_observations=spec.requires_min_observations,
                requires_min_span_days=spec.requires_min_span_days,
                supports_seasonality=spec.supports_seasonality,
                seasonal_period=spec.seasonal_period,
                hyperparameters_json=spec.hyperparameters,
                description=spec.description,
                limitations=spec.limitations,
            )
            session.add(row)
        else:
            row.display_name = spec.display_name
            row.category = spec.category
            row.requires_min_observations = spec.requires_min_observations
            row.requires_min_span_days = spec.requires_min_span_days
            row.supports_seasonality = spec.supports_seasonality
            row.seasonal_period = spec.seasonal_period
            row.hyperparameters_json = spec.hyperparameters
            row.description = spec.description
            row.limitations = spec.limitations
        result.append(row)

    await session.flush()
    return result
