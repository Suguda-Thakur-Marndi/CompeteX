"""Structured schemas for the Review Intelligence Agent."""

from typing import Literal

from pydantic import BaseModel, Field


class ReviewObservationItem(BaseModel):
    """An authorized customer review or aggregate rating observation."""

    product_id: str
    product_title: str
    source_key: str
    source_url: str
    rating_value: float | None = None
    rating_count: int | None = None
    review_text: str | None = None
    author: str | None = None
    published_at: str | None = None
    sentiment: Literal["positive", "neutral", "negative", "mixed", "unknown"] = "unknown"


class ReviewLLMAnalysis(BaseModel):
    """Structured sentiment synthesis strictly from real collected reviews."""

    positive_themes: list[str] = Field(default_factory=list)
    negative_themes: list[str] = Field(default_factory=list)
    repeated_complaints: list[str] = Field(default_factory=list)
    feature_requests: list[str] = Field(default_factory=list)
    satisfaction_summary: str = Field(min_length=5, max_length=1500)


class ReviewIntelligenceOutput(BaseModel):
    """Review intelligence summary reporting honest availability when sources lack reviews."""

    availability_status: Literal["available", "unavailable", "partial"] = "unavailable"
    unavailable_reason: str | None = None
    authorized_sources_checked: list[str] = Field(default_factory=list)
    review_count: int = Field(default=0, ge=0)
    average_rating: float | None = None
    sentiment_breakdown: dict[str, int] = Field(default_factory=dict)
    positive_themes: list[str] = Field(default_factory=list)
    negative_themes: list[str] = Field(default_factory=list)
    repeated_complaints: list[str] = Field(default_factory=list)
    feature_requests: list[str] = Field(default_factory=list)
    satisfaction_summary: str = ""
    observations: list[ReviewObservationItem] = Field(default_factory=list)
    source_references: list[str] = Field(default_factory=list)
