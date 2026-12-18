"""ORM models for Phase 3 autonomous multi-agent research executions and intelligence."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.autonomous_research import AutonomousResearchProject
    from app.models.competitor import Competitor
    from app.models.market import Market
    from app.models.product import Product


_JSONBType = JSON().with_variant(JSONB(), "postgresql")


class ResearchExecutionStatus(StrEnum):
    """Lifecycle states for an autonomous multi-agent research execution."""

    PENDING = "pending"
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    PARTIALLY_COMPLETED = "partially_completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    PAUSED = "paused"
    AWAITING_APPROVAL = "awaiting_approval"


class ResearchDepth(StrEnum):
    """Depth presets controlling collection and iteration budgets."""

    QUICK = "quick"
    STANDARD = "standard"
    DEEP = "deep"


class AgentRunStatus(StrEnum):
    """Execution status for an individual agent node run."""

    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    PARTIALLY_COMPLETED = "partially_completed"
    FAILED = "failed"
    SKIPPED = "skipped"
    CANCELLED = "cancelled"


class QAStatus(StrEnum):
    """Quality assurance verification status assigned by Quality Assurance Agent."""

    VERIFIED = "verified"
    NEEDS_REVIEW = "needs_review"
    REJECTED = "rejected"
    INCOMPLETE = "incomplete"


class MatchValidationStatus(StrEnum):
    """Cross-competitor product match validation states."""

    MATCHED = "matched"
    POSSIBLE_MATCH = "possible_match"
    NOT_MATCHED = "not_matched"
    NEEDS_REVIEW = "needs_review"
    REJECTED = "rejected"


class InsightType(StrEnum):
    """Supported market insight categories."""

    PRICING = "pricing"
    PRICING_STRATEGY = "pricing_strategy"
    ASSORTMENT = "assortment"
    POSITIONING = "positioning"
    DIFFERENTIATION = "differentiation"
    SENTIMENT = "sentiment"
    COMPLAINT_SUMMARY = "complaint_summary"
    POSITIONING_GAP = "positioning_gap"
    REGIONAL_COMPARISON = "regional_comparison"
    OPPORTUNITY = "opportunity"
    QUALITY_SUMMARY = "quality_summary"
    REVIEW_AVAILABILITY = "review_availability"


class ResearchExecution(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Persistent execution record and bounded budget ledger for an agent research run."""

    __tablename__ = "research_executions"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "idempotency_key",
            name="uq_research_exec_org_idempotency",
        ),
        UniqueConstraint(
            "organization_id",
            "id",
            name="uq_research_exec_org_id",
        ),
        ForeignKeyConstraint(
            ["organization_id", "autonomous_project_id"],
            ["autonomous_research_projects.organization_id", "autonomous_research_projects.id"],
            name="fk_research_exec_org_auto_proj",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "objective_id"],
            ["research_objectives.organization_id", "research_objectives.id"],
            name="fk_research_exec_org_obj",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "execution_plan_id"],
            ["research_execution_plans.organization_id", "research_execution_plans.id"],
            name="fk_research_exec_org_plan",
            ondelete="RESTRICT",
        ),
        Index("ix_research_exec_org_status", "organization_id", "status"),
        Index("ix_research_exec_next_sched", "next_scheduled_at"),
        CheckConstraint("jsonb_typeof(selected_agents) = 'array'", name="exec_selected_agents_arr"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("research_projects.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    autonomous_project_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        index=True,
        nullable=True,
    )
    objective_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        index=True,
        nullable=True,
    )
    execution_plan_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        index=True,
        nullable=True,
    )
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )

    objective: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str | None] = mapped_column(String(120), nullable=True)
    brand_or_product: Mapped[str | None] = mapped_column(String(200), nullable=True)
    target_countries: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    research_depth: Mapped[str] = mapped_column(
        String(32),
        default=ResearchDepth.STANDARD.value,
        nullable=False,
    )
    target_urls: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)

    status: Mapped[str] = mapped_column(
        String(32),
        default=ResearchExecutionStatus.PENDING.value,
        nullable=False,
    )
    current_node: Mapped[str | None] = mapped_column(String(64), nullable=True)
    progress_percent: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    langgraph_thread_id: Mapped[str] = mapped_column(
        String(128),
        unique=True,
        index=True,
        nullable=False,
    )
    checkpoint_ns: Mapped[str] = mapped_column(String(128), default="", nullable=False)

    model_provider: Mapped[str | None] = mapped_column(String(32), nullable=True)
    model_name: Mapped[str | None] = mapped_column(String(120), nullable=True)

    max_duration_seconds: Mapped[int] = mapped_column(Integer, default=300, nullable=False)
    max_iterations: Mapped[int] = mapped_column(Integer, default=12, nullable=False)
    max_collection_tasks: Mapped[int] = mapped_column(Integer, default=10, nullable=False)
    max_retries: Mapped[int] = mapped_column(Integer, default=2, nullable=False)
    max_tokens: Mapped[int] = mapped_column(Integer, default=120000, nullable=False)
    max_cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)

    iterations_used: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    collection_tasks_used: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    retries_used: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    prompt_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    completion_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    estimated_cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 6), nullable=True)

    verified_observations_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    review_availability_status: Mapped[str] = mapped_column(
        String(32),
        default="pending",
        nullable=False,
    )
    review_summary_payload: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    pricing_summary_payload: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    qa_summary_payload: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)

    error_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    trigger_source: Mapped[str] = mapped_column(
        String(32),
        default="manual",
        server_default="manual",
        nullable=False,
    )
    trigger_change_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        index=True,
        nullable=True,
    )

    follow_up_interval_hours: Mapped[int | None] = mapped_column(Integer, nullable=True)
    next_scheduled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    paused_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    pause_reason: Mapped[str | None] = mapped_column(String(200), nullable=True)
    workflow_version: Mapped[str] = mapped_column(
        String(32),
        default="phase3_v1",
        server_default=text("'phase3_v1'"),
        nullable=False,
    )
    selected_agents: Mapped[list[str]] = mapped_column(
        _JSONBType,
        default=list,
        server_default=text("'[]'::jsonb"),
        nullable=False,
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    autonomous_project: Mapped[AutonomousResearchProject | None] = relationship(
        back_populates="executions",
        foreign_keys=[autonomous_project_id],
        overlaps="executions",
    )

    plan: Mapped[ResearchPlanRecord | None] = relationship(
        back_populates="execution",
        uselist=False,
        cascade="all, delete-orphan",
    )
    agent_runs: Mapped[list[AgentRun]] = relationship(
        back_populates="execution",
        cascade="all, delete-orphan",
        order_by="AgentRun.created_at.asc()",
    )
    events: Mapped[list[AgentExecutionEvent]] = relationship(
        back_populates="execution",
        cascade="all, delete-orphan",
        order_by="AgentExecutionEvent.created_at.asc()",
    )
    discovered_competitors: Mapped[list[DiscoveredCompetitor]] = relationship(
        back_populates="execution",
        cascade="all, delete-orphan",
    )
    product_matches: Mapped[list[ProductMatchResult]] = relationship(
        back_populates="execution",
        cascade="all, delete-orphan",
    )
    insights: Mapped[list[MarketInsight]] = relationship(
        back_populates="execution",
        cascade="all, delete-orphan",
    )
    evidence_references: Mapped[list[ResearchEvidenceReference]] = relationship(
        back_populates="execution",
        cascade="all, delete-orphan",
    )


class ResearchPlanRecord(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Persisted ResearchPlan produced by the Research Planner Agent."""

    __tablename__ = "research_plans"

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    execution_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("research_executions.id", ondelete="CASCADE"),
        unique=True,
        index=True,
        nullable=False,
    )
    product_category: Mapped[str | None] = mapped_column(String(160), nullable=True)
    interpreted_objective: Mapped[str] = mapped_column(Text, nullable=False)
    target_countries: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    research_depth: Mapped[str] = mapped_column(String(32), nullable=False)
    required_data_types: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    selected_sources: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    planned_tasks: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    unsupported_requests: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    estimated_tasks_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    plan_payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)

    execution: Mapped[ResearchExecution] = relationship(back_populates="plan")


class AgentRun(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Per-agent execution status, timing, token usage, and outcome record."""

    __tablename__ = "agent_runs"
    __table_args__ = (Index("ix_agent_runs_exec_node", "execution_id", "node_name"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    execution_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("research_executions.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    agent_name: Mapped[str] = mapped_column(String(64), nullable=False)
    node_name: Mapped[str] = mapped_column(String(64), nullable=False)
    attempt_number: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    status: Mapped[str] = mapped_column(
        String(32),
        default=AgentRunStatus.PENDING.value,
        nullable=False,
    )
    current_task: Mapped[str | None] = mapped_column(String(500), nullable=True)
    progress_percent: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    model_provider: Mapped[str | None] = mapped_column(String(32), nullable=True)
    model_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    prompt_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    completion_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    estimated_cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 6), nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    input_summary: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    output_summary: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    execution: Mapped[ResearchExecution] = relationship(back_populates="agent_runs")
    events: Mapped[list[AgentExecutionEvent]] = relationship(back_populates="agent_run")


class AgentExecutionEvent(UUIDPrimaryKeyMixin, Base):
    """Append-only event log emitted by agents and LangGraph orchestration."""

    __tablename__ = "agent_execution_events"
    __table_args__ = (Index("ix_agent_events_exec_created", "execution_id", "created_at"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    execution_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("research_executions.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    agent_run_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("agent_runs.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    agent_name: Mapped[str] = mapped_column(String(64), nullable=False)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    details: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    execution: Mapped[ResearchExecution] = relationship(back_populates="events")
    agent_run: Mapped[AgentRun | None] = relationship(back_populates="events")


class DiscoveredCompetitor(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Evidence-backed competitor brand or store discovered during an execution."""

    __tablename__ = "discovered_competitors"
    __table_args__ = (Index("ix_disc_comp_exec_qa", "execution_id", "qa_status"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    execution_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("research_executions.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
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
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    competitor_type: Mapped[str] = mapped_column(String(32), default="brand", nullable=False)
    domain: Mapped[str | None] = mapped_column(String(255), nullable=True)
    website_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    categories: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    confidence_score: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False)
    qa_status: Mapped[str] = mapped_column(
        String(32),
        default=QAStatus.NEEDS_REVIEW.value,
        nullable=False,
    )
    discovery_rationale: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source_url: Mapped[str] = mapped_column(String(1000), nullable=False)

    execution: Mapped[ResearchExecution] = relationship(back_populates="discovered_competitors")
    competitor: Mapped[Competitor | None] = relationship()
    market: Mapped[Market | None] = relationship()


class ProductMatchResult(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Cross-competitor product equivalence evaluation referencing Phase 2 products."""

    __tablename__ = "product_match_results"
    __table_args__ = (Index("ix_prod_match_exec_qa", "execution_id", "qa_status"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    execution_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("research_executions.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    primary_product_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("products.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    matched_product_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("products.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    match_confidence: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False)
    validation_status: Mapped[str] = mapped_column(String(32), nullable=False)
    qa_status: Mapped[str] = mapped_column(
        String(32),
        default=QAStatus.NEEDS_REVIEW.value,
        nullable=False,
    )
    matched_identifiers: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    differences: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    matching_explanation: Mapped[str] = mapped_column(Text, nullable=False)

    execution: Mapped[ResearchExecution] = relationship(back_populates="product_matches")
    primary_product: Mapped[Product] = relationship(foreign_keys=[primary_product_id])
    matched_product: Mapped[Product] = relationship(foreign_keys=[matched_product_id])


class MarketInsight(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Evidence-backed market insight distinguishing measured facts from interpretation."""

    __tablename__ = "market_insights"
    __table_args__ = (Index("ix_market_insights_exec_type", "execution_id", "insight_type"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    execution_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("research_executions.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    insight_type: Mapped[str] = mapped_column(String(48), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    measured_facts: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    interpretations: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    confidence_score: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False)
    qa_status: Mapped[str] = mapped_column(
        String(32),
        default=QAStatus.VERIFIED.value,
        nullable=False,
    )
    countries_covered: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    supporting_product_ids: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    supporting_price_ids: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    evidence_urls: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    data_limitations: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    generated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    execution: Mapped[ResearchExecution] = relationship(back_populates="insights")


class ResearchEvidenceReference(UUIDPrimaryKeyMixin, Base):
    """Traceable link connecting research outputs back to Phase 2 raw evidence & observations."""

    __tablename__ = "research_evidence_references"
    __table_args__ = (Index("ix_research_ev_exec_entity", "execution_id", "entity_type"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    execution_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("research_executions.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    collection_job_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("collection_jobs.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    raw_evidence_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("raw_evidence_metadata.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    product_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("products.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    price_observation_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("price_observations.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    source_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source_url: Mapped[str] = mapped_column(String(1000), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(48), nullable=False)
    entity_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    evidence_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    captured_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    execution: Mapped[ResearchExecution] = relationship(back_populates="evidence_references")
