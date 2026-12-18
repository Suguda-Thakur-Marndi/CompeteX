"""SQLAlchemy ORM models and domain enums for Phase 9 Predictive Forecasting & Anomalies."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class ForecastEligibility(StrEnum):
    """Deterministic time-series sufficiency and validation classification."""

    ELIGIBLE = "ELIGIBLE"
    LIMITED_HISTORY = "LIMITED_HISTORY"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"
    STALE_DATA = "STALE_DATA"
    INVALID_HISTORY = "INVALID_HISTORY"
    INSUFFICIENT_SEASONALITY = "INSUFFICIENT_SEASONALITY"
    MODEL_VALIDATION_FAILED = "MODEL_VALIDATION_FAILED"


class ForecastConfidenceTier(StrEnum):
    """Transparent forecast confidence tiers separate from business impact."""

    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"
    INSUFFICIENT = "INSUFFICIENT"


class ForecastStatus(StrEnum):
    """Execution status of bounded forecasting jobs and persisted forecast runs."""

    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    INSUFFICIENT_DATA = "insufficient_data"
    FAILED = "failed"
    CANCELLED = "cancelled"


class ForecastModelValidationStatus(StrEnum):
    """Model registry validation state grounded in backtesting evidence."""

    VALIDATED = "VALIDATED"
    NOT_VALIDATED = "NOT_VALIDATED"
    OUTPERFORMED_BY_BASELINE = "OUTPERFORMED_BY_BASELINE"


class AnomalyType(StrEnum):
    """Deterministic market and data-quality anomaly classifications."""

    PRICE_SPIKE = "PRICE_SPIKE"
    PRICE_DROP = "PRICE_DROP"
    UNUSUAL_DISCOUNT = "UNUSUAL_DISCOUNT"
    COMPETITOR_DIVERGENCE = "COMPETITOR_DIVERGENCE"
    DATA_QUALITY_ANOMALY = "DATA_QUALITY_ANOMALY"


class AnomalyStatus(StrEnum):
    """Human review lifecycle for detected anomalies."""

    OPEN = "open"
    ACKNOWLEDGED = "acknowledged"
    RESOLVED = "resolved"
    DISMISSED = "dismissed"


class ForecastModelRegistry(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Canonical registry of deterministic baseline and statistical forecasting models."""

    __tablename__ = "forecast_model_registry"
    __table_args__ = (
        UniqueConstraint("model_key", "model_version", name="uq_forecast_model_key_ver"),
    )

    model_key: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    model_version: Mapped[str] = mapped_column(String(32), default="1.0.0", nullable=False)
    display_name: Mapped[str] = mapped_column(String(160), nullable=False)
    category: Mapped[str] = mapped_column(String(48), nullable=False)
    validation_status: Mapped[str] = mapped_column(
        String(48),
        default=ForecastModelValidationStatus.NOT_VALIDATED.value,
        nullable=False,
    )
    requires_min_observations: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    requires_min_span_days: Mapped[int] = mapped_column(Integer, default=2, nullable=False)
    supports_seasonality: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false"), nullable=False
    )
    seasonal_period: Mapped[int | None] = mapped_column(Integer, nullable=True)
    hyperparameters_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    limitations: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)


