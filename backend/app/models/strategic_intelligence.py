"""ORM models and domain enums for Phase 6 strategic intelligence and executive reports."""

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
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class ConfidenceTier(StrEnum):
    """Evidence-backed certainty tiers separate from business outcome impact."""

    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INSUFFICIENT = "insufficient"


class StrategyPosture(StrEnum):
    """Advisory non-autonomous pricing postures generated from verified pricing series."""

    MAINTAIN_CURRENT_PRICING = "maintain_current_pricing"
    CONSIDER_PRICE_REDUCTION = "consider_price_reduction"
    CONSIDER_PRICE_INCREASE = "consider_price_increase"
    INTRODUCE_PROMOTIONAL_CAMPAIGN = "introduce_promotional_campaign"
    REVIEW_REGIONAL_PRICING = "review_regional_pricing"
    INVESTIGATE_HIGH_COMPETITOR_PRICE = "investigate_high_competitor_price"
    INVESTIGATE_LARGE_DISCOUNT = "investigate_large_discount"


class FeaturePresenceState(StrEnum):
    """Tri-state attribute classification distinguishing explicit absence from unknown."""

    PRESENT = "present"
    EXPLICITLY_ABSENT = "explicitly_absent"
    UNKNOWN_NOT_OBSERVED = "unknown_not_observed"


class RecommendationCategory(StrEnum):
    """Primary strategic recommendation domains."""

    PRICING = "pricing"
    PRODUCT_POSITIONING = "product_positioning"
    COMPETITOR_RESPONSE = "competitor_response"
    CUSTOMER_EXPERIENCE = "customer_experience"
    MARKET_GAP = "market_gap"
    DATA_COVERAGE = "data_coverage"


class RecommendationPriority(StrEnum):
    """Priority tiers grounded in disparity severity and verified evidence support."""

    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class RecommendationStatus(StrEnum):
    """Human decision-support triage lifecycle for strategic recommendations."""

    OPEN = "open"
    REVIEWED = "reviewed"
    ACCEPTED = "accepted"
    DISMISSED = "dismissed"


