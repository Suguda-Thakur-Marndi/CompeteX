"""Pydantic v2 request and response schemas for Phase 9 Forecasting API."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.forecasting.models import FORECAST_DISCLAIMER, SUPPORTED_HORIZONS
from app.models.forecasting import (
    AnomalyStatus,
    ForecastConfidenceTier,
    ForecastEligibility,
    ForecastModelValidationStatus,
)


class EligibilityProductOut(BaseModel):
    product_id: UUID
    product_title: str
    competitor_name: str | None = None
    country_code: str | None = None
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


class EligibilitySummaryOut(BaseModel):
    organization_id: UUID
    evaluated_at: datetime
    total_products: int
    status_counts: dict[str, int]
    items: list[EligibilityProductOut]
    methodology: str


class ForecastCreateRequest(BaseModel):
    organization_id: UUID | None = None
    product_id: UUID
    market_id: UUID | None = None
    horizon_days: int = Field(default=7, ge=1, le=90)
    window_days: int = Field(default=180, ge=7, le=365)
    model_key: str | None = Field(
        default=None,
        description="Optional registered model_key; omit for backtest-selected parsimonious model.",
    )
    target_currency: str | None = Field(default=None, max_length=8)
    fx_fallback_policy: Literal["strict", "prior_available"] = "strict"
    training_cutoff: datetime | None = None
    include_ai_explanation: bool = True
    idempotency_key: str | None = Field(default=None, max_length=128)
    async_mode: bool = False

    @field_validator("horizon_days")
    @classmethod
    def validate_supported_horizon(cls, value: int) -> int:
        if value not in SUPPORTED_HORIZONS:
            raise ValueError(f"horizon_days must be one of {list(SUPPORTED_HORIZONS)}.")
        return value


class ForecastPredictionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    step_index: int
    target_date: date
    predicted_price: Decimal
    lower_bound: Decimal | None = None
    upper_bound: Decimal | None = None
    currency_code: str
    is_baseline_reference: bool = False


class ForecastHistoricalPointOut(BaseModel):
    obs_date: date
    price: Decimal
    observation_count: int
    has_discount: bool = False
    interpolated: bool = False


class ForecastRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    job_id: UUID | None = None
    product_id: UUID | None = None
    competitor_id: UUID | None = None
    market_id: UUID | None = None
    product_title_snapshot: str
    currency_code: str
    target_currency: str | None = None
    fx_fallback_policy: str
    fx_provenance_summary: dict[str, Any] = Field(default_factory=dict)

    model_key: str
    model_version: str
    horizon_days: int
    window_days: int
    training_cutoff: datetime
    training_window_start: datetime | None = None
    training_window_end: datetime | None = None

    eligibility_status: str
    eligibility_reasons: list[str] = Field(default_factory=list)
    confidence_tier: str
    confidence_factors: dict[str, Any] = Field(default_factory=dict)
    data_freshness: str

    input_observation_count: int
    input_distinct_days: int
    input_span_days: Decimal
    input_observation_ids: list[str] = Field(default_factory=list)
    historical_series_snapshot: list[dict[str, Any]] = Field(default_factory=list)
    baseline_comparison: dict[str, Any] = Field(default_factory=dict)

    status: str
    ai_used: bool = False
    ai_provider: str | None = None
    ai_model: str | None = None
    narrative_summary: str = ""
    methodology: str
    interval_methodology: str = ""
    limitations: list[str] = Field(default_factory=list)
    disclaimer: str = FORECAST_DISCLAIMER
    created_at: datetime
    predictions: list[ForecastPredictionOut] = Field(default_factory=list)


class ForecastModelOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    model_key: str
    model_version: str
    display_name: str
    category: str
    validation_status: str
    requires_min_observations: int
    requires_min_span_days: int
    supports_seasonality: bool
    seasonal_period: int | None = None
    hyperparameters_json: dict[str, Any] = Field(default_factory=dict)
    description: str
    limitations: list[str] = Field(default_factory=list)


class BacktestCreateRequest(BaseModel):
    organization_id: UUID | None = None
    product_id: UUID
    market_id: UUID | None = None
    model_key: str | None = None
    eval_horizon: int = Field(default=3, ge=1, le=14)
    window_days: int = Field(default=180, ge=7, le=365)
    target_currency: str | None = Field(default=None, max_length=8)
    fx_fallback_policy: Literal["strict", "prior_available"] = "strict"
    training_cutoff: datetime | None = None


class ForecastEvaluationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    product_id: UUID | None = None
    market_id: UUID | None = None
    forecast_run_id: UUID | None = None
    currency_code: str
    model_key: str
    model_version: str
    evaluation_methodology: str
    horizon_days: int
    training_window_start: datetime | None = None
    training_window_end: datetime | None = None
    test_window_start: datetime | None = None
    test_window_end: datetime | None = None
    observation_count: int
    fold_count: int
    mae: Decimal | None = None
    rmse: Decimal | None = None
    mape: Decimal | None = None
    mape_note: str | None = None
    smape: Decimal | None = None
    wape: Decimal | None = None
    mean_bias: Decimal | None = None
    pi_coverage: Decimal | None = None
    baseline_model_key: str
    baseline_mae: Decimal | None = None
    baseline_rmse: Decimal | None = None
    beats_baseline: bool | None = None
    validation_status: str
    details_json: dict[str, Any] = Field(default_factory=dict)
    evaluated_at: datetime


class BacktestRunOut(BaseModel):
    organization_id: UUID
    product_id: UUID
    currency_code: str
    eligibility_status: ForecastEligibility
    recommended_model_key: str | None = None
    evaluations: list[ForecastEvaluationOut]
    limitations: list[str] = Field(default_factory=list)


class MarketAnomalyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    product_id: UUID | None = None
    competitor_id: UUID | None = None
    market_id: UUID | None = None
    price_observation_id: UUID | None = None
    evidence_id: UUID | None = None
    alert_event_id: UUID | None = None
    anomaly_type: str
    severity: str
    status: str
    currency_code: str
    observed_price: Decimal
    reference_mean: Decimal | None = None
    reference_median: Decimal | None = None
    z_score: Decimal | None = None
    mad_score: Decimal | None = None
    pct_change: Decimal | None = None
    detection_method: str
    reference_window_days: int
    source_url: str | None = None
    summary: str
    explanation: str
    metadata_json: dict[str, Any] = Field(default_factory=dict)
    observed_at: datetime
    detected_at: datetime
    reviewed_at: datetime | None = None
    resolution_note: str | None = None


class AnomalyStatusUpdateRequest(BaseModel):
    organization_id: UUID | None = None
    status: AnomalyStatus
    resolution_note: str | None = Field(default=None, max_length=1000)


class OverviewForecastDashboardOut(BaseModel):
    organization_id: UUID
    total_products: int
    eligible_products_count: int
    limited_history_count: int
    insufficient_data_count: int
    stale_or_invalid_count: int
    active_runs_count: int
    completed_runs_count: int
    validated_models_count: int
    open_anomalies_count: int
    disclaimer: str = FORECAST_DISCLAIMER
    eligibility_distribution: dict[str, int]
    recent_runs: list[ForecastRunOut]
    recent_anomalies: list[MarketAnomalyOut]
    model_statuses: list[dict[str, str]] = Field(default_factory=list)


_ = ForecastModelValidationStatus
_ = ForecastConfidenceTier