class ForecastJob(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Bounded async forecasting or backtesting execution queue entry."""

    __tablename__ = "forecast_jobs"
    __table_args__ = (
        Index("ix_forecast_jobs_org_status", "organization_id", "status"),
        UniqueConstraint("organization_id", "idempotency_key", name="uq_forecast_jobs_org_idem"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    job_type: Mapped[str] = mapped_column(String(48), default="price_forecast", nullable=False)
    status: Mapped[str] = mapped_column(
        String(32), default=ForecastStatus.QUEUED.value, nullable=False
    )
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    request_payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    cancellation_requested_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)


class ForecastRun(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Immutable historical record of a forecasting execution with full cutoff & provenance."""

    __tablename__ = "forecast_runs"
    __table_args__ = (
        Index("ix_forecast_runs_org_prod", "organization_id", "product_id", "created_at"),
        Index("ix_forecast_runs_org_cutoff", "organization_id", "training_cutoff"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("forecast_jobs.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    product_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("products.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    competitor_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("competitors.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    market_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("markets.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    product_title_snapshot: Mapped[str] = mapped_column(String(500), nullable=False)
    currency_code: Mapped[str] = mapped_column(String(8), nullable=False)
    target_currency: Mapped[str | None] = mapped_column(String(8), nullable=True)
    fx_fallback_policy: Mapped[str] = mapped_column(String(32), default="strict", nullable=False)
    fx_provenance_summary: Mapped[dict[str, Any]] = mapped_column(
        JSON, default=dict, nullable=False
    )

    model_key: Mapped[str] = mapped_column(String(64), nullable=False)
    model_version: Mapped[str] = mapped_column(String(32), default="1.0.0", nullable=False)
    horizon_days: Mapped[int] = mapped_column(Integer, nullable=False)
    window_days: Mapped[int] = mapped_column(Integer, default=90, nullable=False)
    training_cutoff: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    training_window_start: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    training_window_end: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    eligibility_status: Mapped[str] = mapped_column(String(48), nullable=False)
    eligibility_reasons: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    confidence_tier: Mapped[str] = mapped_column(
        String(32), default=ForecastConfidenceTier.INSUFFICIENT.value, nullable=False
    )
    confidence_factors: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    data_freshness: Mapped[str] = mapped_column(String(32), default="unknown", nullable=False)

    input_observation_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    input_distinct_days: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    input_span_days: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), default=Decimal("0.00"), nullable=False
    )
    input_observation_ids: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    historical_series_snapshot: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, default=list, nullable=False
    )
    baseline_comparison: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)

    status: Mapped[str] = mapped_column(
        String(32), default=ForecastStatus.COMPLETED.value, nullable=False
    )
    ai_used: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    ai_provider: Mapped[str | None] = mapped_column(String(32), nullable=True)
    ai_model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    narrative_summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    methodology: Mapped[str] = mapped_column(Text, nullable=False)
    interval_methodology: Mapped[str] = mapped_column(Text, default="", nullable=False)
    limitations: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)

    predictions: Mapped[list[ForecastPrediction]] = relationship(
        back_populates="forecast_run",
        cascade="all, delete-orphan",
        order_by="ForecastPrediction.step_index",
    )