class StrategicAnalysisRun(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Snapshot execution record of an organization's strategic intelligence synthesis."""

    __tablename__ = "strategic_analysis_runs"
    __table_args__ = (Index("ix_strat_runs_org_generated", "organization_id", "generated_at"),)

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
    market_country_code: Mapped[str | None] = mapped_column(String(8), nullable=True)
    target_currency: Mapped[str | None] = mapped_column(String(8), nullable=True)
    window_days: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="completed", nullable=False)
    ai_used: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    ai_provider: Mapped[str | None] = mapped_column(String(32), nullable=True)
    ai_model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    executive_summary: Mapped[str] = mapped_column(Text, nullable=False)
    overall_confidence: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False)
    competitors_analyzed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    products_analyzed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    recommendations_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    methodology: Mapped[str] = mapped_column(Text, nullable=False)
    limitations: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class CompetitorStrategyProfile(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Evidence-backed competitor strengths, weaknesses, and unobserved indicator gaps."""

    __tablename__ = "competitor_strategy_profiles"
    __table_args__ = (Index("ix_comp_strat_org_comp", "organization_id", "competitor_id"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    analysis_run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("strategic_analysis_runs.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    competitor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("competitors.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    competitor_name: Mapped[str] = mapped_column(String(200), nullable=False)
    country_code: Mapped[str | None] = mapped_column(String(8), nullable=True)
    target_currency: Mapped[str | None] = mapped_column(String(8), nullable=True)
    strengths: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    weaknesses: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    unobserved_indicators: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, default=list, nullable=False
    )
    metrics_summary: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    recent_change_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    confidence_score: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False)
    confidence_tier: Mapped[str] = mapped_column(String(32), nullable=False)
    evidence_refs: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    limitations: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    methodology: Mapped[str] = mapped_column(Text, nullable=False)
    latest_observed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class PricingStrategyRecommendation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Advisory pricing posture per product grounded in verified prices and FX provenance."""

    __tablename__ = "pricing_strategy_recommendations"
    __table_args__ = (
        Index("ix_price_strat_org_type", "organization_id", "strategy_type"),
        Index("ix_price_strat_org_prod", "organization_id", "product_id"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    analysis_run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("strategic_analysis_runs.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("products.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    competitor_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("competitors.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    product_title: Mapped[str] = mapped_column(String(500), nullable=False)
    competitor_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    market_country_code: Mapped[str | None] = mapped_column(String(8), nullable=True)
    match_group_key: Mapped[str | None] = mapped_column(String(120), nullable=True)
    strategy_type: Mapped[str] = mapped_column(String(64), nullable=False)
    current_observed_price: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    comparison_median_price: Mapped[Decimal | None] = mapped_column(Numeric(14, 4), nullable=True)
    comparison_min_price: Mapped[Decimal | None] = mapped_column(Numeric(14, 4), nullable=True)
    comparison_max_price: Mapped[Decimal | None] = mapped_column(Numeric(14, 4), nullable=True)
    currency_code: Mapped[str] = mapped_column(String(8), nullable=False)
    fx_source: Mapped[str | None] = mapped_column(String(160), nullable=True)
    exchange_rate_used: Mapped[Decimal | None] = mapped_column(Numeric(18, 8), nullable=True)
    exchange_rate_timestamp: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    exchange_rate_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    fx_rate_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    fx_provider_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    suggested_price_low: Mapped[Decimal | None] = mapped_column(Numeric(14, 4), nullable=True)
    suggested_price_high: Mapped[Decimal | None] = mapped_column(Numeric(14, 4), nullable=True)
    target_omitted_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    volatility_cv_percent: Mapped[Decimal | None] = mapped_column(Numeric(9, 2), nullable=True)
    price_trend_percent: Mapped[Decimal | None] = mapped_column(Numeric(9, 2), nullable=True)
    discount_frequency_ratio: Mapped[Decimal | None] = mapped_column(Numeric(5, 4), nullable=True)
    historical_window_days: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    confidence_score: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False)
    confidence_tier: Mapped[str] = mapped_column(String(32), nullable=False)
    evidence_refs: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    limitations: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    methodology: Mapped[str] = mapped_column(Text, nullable=False)
    observed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ProductPositioningAnalysis(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Tri-state product feature gap matrix and positioning recommendations per match group."""

    __tablename__ = "product_positioning_analyses"
    __table_args__ = (Index("ix_prod_pos_org_key", "organization_id", "comparison_key"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    analysis_run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("strategic_analysis_runs.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    comparison_key: Mapped[str] = mapped_column(String(160), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    equivalence_confidence: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False)
    is_validated_match: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    product_ids: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    feature_matrix: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    shared_features: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    unique_features_by_product: Mapped[dict[str, list[str]]] = mapped_column(
        JSON, default=dict, nullable=False
    )
    explicit_gaps_by_product: Mapped[dict[str, list[str]]] = mapped_column(
        JSON, default=dict, nullable=False
    )
    unverified_attributes_by_product: Mapped[dict[str, list[str]]] = mapped_column(
        JSON, default=dict, nullable=False
    )
    positioning_recommendations: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, default=list, nullable=False
    )
    confidence_score: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False)
    evidence_refs: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    limitations: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    methodology: Mapped[str] = mapped_column(Text, nullable=False)


class StrategicRecommendation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Evidence-backed prioritized strategic action for decision support."""

    __tablename__ = "strategic_recommendations"
    __table_args__ = (
        Index("ix_strat_rec_org_status_prio", "organization_id", "status", "priority_score"),
        Index("ix_strat_rec_org_key", "organization_id", "recommendation_key"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    analysis_run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("strategic_analysis_runs.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    recommendation_key: Mapped[str] = mapped_column(String(160), nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    action_type: Mapped[str] = mapped_column(String(64), nullable=False)
    priority: Mapped[str] = mapped_column(String(32), nullable=False)
    priority_score: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    status: Mapped[str] = mapped_column(
        String(32), default=RecommendationStatus.OPEN.value, nullable=False
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    measured_facts: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    ai_rationale: Mapped[str | None] = mapped_column(Text, nullable=True)
    country_code: Mapped[str | None] = mapped_column(String(8), nullable=True)
    competitor_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("competitors.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    product_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("products.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    confidence_score: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False)
    confidence_tier: Mapped[str] = mapped_column(String(32), nullable=False)
    evidence_refs: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    limitations: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    methodology: Mapped[str] = mapped_column(Text, nullable=False)
    reviewed_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)


class ExecutiveReport(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Versioned executive strategy brief generated from verified Phase 6 synthesis."""

    __tablename__ = "executive_reports"
    __table_args__ = (Index("ix_exec_rep_org_gen", "organization_id", "generated_at"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    analysis_run_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("strategic_analysis_runs.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    report_type: Mapped[str] = mapped_column(
        String(64), default="executive_strategy", nullable=False
    )
    country_code: Mapped[str | None] = mapped_column(String(8), nullable=True)
    target_currency: Mapped[str | None] = mapped_column(String(8), nullable=True)
    window_days: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    executive_summary: Mapped[str] = mapped_column(Text, nullable=False)
    ai_enhanced: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    ai_provider: Mapped[str | None] = mapped_column(String(32), nullable=True)
    ai_model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    overall_confidence: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False)
    sections: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    markdown_content: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_refs: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    limitations: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    methodology: Mapped[str] = mapped_column(Text, nullable=False)
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
