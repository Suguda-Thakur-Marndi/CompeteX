"""Structured schemas for Product Intelligence and Product Matching Agents."""

from typing import Any, Literal

from pydantic import BaseModel, Field


class ExtractedProductSummary(BaseModel):
    """Normalized product snapshot referenced by agents."""

    product_id: str
    external_id: str
    title: str
    brand: str | None = None
    model_number: str | None = None
    sku: str | None = None
    gtin: str | None = None
    category: str | None = None
    country_code: str | None = None
    competitor_name: str | None = None
    product_url: str
    source_url: str
    source_key: str | None = None
    image_urls: list[str] = Field(default_factory=list)
    variants_count: int = 0
    specifications: dict[str, Any] = Field(default_factory=dict)
    availability: str | None = None
    collected_at: str
    data_quality_status: str
    qa_status: Literal["verified", "needs_review", "rejected", "incomplete"] = "needs_review"


class ProductIntelligenceLLMOutput(BaseModel):
    """Structured LLM summary over extracted catalog records."""

    summary: str = Field(min_length=5, max_length=2000)
    key_specifications_found: list[str] = Field(default_factory=list)
    identifier_coverage_notes: str = Field(default="", max_length=1000)
    product_highlights: list[str] = Field(default_factory=list)


class ProductMatchAssessment(BaseModel):
    """Cross-competitor equivalence evaluation for two collected products."""

    primary_product_id: str
    matched_product_id: str
    match_confidence: float = Field(ge=0.0, le=1.0)
    validation_status: Literal[
        "matched",
        "possible_match",
        "not_matched",
        "needs_review",
        "rejected",
    ]
    matched_identifiers: list[str] = Field(default_factory=list)
    differences: list[str] = Field(default_factory=list)
    matching_explanation: str = Field(min_length=3, max_length=1000)
    qa_status: Literal["verified", "needs_review", "rejected", "incomplete"] = "needs_review"


class ProductMatchLLMItem(BaseModel):
    """LLM judgment for a deterministic candidate pair."""

    primary_product_id: str
    matched_product_id: str
    match_confidence: float = Field(ge=0.0, le=1.0)
    validation_status: Literal["matched", "possible_match", "not_matched", "needs_review"]
    differences: list[str] = Field(default_factory=list)
    matching_explanation: str = Field(min_length=3, max_length=1000)


class ProductMatchingLLMOutput(BaseModel):
    """Structured LLM response for candidate product matching pairs."""

    evaluations: list[ProductMatchLLMItem] = Field(default_factory=list)
    matching_summary: str = Field(default="", max_length=1500)
