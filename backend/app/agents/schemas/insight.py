"""Structured schemas for Quality Assurance and Market Analysis Agents."""

from typing import Literal

from pydantic import BaseModel, Field


class QualityIssue(BaseModel):
    """Specific data quality or attribution problem detected during QA."""

    entity_type: Literal["competitor", "product", "price", "match", "review", "evidence"]
    entity_ref: str
    severity: Literal["info", "warning", "critical"] = "warning"
    issue_code: str
    message: str
    recommended_status: Literal["verified", "needs_review", "rejected", "incomplete"]


class QualityAssuranceLLMOutput(BaseModel):
    """Structured QA decision over deterministic validation findings."""

    overall_status: Literal["verified", "needs_review", "rejected", "incomplete"]
    should_retry: bool = False
    retry_reason: str | None = None
    retry_focus: list[str] = Field(default_factory=list)
    verified_summary: str = Field(min_length=5, max_length=1500)
    rejected_references: list[str] = Field(default_factory=list)


class QualityAssuranceAssessment(BaseModel):
    """Full QA report combining deterministic rules and LLM validation."""

    overall_status: Literal["verified", "needs_review", "rejected", "incomplete"]
    should_retry: bool = False
    retry_reason: str | None = None
    retry_focus: list[str] = Field(default_factory=list)
    issues: list[QualityIssue] = Field(default_factory=list)
    verified_summary: str = ""
    rejected_references: list[str] = Field(default_factory=list)
    verified_count: int = 0
    needs_review_count: int = 0
    rejected_count: int = 0
    incomplete_count: int = 0


class MarketInsightCandidate(BaseModel):
    """Evidence-backed market intelligence insight separating facts and interpretation."""

    insight_type: Literal[
        "pricing",
        "pricing_strategy",
        "assortment",
        "positioning",
        "differentiation",
        "sentiment",
        "complaint_summary",
        "positioning_gap",
        "regional_comparison",
        "opportunity",
        "quality_summary",
        "review_availability",
    ]
    title: str = Field(min_length=3, max_length=300)
    summary: str = Field(min_length=5, max_length=2000)
    measured_facts: list[str] = Field(default_factory=list)
    interpretations: list[str] = Field(default_factory=list)
    confidence_score: float = Field(ge=0.0, le=1.0)
    countries_covered: list[str] = Field(default_factory=list)
    supporting_product_ids: list[str] = Field(default_factory=list)
    supporting_price_ids: list[str] = Field(default_factory=list)
    evidence_urls: list[str] = Field(default_factory=list)
    data_limitations: list[str] = Field(default_factory=list)


class MarketAnalysisOutput(BaseModel):
    """Final market intelligence synthesis output."""

    executive_summary: str = Field(min_length=5, max_length=2500)
    insights: list[MarketInsightCandidate] = Field(default_factory=list)
    positioning_gaps: list[str] = Field(default_factory=list)
    evidence_limitations: list[str] = Field(default_factory=list)
