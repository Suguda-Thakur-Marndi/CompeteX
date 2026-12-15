"""Structured schemas for the Research Planner Agent."""

from typing import Literal

from pydantic import BaseModel, Field, field_validator


class PlannedCollectionTask(BaseModel):
    """A single bounded collection task mapped to an active Phase 2 source."""

    source_key: str = Field(min_length=2, max_length=64)
    country_code: str = Field(min_length=2, max_length=2)
    collection_method: Literal["api", "http", "browser"] = "api"
    query: str | None = Field(default=None, max_length=255)
    target_url: str | None = Field(default=None, max_length=1000)
    max_items: int = Field(default=5, ge=1, le=25)
    purpose: Literal["discovery", "product_extraction", "price_refresh"] = "discovery"
    rationale: str = Field(min_length=3, max_length=500)

    @field_validator("country_code")
    @classmethod
    def normalize_country(cls, value: str) -> str:
        return value.strip().upper()


class ResearchPlan(BaseModel):
    """Validated research plan produced by the Research Planner Agent."""

    interpreted_objective: str = Field(min_length=5, max_length=1500)
    product_category: str | None = Field(default=None, max_length=160)
    target_brand_or_product: str | None = Field(default=None, max_length=200)
    target_countries: list[str] = Field(default_factory=list)
    research_depth: Literal["quick", "standard", "deep"] = "standard"
    required_data_types: list[str] = Field(default_factory=list)
    selected_sources: list[str] = Field(default_factory=list)
    planned_tasks: list[PlannedCollectionTask] = Field(default_factory=list)
    unsupported_requests: list[str] = Field(default_factory=list)
    estimated_tasks_count: int = Field(default=0, ge=0)
    planning_notes: str = Field(default="", max_length=2000)


class PlannerLLMResponse(BaseModel):
    """Structured LLM planning proposal prior to deterministic source/market validation."""

    interpreted_objective: str = Field(min_length=5, max_length=1500)
    product_category: str | None = Field(default=None, max_length=160)
    target_brand_or_product: str | None = Field(default=None, max_length=200)
    required_data_types: list[str] = Field(default_factory=list)
    search_queries: list[str] = Field(default_factory=list)
    unsupported_requests: list[str] = Field(default_factory=list)
    planning_notes: str = Field(default="", max_length=2000)
