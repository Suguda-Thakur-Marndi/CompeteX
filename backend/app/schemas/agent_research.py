"""Pydantic API request/response contracts for Phase 3 autonomous research endpoints."""

from datetime import datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.agent_research import (
    AgentRunStatus,
    InsightType,
    MatchValidationStatus,
    QAStatus,
    ResearchDepth,
    ResearchExecutionStatus,
)


class AgentResearchCreate(BaseModel):
    """Payload to launch an autonomous multi-agent research workflow."""

    organization_id: UUID
    project_id: UUID | None = None
    objective: str = Field(min_length=5, max_length=2000)
    category: str | None = Field(default=None, max_length=120)
    brand_or_product: str | None = Field(default=None, max_length=200)
    target_countries: list[str] = Field(default_factory=lambda: ["US"], min_length=1, max_length=10)
    research_depth: ResearchDepth = ResearchDepth.STANDARD
    target_urls: list[str] = Field(default_factory=list, max_length=10)
    model_provider: Literal["gemini", "openai"] | None = None
    model_name: str | None = Field(default=None, max_length=120)
    max_duration_seconds: int | None = Field(default=None, ge=30, le=900)
    max_iterations: int | None = Field(default=None, ge=6, le=24)
    max_collection_tasks: int | None = Field(default=None, ge=1, le=25)
    max_tokens: int | None = Field(default=None, ge=1000, le=500000)
    max_cost_usd: Decimal | None = Field(default=None, ge=Decimal("0.0001"))
    follow_up_interval_hours: int | None = Field(default=None, ge=1, le=720)
    idempotency_key: str | None = Field(default=None, min_length=4, max_length=128)

    @field_validator("objective")
    @classmethod
    def clean_objective(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 5:
            raise ValueError("Research objective must contain at least 5 characters")
        return cleaned

    @field_validator("category", "brand_or_product", "model_name", "idempotency_key")
    @classmethod
    def clean_optional_strings(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @field_validator("target_countries")
    @classmethod
    def normalize_countries(cls, value: list[str]) -> list[str]:
        normalized: list[str] = []
        seen: set[str] = set()
        for item in value:
            code = item.strip().upper()
            if len(code) != 2 or not code.isalpha():
                raise ValueError(f"Invalid ISO-2 country code: {item!r}")
            if code not in seen:
                seen.add(code)
                normalized.append(code)
        if not normalized:
            raise ValueError("At least one target country is required")
        return normalized

    @field_validator("target_urls")
    @classmethod
    def clean_target_urls(cls, value: list[str]) -> list[str]:
        cleaned: list[str] = []
        for item in value:
            url = item.strip()
            if url:
                if not url.startswith(("http://", "https://")):
                    raise ValueError(f"Target URL must use http/https: {url}")
                cleaned.append(url)
        return cleaned


class ResearchPlanRead(BaseModel):
    """Persisted structured ResearchPlan contract."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    execution_id: UUID
    product_category: str | None
    interpreted_objective: str
    target_countries: list[str]
    research_depth: str
    required_data_types: list[str]
    selected_sources: list[str]
    planned_tasks: list[dict[str, Any]]
    unsupported_requests: list[str]
    estimated_tasks_count: int
    created_at: datetime
    updated_at: datetime


class AgentRunRead(BaseModel):
    """Persisted per-agent run telemetry."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    execution_id: UUID
    agent_name: str
    node_name: str
    attempt_number: int
    status: AgentRunStatus
    current_task: str | None
    progress_percent: int
    model_provider: str | None
    model_name: str | None
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    estimated_cost_usd: Decimal | None
    duration_ms: int | None
    input_summary: dict[str, Any]
    output_summary: dict[str, Any]
    error_message: str | None
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime


class AgentExecutionEventRead(BaseModel):
    """Granular agent execution log event."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    execution_id: UUID
    agent_run_id: UUID | None
    agent_name: str
    event_type: str
    message: str
    details: dict[str, Any] | None
    created_at: datetime


class DiscoveredCompetitorRead(BaseModel):
    """Discovered competitor record attributed to source evidence."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    execution_id: UUID
    competitor_id: UUID | None
    market_id: UUID | None
    name: str
    competitor_type: str
    domain: str | None
    website_url: str | None
    categories: list[str]
    confidence_score: Decimal
    qa_status: QAStatus
    discovery_rationale: str | None
    source_key: str | None
    source_url: str
    created_at: datetime


class ProductMatchRead(BaseModel):
    """Cross-competitor product equivalence evaluation."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    execution_id: UUID
    primary_product_id: UUID
    matched_product_id: UUID
    primary_product_title: str | None = None
    matched_product_title: str | None = None
    match_confidence: Decimal
    validation_status: MatchValidationStatus
    qa_status: QAStatus
    matched_identifiers: list[str]
    differences: list[str]
    matching_explanation: str
    created_at: datetime


class MarketInsightRead(BaseModel):
    """Verified market intelligence insight."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    execution_id: UUID
    insight_type: InsightType
    title: str
    summary: str
    measured_facts: list[str]
    interpretations: list[str]
    confidence_score: Decimal
    qa_status: QAStatus
    countries_covered: list[str]
    supporting_product_ids: list[str]
    supporting_price_ids: list[str]
    evidence_urls: list[str] = Field(default_factory=list)
    data_limitations: list[str] = Field(default_factory=list)
    generated_at: datetime | None = None
    created_at: datetime


class ResearchEvidenceReferenceRead(BaseModel):
    """Traceable reference linking research outputs to Phase 2 evidence."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    execution_id: UUID
    collection_job_id: UUID | None
    raw_evidence_id: UUID | None
    product_id: UUID | None
    price_observation_id: UUID | None
    source_key: str | None
    source_url: str
    entity_type: str
    entity_id: UUID | None
    evidence_summary: str | None
    captured_at: datetime | None
    created_at: datetime


class ResearchExecutionRead(BaseModel):
    """Summary representation of a Phase 3 autonomous research execution."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    project_id: UUID | None
    created_by_id: UUID | None
    objective: str
    category: str | None
    brand_or_product: str | None
    target_countries: list[str]
    research_depth: ResearchDepth
    target_urls: list[str]
    status: ResearchExecutionStatus
    current_node: str | None
    progress_percent: int
    langgraph_thread_id: str
    model_provider: str | None
    model_name: str | None
    max_duration_seconds: int
    max_iterations: int
    max_collection_tasks: int
    max_retries: int
    max_tokens: int
    max_cost_usd: Decimal | None
    iterations_used: int
    collection_tasks_used: int
    retries_used: int
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    estimated_cost_usd: Decimal | None
    verified_observations_count: int
    review_availability_status: str
    error_summary: str | None
    idempotency_key: str | None
    follow_up_interval_hours: int | None
    next_scheduled_at: datetime | None
    started_at: datetime | None
    completed_at: datetime | None
    cancelled_at: datetime | None
    created_at: datetime
    updated_at: datetime


class ResearchExecutionDetailRead(ResearchExecutionRead):
    """Full detail response including plan, agents, competitors, matches, insights, and evidence."""

    review_summary_payload: dict[str, Any] | None = None
    pricing_summary_payload: dict[str, Any] | None = None
    qa_summary_payload: dict[str, Any] | None = None
    plan: ResearchPlanRead | None = None
    agent_runs: list[AgentRunRead] = Field(default_factory=list)
    events: list[AgentExecutionEventRead] = Field(default_factory=list)
    discovered_competitors: list[DiscoveredCompetitorRead] = Field(default_factory=list)
    product_matches: list[ProductMatchRead] = Field(default_factory=list)
    insights: list[MarketInsightRead] = Field(default_factory=list)
    evidence_references: list[ResearchEvidenceReferenceRead] = Field(default_factory=list)


class AgentActivityResponse(BaseModel):
    """Live agent status and execution event stream payload."""

    execution_id: UUID
    status: ResearchExecutionStatus
    current_node: str | None
    progress_percent: int
    agent_runs: list[AgentRunRead]
    events: list[AgentExecutionEventRead]
