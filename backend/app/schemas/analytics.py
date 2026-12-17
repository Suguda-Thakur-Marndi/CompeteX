"""Pydantic v2 response schemas for Phase 4 competitive intelligence & analytics APIs."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


class PricingAnalyticsResponse(BaseModel):
    """Competitive pricing metrics, validated match differentials, and FX provenance."""

    organization_id: UUID | None = None
    total_count: int
    limit: int
    offset: int
    target_currency: str | None = None
    zero_price_observations_count: int
    missing_price_products_count: int
    missing_price_products: list[dict[str, Any]] = Field(default_factory=list)
    fx_quotes_used: list[dict[str, Any]] = Field(default_factory=list)
    summaries: list[dict[str, Any]] = Field(default_factory=list)
    competitor_differences: list[dict[str, Any]] = Field(default_factory=list)
    country_differences: list[dict[str, Any]] = Field(default_factory=list)
    methodology: str


class PricingHistoryResponse(BaseModel):
    """Chronological price history paired with normalized equal-weight basket index."""

    organization_id: UUID | None = None
    total_count: int
    limit: int
    offset: int
    target_currency: str | None = None
    fx_quotes_used: list[dict[str, Any]] = Field(default_factory=list)
    observations: list[dict[str, Any]] = Field(default_factory=list)
    pricing_index: list[dict[str, Any]] = Field(default_factory=list)
    methodology: str


class CompetitorBenchmarkResponse(BaseModel):
    """Side-by-side competitor benchmarks grounded in observed catalog and price metrics."""

    organization_id: UUID | None = None
    total_count: int
    limit: int
    offset: int
    target_currency: str | None = None
    fx_quotes_used: list[dict[str, Any]] = Field(default_factory=list)
    benchmarks: list[dict[str, Any]] = Field(default_factory=list)
    methodology: str
    limitations: list[str] = Field(default_factory=list)


class ReviewAnalyticsResponse(BaseModel):
    """Review sentiment distribution, topic classification, trends, and competitor stats."""

    organization_id: UUID | None = None
    availability_status: str
    unavailable_reason: str | None = None
    authorized_sources_checked: list[str] = Field(default_factory=list)
    total_reviews: int
    average_rating: float | None = None
    rating_distribution: dict[str, int] = Field(default_factory=dict)
    sentiment_distribution: dict[str, int] = Field(default_factory=dict)
    topics: list[dict[str, Any]] = Field(default_factory=list)
    repeated_complaints: list[dict[str, Any]] = Field(default_factory=list)
    feature_requests: list[dict[str, Any]] = Field(default_factory=list)
    sentiment_trends: list[dict[str, Any]] = Field(default_factory=list)
    competitor_comparisons: list[dict[str, Any]] = Field(default_factory=list)
    observations: list[dict[str, Any]] = Field(default_factory=list)
    limit: int
    offset: int
    methodology: str
    limitations: list[str] = Field(default_factory=list)


class ProductComparisonResponse(BaseModel):
    """Side-by-side product feature, specification, variant, rating, and warranty matrices."""

    organization_id: UUID | None = None
    total_count: int
    limit: int
    offset: int
    comparisons: list[dict[str, Any]] = Field(default_factory=list)
    methodology: str


class MarketOpportunitiesResponse(BaseModel):
    """Deterministic market gap and product opportunity detections with evidence and limits."""

    organization_id: UUID | None = None
    total_count: int
    limit: int
    offset: int
    opportunities: list[dict[str, Any]] = Field(default_factory=list)
    methodology: str
    limitations: list[str] = Field(default_factory=list)


class AnalyticsInsightsResponse(BaseModel):
    """Combined validated intelligence insights separating measured facts from interpretation."""

    organization_id: UUID | None = None
    total_count: int
    limit: int
    offset: int
    insights: list[dict[str, Any]] = Field(default_factory=list)


class DataQualityResponse(BaseModel):
    """Transparent intelligence trust score, freshness audit, and missing/conflict summary."""

    organization_id: UUID | None = None
    overall_trust_score: str
    trust_tier: str
    latest_collected_at: datetime | None = None
    components: dict[str, str]
    observation_counts: dict[str, int]
    freshness_breakdown: dict[str, int]
    missing_information: dict[str, int]
    conflicting_sources: dict[str, Any]
    methodology: str
    limitations: list[str] = Field(default_factory=list)


class AnalyticsRefreshAccepted(BaseModel):
    """Acknowledgment response for background analytics materialization."""

    organization_id: UUID
    status: str = "scheduled"
    message: str
