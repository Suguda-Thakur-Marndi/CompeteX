"""Pure-Python domain structures and specifications for Phase 9 forecasting."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from app.models.forecasting import (
    ForecastConfidenceTier,
    ForecastEligibility,
    ForecastModelValidationStatus,
)

SUPPORTED_HORIZONS: tuple[int, ...] = (7, 14, 30, 60, 90)
FORECAST_DISCLAIMER = (
    "Forecasts are statistical estimates derived from observed historical price series and model "
    "assumptions. Prediction intervals and expected trajectories do not guarantee future market "
    "pricing, demand, revenue, or competitor behavior."
)


@dataclass(frozen=True, slots=True)
class ModelSpec:
    """Static definition of a reproducible deterministic forecasting model."""

    model_key: str
    model_version: str
    display_name: str
    category: str
    requires_min_observations: int
    requires_min_span_days: int
    supports_seasonality: bool
    seasonal_period: int | None
    complexity_rank: int
    hyperparameters: dict[str, Any]
    description: str
    limitations: list[str]


@dataclass(frozen=True, slots=True)
class PreparedPoint:
    """Single historical price observation normalized chronologically before training cutoff."""

    observation_id: UUID
    observed_at: datetime
    obs_date: date
    price: Decimal
    original_price: Decimal | None
    currency_code: str
    is_discounted: bool
    availability: str | None
    data_quality_status: str
    source_id: UUID
    source_url: str
    evidence_id: UUID | None
    competitor_id: UUID | None
    market_id: UUID | None
    interpolated: bool = False


@dataclass(slots=True)
class DailySeriesPoint:
    """Aggregated chronological daily series point preserving non-invented gap semantics."""

    obs_date: date
    price: float
    price_decimal: Decimal
    observation_count: int
    has_discount: bool
    availability_states: list[str]
    source_observation_ids: list[str]
    interpolated: bool = False


@dataclass(slots=True)
class PreparedSeries:
    """Reproducible training dataset strictly filtered at observed_at <= training_cutoff."""

    organization_id: UUID
    product_id: UUID
    product_title: str
    competitor_id: UUID | None
    competitor_name: str | None
    market_id: UUID | None
    country_code: str | None
    currency_code: str
    target_currency: str | None
    fx_fallback_policy: str
    training_cutoff: datetime
    window_days: int
    raw_points: list[PreparedPoint] = field(default_factory=list)
    valid_points: list[PreparedPoint] = field(default_factory=list)
    daily_series: list[DailySeriesPoint] = field(default_factory=list)
    duplicate_timestamps_count: int = 0
    zero_or_invalid_count: int = 0
    missing_periods_count: int = 0
    interpolated_points_count: int = 0
    sampling_frequency_hours: float | None = None
    data_freshness: str = "unknown"
    source_reliability_ratio: float = 0.0
    matching_quality_score: float = 0.0
    fx_provenance: list[dict[str, Any]] = field(default_factory=list)
    fx_unavailable_count: int = 0
    mixed_currencies_detected: bool = False
    limitations: list[str] = field(default_factory=list)


@dataclass(slots=True)
class EligibilityAssessment:
    """Deterministic eligibility diagnosis per product and per candidate model."""

    product_id: UUID
    product_title: str
    competitor_name: str | None
    country_code: str | None
    currency_code: str
    training_cutoff: datetime
    overall_status: ForecastEligibility
    reasons: list[str]
    observation_count: int
    distinct_days: int
    span_days: float
    zero_or_invalid_count: int
    duplicate_timestamps_count: int
    missing_periods_count: int
    data_freshness: str
    eligible_models: list[str]
    supported_horizons: list[int]
    blocked_horizons: dict[str, str]
    model_eligibility: dict[str, str]
    validation_status_note: str = ForecastModelValidationStatus.NOT_VALIDATED.value


@dataclass(slots=True)
class ModelFitOutput:
    """Deterministic fitted forecast values and training residuals."""

    model_key: str
    model_version: str
    point_forecasts: list[float]
    in_sample_residuals: list[float]
    fitted_parameters: dict[str, Any]
    validation_passed: bool = True
    failure_reason: str | None = None


@dataclass(slots=True)
class MetricSummary:
    """Quantitative accuracy metrics computed strictly over held-out test folds."""

    mae: Decimal | None
    rmse: Decimal | None
    mape: Decimal | None
    mape_note: str | None
    smape: Decimal | None
    wape: Decimal | None
    mean_bias: Decimal | None
    pi_coverage: Decimal | None
    test_points: int


@dataclass(slots=True)
class BacktestModelResult:
    """Backtesting outcome for one candidate model compared against Naive baseline."""

    model_key: str
    model_version: str
    complexity_rank: int
    validation_status: ForecastModelValidationStatus
    metrics: MetricSummary
    baseline_mae: Decimal | None
    baseline_rmse: Decimal | None
    beats_baseline: bool | None
    fold_count: int
    error_reason: str | None = None


@dataclass(slots=True)
class ConfidenceAssessment:
    """Decomposed forecast confidence separating data quality, model skill, and volatility."""

    tier: ForecastConfidenceTier
    factors: dict[str, Any]
    explanation: str