class ForecastPrediction(UUIDPrimaryKeyMixin, Base):
    """Step-by-step deterministic point and interval forecast tied to a ForecastRun."""

    __tablename__ = "forecast_predictions"
    __table_args__ = (
        Index("ix_forecast_pred_run_step", "forecast_run_id", "step_index"),
        UniqueConstraint("forecast_run_id", "step_index", name="uq_forecast_pred_run_step"),
    )

    forecast_run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("forecast_runs.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    step_index: Mapped[int] = mapped_column(Integer, nullable=False)
    target_date: Mapped[date] = mapped_column(Date, nullable=False)
    predicted_price: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    lower_bound: Mapped[Decimal | None] = mapped_column(Numeric(14, 4), nullable=True)
    upper_bound: Mapped[Decimal | None] = mapped_column(Numeric(14, 4), nullable=True)
    currency_code: Mapped[str] = mapped_column(String(8), nullable=False)
    is_baseline_reference: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    forecast_run: Mapped[ForecastRun] = relationship(back_populates="predictions")


class ForecastEvaluation(UUIDPrimaryKeyMixin, Base):
    """Persisted rolling-origin / expanding-window time-series backtesting metrics."""

    __tablename__ = "forecast_evaluations"
    __table_args__ = (
        Index("ix_forecast_eval_org_model", "organization_id", "model_key", "evaluated_at"),
        Index("ix_forecast_eval_org_prod", "organization_id", "product_id", "evaluated_at"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    product_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("products.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    market_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("markets.id", ondelete="SET NULL"),
        nullable=True,
    )
    forecast_run_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("forecast_runs.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    currency_code: Mapped[str] = mapped_column(String(8), nullable=False)
    model_key: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    model_version: Mapped[str] = mapped_column(String(32), default="1.0.0", nullable=False)
    evaluation_methodology: Mapped[str] = mapped_column(String(80), nullable=False)
    horizon_days: Mapped[int] = mapped_column(Integer, default=7, nullable=False)

    training_window_start: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    training_window_end: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    test_window_start: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    test_window_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    observation_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    fold_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    mae: Mapped[Decimal | None] = mapped_column(Numeric(14, 4), nullable=True)
    rmse: Mapped[Decimal | None] = mapped_column(Numeric(14, 4), nullable=True)
    mape: Mapped[Decimal | None] = mapped_column(Numeric(9, 4), nullable=True)
    mape_note: Mapped[str | None] = mapped_column(String(300), nullable=True)
    smape: Mapped[Decimal | None] = mapped_column(Numeric(9, 4), nullable=True)
    wape: Mapped[Decimal | None] = mapped_column(Numeric(9, 4), nullable=True)
    mean_bias: Mapped[Decimal | None] = mapped_column(Numeric(14, 4), nullable=True)
    pi_coverage: Mapped[Decimal | None] = mapped_column(Numeric(5, 4), nullable=True)

    baseline_model_key: Mapped[str] = mapped_column(String(64), default="naive", nullable=False)
    baseline_mae: Mapped[Decimal | None] = mapped_column(Numeric(14, 4), nullable=True)
    baseline_rmse: Mapped[Decimal | None] = mapped_column(Numeric(14, 4), nullable=True)
    beats_baseline: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    validation_status: Mapped[str] = mapped_column(
        String(48),
        default=ForecastModelValidationStatus.NOT_VALIDATED.value,
        nullable=False,
    )
    details_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    evaluated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class ForecastFeatureSnapshot(UUIDPrimaryKeyMixin, Base):
    """Cutoff-isolated deterministic feature matrix and sampling audit per series."""

    __tablename__ = "forecast_feature_snapshots"
    __table_args__ = (
        Index(
            "ix_forecast_feat_org_prod_cutoff", "organization_id", "product_id", "training_cutoff"
        ),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    product_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("products.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    market_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("markets.id", ondelete="SET NULL"),
        nullable=True,
    )
    forecast_run_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("forecast_runs.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    currency_code: Mapped[str] = mapped_column(String(8), nullable=False)
    training_cutoff: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    observation_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    distinct_days: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    duplicate_timestamps_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    missing_periods_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    interpolated_points_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    zero_price_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    sampling_frequency_hours: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    volatility_pct: Mapped[Decimal | None] = mapped_column(Numeric(9, 4), nullable=True)
    discount_frequency: Mapped[Decimal | None] = mapped_column(Numeric(5, 4), nullable=True)
    availability_rate: Mapped[Decimal | None] = mapped_column(Numeric(5, 4), nullable=True)
    feature_summary_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    source_observation_ids: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class MarketAnomaly(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Statistically detected pricing, discount, divergence, or data-quality anomaly."""

    __tablename__ = "market_anomalies"
    __table_args__ = (
        UniqueConstraint("organization_id", "dedup_key", name="uq_market_anomalies_org_dedup"),
        Index("ix_market_anomalies_org_sev_status", "organization_id", "severity", "status"),
        Index("ix_market_anomalies_org_detected", "organization_id", "detected_at"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    product_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("products.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    competitor_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("competitors.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    market_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("markets.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    price_observation_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("price_observations.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    evidence_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("raw_evidence_metadata.id", ondelete="SET NULL"),
        nullable=True,
    )
    alert_event_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("alert_events.id", ondelete="SET NULL"),
        nullable=True,
    )

    dedup_key: Mapped[str] = mapped_column(String(180), nullable=False)
    anomaly_type: Mapped[str] = mapped_column(String(48), nullable=False)
    severity: Mapped[str] = mapped_column(String(32), default="medium", nullable=False)
    status: Mapped[str] = mapped_column(
        String(32), default=AnomalyStatus.OPEN.value, nullable=False
    )
    currency_code: Mapped[str] = mapped_column(String(8), nullable=False)

    observed_price: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    reference_mean: Mapped[Decimal | None] = mapped_column(Numeric(14, 4), nullable=True)
    reference_median: Mapped[Decimal | None] = mapped_column(Numeric(14, 4), nullable=True)
    z_score: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)
    mad_score: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)
    pct_change: Mapped[Decimal | None] = mapped_column(Numeric(9, 2), nullable=True)

    detection_method: Mapped[str] = mapped_column(String(80), nullable=False)
    reference_window_days: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    source_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    summary: Mapped[str] = mapped_column(String(500), nullable=False)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)

    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    detected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    reviewed_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolution_note: Mapped[str | None] = mapped_column(Text, nullable=True)
