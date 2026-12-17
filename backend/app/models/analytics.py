"""ORM models for Phase 4 competitive intelligence, benchmarking, and gap analytics."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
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


class PricingAnalyticsSnapshot(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Materialized pricing analytics summary preserving raw observation attribution."""

    __tablename__ = "pricing_analytics_snapshots"
    __table_args__ = (
        Index("ix_pricing_snap_org_prod_curr", "organization_id", "product_id", "currency_code"),
        Index("ix_pricing_snap_org_observed", "organization_id", "latest_observed_at"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    execution_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("research_executions.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    product_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("products.id", ondelete="CASCADE"),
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
    match_group_key: Mapped[str | None] = mapped_column(String(120), nullable=True)
    country_code: Mapped[str | None] = mapped_column(String(8), nullable=True)
    currency_code: Mapped[str] = mapped_column(String(8), nullable=False)
    target_currency: Mapped[str | None] = mapped_column(String(8), nullable=True)
    fx_source: Mapped[str | None] = mapped_column(String(160), nullable=True)
    exchange_rate_used: Mapped[Decimal | None] = mapped_column(Numeric(18, 8), nullable=True)
    exchange_rate_timestamp: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    exchange_rate_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    fx_rate_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    fx_provider_key: Mapped[str | None] = mapped_column(String(64), nullable=True)

    current_price: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    lowest_price: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    highest_price: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    average_price: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    median_price: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    price_range: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    original_price: Mapped[Decimal | None] = mapped_column(Numeric(14, 4), nullable=True)
    discount_percent: Mapped[Decimal | None] = mapped_column(Numeric(7, 2), nullable=True)
    price_change_percent: Mapped[Decimal | None] = mapped_column(Numeric(9, 2), nullable=True)
    price_index_value: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)

    observation_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    latest_observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    data_freshness: Mapped[str] = mapped_column(String(32), default="fresh", nullable=False)
    methodology: Mapped[str] = mapped_column(Text, nullable=False)


class CompetitorBenchmark(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Structured competitor benchmarking profile grounded in collected observations."""

    __tablename__ = "competitor_benchmarks"
    __table_args__ = (Index("ix_comp_bench_org_name", "organization_id", "competitor_name"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    execution_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("research_executions.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    competitor_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("competitors.id", ondelete="CASCADE"),
        index=True,
        nullable=True,
    )
    competitor_name: Mapped[str] = mapped_column(String(200), nullable=False)
    currency_code: Mapped[str | None] = mapped_column(String(8), nullable=True)

    catalog_breadth: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    categories_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    variants_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    spec_completeness_ratio: Mapped[Decimal] = mapped_column(
        Numeric(5, 4),
        default=Decimal("0.0000"),
        nullable=False,
    )
    avg_price: Mapped[Decimal | None] = mapped_column(Numeric(14, 4), nullable=True)
    min_price: Mapped[Decimal | None] = mapped_column(Numeric(14, 4), nullable=True)
    max_price: Mapped[Decimal | None] = mapped_column(Numeric(14, 4), nullable=True)
    price_position_rank: Mapped[int | None] = mapped_column(Integer, nullable=True)
    price_position_label: Mapped[str | None] = mapped_column(String(48), nullable=True)
    avg_rating: Mapped[Decimal | None] = mapped_column(Numeric(4, 2), nullable=True)
    rating_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    availability_rate: Mapped[Decimal | None] = mapped_column(Numeric(5, 4), nullable=True)
    countries_covered: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    historical_price_changes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    benchmark_payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    latest_observed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )


class ReviewTopic(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Topic-level review classification aggregated from authorized review observations."""

    __tablename__ = "review_topics"
    __table_args__ = (Index("ix_review_topics_org_topic", "organization_id", "topic_key"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    execution_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("research_executions.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    product_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("products.id", ondelete="CASCADE"),
        index=True,
        nullable=True,
    )
    competitor_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("competitors.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    topic_key: Mapped[str] = mapped_column(String(64), nullable=False)
    topic_label: Mapped[str] = mapped_column(String(120), nullable=False)
    mention_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    positive_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    neutral_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    negative_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_feature_request: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_repeated_complaint: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    avg_rating: Mapped[Decimal | None] = mapped_column(Numeric(4, 2), nullable=True)
    sample_excerpts: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    source_urls: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)


class ProductFeatureComparison(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Side-by-side structured comparison across matched or selected products."""

    __tablename__ = "product_feature_comparisons"
    __table_args__ = (Index("ix_prod_feat_cmp_org_key", "organization_id", "comparison_key"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    execution_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("research_executions.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    comparison_key: Mapped[str] = mapped_column(String(160), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    match_group_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    product_ids: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    shared_attributes: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    differing_attributes: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    missing_attributes_by_product: Mapped[dict[str, list[str]]] = mapped_column(
        JSON,
        default=dict,
        nullable=False,
    )
    comparison_rows: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, default=list, nullable=False
    )
    methodology: Mapped[str] = mapped_column(Text, nullable=False)


class MarketOpportunity(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Deterministic market gap / product opportunity grounded in observed evidence."""

    __tablename__ = "market_opportunities"
    __table_args__ = (
        Index(
            "ix_market_opp_org_type_country", "organization_id", "opportunity_type", "country_code"
        ),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    execution_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("research_executions.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    opportunity_type: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    country_code: Mapped[str | None] = mapped_column(String(8), nullable=True)
    confidence_score: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False)
    data_freshness: Mapped[str] = mapped_column(String(32), default="fresh", nullable=False)
    supporting_observations: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    competitor_references: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON,
        default=list,
        nullable=False,
    )
    product_references: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON,
        default=list,
        nullable=False,
    )
    evidence_urls: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    limitations: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    llm_explanation: Mapped[str | None] = mapped_column(Text, nullable=True)
    observed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class IntelligenceInsight(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Materialized Phase 4 intelligence insight strictly separating facts from interpretation."""

    __tablename__ = "intelligence_insights"
    __table_args__ = (Index("ix_intel_insights_org_type", "organization_id", "insight_type"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    execution_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("research_executions.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    insight_type: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    measured_facts: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    interpretations: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    supporting_evidence_refs: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON,
        default=list,
        nullable=False,
    )
    confidence_score: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False)
    data_limitations: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    countries_covered: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    quality_status: Mapped[str] = mapped_column(String(32), default="verified", nullable=False)
