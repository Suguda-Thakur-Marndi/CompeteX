"""Structured schemas for the Competitor Discovery Agent."""

from typing import Literal

from pydantic import BaseModel, Field


class CompetitorCandidate(BaseModel):
    """Evidence-backed competitor brand or store discovered during research."""

    name: str = Field(min_length=1, max_length=200)
    competitor_type: Literal["brand", "store", "marketplace", "seller"] = "brand"
    domain: str | None = Field(default=None, max_length=255)
    website_url: str | None = Field(default=None, max_length=500)
    country_codes: list[str] = Field(default_factory=list)
    categories: list[str] = Field(default_factory=list)
    confidence_score: float = Field(ge=0.0, le=1.0)
    evidence_urls: list[str] = Field(default_factory=list)
    source_key: str | None = Field(default=None, max_length=64)
    discovery_rationale: str = Field(min_length=3, max_length=1000)
    qa_status: Literal["verified", "needs_review", "rejected", "incomplete"] = "needs_review"


class CompetitorClassificationItem(BaseModel):
    """LLM classification output referencing a specific observed candidate key."""

    observed_name: str = Field(min_length=1, max_length=200)
    competitor_type: Literal["brand", "store", "marketplace", "seller"] = "brand"
    confidence_score: float = Field(ge=0.0, le=1.0)
    categories: list[str] = Field(default_factory=list)
    discovery_rationale: str = Field(min_length=3, max_length=1000)
    include_as_competitor: bool = True


class CompetitorDiscoveryLLMOutput(BaseModel):
    """Structured LLM assessment strictly over observed competitor records."""

    assessments: list[CompetitorClassificationItem] = Field(default_factory=list)
    discovered_categories: list[str] = Field(default_factory=list)
    notes: str = Field(default="", max_length=1500)
