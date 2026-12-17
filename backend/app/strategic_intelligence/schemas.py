"""Typed Pydantic v2 schemas for Phase 6 strategic intelligence, APIs, and reports."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.models.strategic_intelligence import (
    ConfidenceTier,
    FeaturePresenceState,
    RecommendationCategory,
    RecommendationPriority,
    RecommendationStatus,
    StrategyPosture,
)


class EvidenceItem(BaseModel):
    """Immutable provenance link pointing to an observed database entity or URL."""

    entity_type: Literal[
        "product",
        "price_observation",
        "product_match",
        "detected_change",
        "review_observation",
        "source_url",
    ]
    entity_id: str
    label: str
    source_url: str | None = None
    source_key: str | None = None
    observed_at: datetime | None = None
    confidence: float | None = None


class ConfidenceBreakdown(BaseModel):
    """Deterministic explanation of analytical certainty (never measures competitor size)."""

    score: float = Field(ge=0.0, le=1.0)
    tier: ConfidenceTier
    sample_size_factor: float = Field(ge=0.0, le=1.0)
    match_factor: float = Field(ge=0.0, le=1.0)
    freshness_factor: float = Field(ge=0.0, le=1.0)
    source_diversity_factor: float = Field(ge=0.0, le=1.0)
    consistency_factor: float = Field(ge=0.0, le=1.0)
    limiting_factors: list[str] = Field(default_factory=list)


class CompetitorIndicatorItem(BaseModel):
    """Verified competitive strength or weakness backed strictly by collected observations."""

    dimension: str
    claim: str
    measured_value: str
    comparison_context: str
    evidence: list[EvidenceItem] = Field(default_factory=list)
    caveat: str | None = None


class UnobservedIndicatorItem(BaseModel):
    """Explicit gap record ensuring missing data is never misclassified as weakness."""

    dimension: str
    reason: str
    note: str


class CompetitorStrategyProfileOut(BaseModel):
    """Module B output: Evidence-backed strengths, weaknesses, and data gaps per competitor."""

    competitor_id: str
    competitor_name: str
    domain: str | None = None
    website_url: str | None = None
    source_key: str | None = None
    country_code: str | None = None
    target_currency: str | None = None
    strengths: list[CompetitorIndicatorItem] = Field(default_factory=list)
    weaknesses: list[CompetitorIndicatorItem] = Field(default_factory=list)
    unobserved_indicators: list[UnobservedIndicatorItem] = Field(default_factory=list)
    metrics_summary: dict[str, Any] = Field(default_factory=dict)
    recent_change_count: int = 0
    confidence: ConfidenceBreakdown
    evidence_refs: list[EvidenceItem] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    methodology: str
    latest_observed_at: datetime | None = None


class PricingStrategyItemOut(BaseModel):
    """Module C output: Advisory non-autonomous pricing strategy per observed product."""

    product_id: str
    product_title: str
    competitor_id: str | None = None
    competitor_name: str | None = None
    market_country_code: str | None = None
    match_group_key: str | None = None
    strategy_type: StrategyPosture
    current_observed_price: str
    comparison_min_price: str | None = None
    comparison_median_price: str | None = None
    comparison_max_price: str | None = None
    peer_count: int = 0
    currency_code: str
    original_observed_price: str | None = None
    original_currency_code: str | None = None
    fx_source: str | None = None
    exchange_rate_used: str | None = None
    exchange_rate_timestamp: datetime | None = None
    exchange_rate_date: date | None = None
    fx_rate_type: str | None = None
    fx_provider_key: str | None = None
    fx_conversion_methodology: str | None = None
    suggested_price_low: str | None = None
    suggested_price_high: str | None = None
    target_omitted_reason: str | None = None
    volatility_cv_percent: str | None = None
    volatility_status: str
    price_trend_percent: str | None = None
    trend_direction: str
    discount_frequency_ratio: str | None = None
    latest_discount_percent: str | None = None
    regional_spread_percent: str | None = None
    historical_window_days: int
    rationale: str
    confidence: ConfidenceBreakdown
    evidence_refs: list[EvidenceItem] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    methodology: str
    observed_at: datetime | None = None


class TriStateCell(BaseModel):
    """Single product attribute state distinguishing explicit absence from unknown."""

    state: FeaturePresenceState
    display_value: str | None = None
    source_note: str | None = None


class FeatureMatrixRow(BaseModel):
    """Aligned feature/spec row across products in a positioning analysis."""

    attribute_key: str
    label: str
    category: str
    cells_by_product: dict[str, TriStateCell]
    gap_classification: Literal[
        "shared_present",
        "differentiated",
        "explicit_gap",
        "partial_unknown",
        "all_unknown",
    ]


class PositioningRecommendationItem(BaseModel):
    """Specific positioning action derived from tri-state comparisons."""

    recommendation_type: Literal[
        "highlight_existing_advantage",
        "address_explicit_feature_gap",
        "clarify_product_description",
        "evaluate_complementary_bundle",
        "investigate_recurring_complaint",
    ]
    target_product_id: str
    target_product_title: str
    attribute_label: str
    rationale: str
    confidence: float


class ProductPositioningOut(BaseModel):
    """Module D output: Product positioning matrix respecting equivalence confidence."""

    comparison_key: str
    title: str
    equivalence_confidence: float = Field(ge=0.0, le=1.0)
    is_validated_match: bool
    equivalence_note: str
    products: list[dict[str, Any]] = Field(default_factory=list)
    feature_matrix: list[FeatureMatrixRow] = Field(default_factory=list)
    shared_features: list[str] = Field(default_factory=list)
    unique_features_by_product: dict[str, list[str]] = Field(default_factory=dict)
    explicit_gaps_by_product: dict[str, list[str]] = Field(default_factory=dict)
    unverified_attributes_by_product: dict[str, list[str]] = Field(default_factory=dict)
    positioning_recommendations: list[PositioningRecommendationItem] = Field(default_factory=list)
    confidence: ConfidenceBreakdown
    evidence_refs: list[EvidenceItem] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    methodology: str


class CustomerNeedItem(BaseModel):
    """Aggregated verified customer complaint, experience, request, or unmet need."""

    need_type: Literal[
        "recurring_complaint",
        "positive_experience",
        "feature_request",
        "unmet_need",
    ]
    category: str
    label: str
    mention_count: int
    complaint_count: int
    positive_count: int
    feature_request_count: int
    affected_products: list[dict[str, str]] = Field(default_factory=list)
    sources: list[str] = Field(default_factory=list)
    review_date_range: dict[str, str | None] = Field(default_factory=dict)
    sanitized_excerpts: list[str] = Field(default_factory=list)
    evidence: list[EvidenceItem] = Field(default_factory=list)
    confidence: ConfidenceBreakdown
    sample_size_limitation: str


class CustomerNeedsReportOut(BaseModel):
    """Module E output with explicit insufficient-data / unavailable states."""

    availability_status: Literal["available", "partial", "insufficient_data", "unavailable"]
    unavailable_reason: str | None = None
    minimum_sample_threshold: int
    total_verified_reviews: int
    text_reviews_count: int
    summary_source: Literal["deterministic", "ai_grounded_summary"] = "deterministic"
    narrative_summary: str | None = None
    needs: list[CustomerNeedItem] = Field(default_factory=list)
    recurring_complaints: list[CustomerNeedItem] = Field(default_factory=list)
    positive_experiences: list[CustomerNeedItem] = Field(default_factory=list)
    feature_requests: list[CustomerNeedItem] = Field(default_factory=list)
    unmet_needs: list[CustomerNeedItem] = Field(default_factory=list)
    authorized_sources_checked: list[str] = Field(default_factory=list)
    sample_size_limitation: str
    methodology: str
    limitations: list[str] = Field(default_factory=list)


class MarketOpportunitySignalOut(BaseModel):
    """Synthesized supply-side market gap fusing Phase 4 opportunities & Phase 5 changes."""

    opportunity_key: str
    opportunity_type: str
    title: str
    description: str
    country_code: str | None = None
    freshness: str
    signal_sources: list[str] = Field(default_factory=list)
    competitor_references: list[dict[str, str]] = Field(default_factory=list)
    product_references: list[dict[str, str]] = Field(default_factory=list)
    evidence: list[EvidenceItem] = Field(default_factory=list)
    confidence: ConfidenceBreakdown
    limitations: list[str] = Field(default_factory=list)
    observed_at: datetime | None = None


class StrategicRecommendationOut(BaseModel):
    """Prioritized evidence-backed business recommendation for human decision support."""

    id: UUID | None = None
    recommendation_key: str
    category: RecommendationCategory
    action_type: str
    priority: RecommendationPriority
    priority_score: float = Field(ge=0.0, le=100.0)
    status: RecommendationStatus = RecommendationStatus.OPEN
    title: str
    summary: str
    measured_facts: list[str] = Field(default_factory=list)
    ai_rationale: str | None = None
    country_code: str | None = None
    competitor_id: str | None = None
    product_id: str | None = None
    confidence: ConfidenceBreakdown
    evidence_refs: list[EvidenceItem] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    methodology: str
    reviewed_at: datetime | None = None
    review_note: str | None = None


class RecommendationTriageRequest(BaseModel):
    """Payload to review, accept, dismiss, or reopen a strategic recommendation."""

    status: RecommendationStatus
    review_note: str | None = Field(default=None, max_length=2000)


class StrategicRefreshRequest(BaseModel):
    """Request parameters for executing strategic intelligence synthesis."""

    organization_id: UUID
    country_code: str | None = Field(default=None, max_length=8)
    target_currency: str | None = Field(default=None, max_length=8)
    window_days: int = Field(default=30, ge=1, le=365)
    include_ai_interpretation: bool = True


class ExecutiveReportCreateRequest(BaseModel):
    """Request payload to generate a persisted executive strategy brief."""

    organization_id: UUID
    title: str | None = Field(default=None, max_length=300)
    report_type: Literal[
        "executive_strategy",
        "pricing_brief",
        "competitor_brief",
        "product_gap_brief",
    ] = "executive_strategy"
    country_code: str | None = Field(default=None, max_length=8)
    target_currency: str | None = Field(default=None, max_length=8)
    window_days: int = Field(default=30, ge=1, le=365)
    include_ai_interpretation: bool = True


class ExecutiveReportOut(BaseModel):
    """Persisted executive brief response model."""

    id: UUID
    organization_id: UUID
    analysis_run_id: UUID | None = None
    title: str
    report_type: str
    country_code: str | None = None
    target_currency: str | None = None
    window_days: int
    executive_summary: str
    ai_enhanced: bool
    ai_provider: str | None = None
    ai_model: str | None = None
    overall_confidence: float
    sections: dict[str, Any]
    markdown_content: str
    evidence_refs: list[EvidenceItem] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    methodology: str
    generated_at: datetime


class StrategicSynthesisBundle(BaseModel):
    """Full in-memory deterministic + optional AI synthesis result for an organization."""

    organization_id: UUID
    country_code: str | None = None
    target_currency: str | None = None
    window_days: int
    generated_at: datetime
    executive_summary: str
    ai_used: bool = False
    ai_provider: str | None = None
    ai_model: str | None = None
    overall_confidence: ConfidenceBreakdown
    competitor_profiles: list[CompetitorStrategyProfileOut] = Field(default_factory=list)
    pricing_strategies: list[PricingStrategyItemOut] = Field(default_factory=list)
    product_positioning: list[ProductPositioningOut] = Field(default_factory=list)
    customer_needs: CustomerNeedsReportOut
    market_opportunities: list[MarketOpportunitySignalOut] = Field(default_factory=list)
    recommendations: list[StrategicRecommendationOut] = Field(default_factory=list)
    data_quality: dict[str, Any] = Field(default_factory=dict)
    limitations: list[str] = Field(default_factory=list)
    methodology: str
