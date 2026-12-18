"""ORM models and atomic persistence helpers for Phase 10 Autonomous Decision Agents."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from enum import StrEnum
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    DDL,
    JSON,
    Boolean,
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
    event,
    func,
    select,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.exceptions import ConflictError, NotFoundError
from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.agent_research import ResearchExecution

JSONBType = JSON().with_variant(JSONB(), "postgresql")


class AutonomousProjectStatus(StrEnum):
    """Lifecycle states for an autonomous competitive research project."""

    ACTIVE = "active"
    ARCHIVED = "archived"


class PlanApprovalStatus(StrEnum):
    """Pre-execution approval states for a structured research execution plan."""

    NOT_REQUIRED = "not_required"
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class FindingCategory(StrEnum):
    """Analytical domain categories for normalized Phase 10 findings."""

    COMPETITOR = "competitor"
    PRODUCT = "product"
    PRICING = "pricing"
    CUSTOMER = "customer"
    MARKET = "market"
    DECISION = "decision"


class EvidenceClassification(StrEnum):
    """Strict 4-tier epistemic taxonomy preventing fact vs. interpretation mixing."""

    OBSERVED_FACT = "OBSERVED_FACT"
    CALCULATED_RESULT = "CALCULATED_RESULT"
    ASSUMPTION = "ASSUMPTION"
    AI_INTERPRETATION = "AI_INTERPRETATION"


class AutonomousRecommendationPriority(StrEnum):
    """Priority tiers for verified strategic decision recommendations."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class RecommendationApprovalStatus(StrEnum):
    """Approval status specifically governing recommendation execution."""

    NOT_REQUIRED = "not_required"
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class ApprovalType(StrEnum):
    """Consequential actions and gates requiring explicit Human-in-the-Loop approval."""

    BUDGET_EXCEEDED = "budget_exceeded"
    PLAN_SCOPE = "plan_scope"
    SCOPE_CHANGE = "scope_change"
    CONSEQUENTIAL_ACTION = "consequential_action"
    STRATEGIC_RECOMMENDATION = "strategic_recommendation"


class ApprovalStatus(StrEnum):
    """Explicit auditable lifecycle states for Human-in-the-Loop approval gates."""

    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXPIRED = "expired"
    CANCELLED = "cancelled"


class AutonomousResearchProject(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Organization-scoped autonomous competitive intelligence and decision campaign."""

    __tablename__ = "autonomous_research_projects"
    __table_args__ = (
        UniqueConstraint("organization_id", "slug", name="uq_auto_research_proj_org_slug"),
        UniqueConstraint("organization_id", "id", name="uq_auto_research_proj_org_id"),
        Index("ix_auto_research_proj_org_status", "organization_id", "status"),
        CheckConstraint("status IN ('active', 'archived')", name="auto_proj_status_valid"),
        CheckConstraint("jsonb_typeof(target_markets) = 'array'", name="auto_proj_markets_arr"),
        CheckConstraint("jsonb_typeof(competitor_scope) = 'array'", name="auto_proj_comp_arr"),
        CheckConstraint("jsonb_typeof(product_categories) = 'array'", name="auto_proj_cats_arr"),
        CheckConstraint(
            "jsonb_typeof(default_budget_json) = 'object'", name="auto_proj_budget_obj"
        ),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    legacy_project_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("research_projects.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        String(32),
        default=AutonomousProjectStatus.ACTIVE.value,
        server_default=text("'active'"),
        nullable=False,
    )
    target_markets: Mapped[list[str]] = mapped_column(
        JSONBType, default=list, server_default=text("'[]'::jsonb"), nullable=False
    )
    competitor_scope: Mapped[list[str]] = mapped_column(
        JSONBType, default=list, server_default=text("'[]'::jsonb"), nullable=False
    )
    product_categories: Mapped[list[str]] = mapped_column(
        JSONBType, default=list, server_default=text("'[]'::jsonb"), nullable=False
    )
    require_plan_approval: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false"), nullable=False
    )
    require_action_approval: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=text("true"), nullable=False
    )
    default_budget_json: Mapped[dict[str, Any]] = mapped_column(
        JSONBType, default=dict, server_default=text("'{}'::jsonb"), nullable=False
    )
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    objectives: Mapped[list[ResearchObjective]] = relationship(
        back_populates="autonomous_project",
        cascade="all, delete-orphan",
        order_by="ResearchObjective.version.asc()",
        foreign_keys="ResearchObjective.autonomous_project_id",
    )
    execution_plans: Mapped[list[ResearchExecutionPlan]] = relationship(
        back_populates="autonomous_project",
        cascade="all, delete-orphan",
        order_by="ResearchExecutionPlan.version.asc()",
        foreign_keys="ResearchExecutionPlan.autonomous_project_id",
    )
    executions: Mapped[list[ResearchExecution]] = relationship(
        back_populates="autonomous_project",
        foreign_keys="ResearchExecution.autonomous_project_id",
        passive_deletes=True,
    )
    approvals: Mapped[list[ResearchApproval]] = relationship(
        back_populates="autonomous_project",
        foreign_keys="ResearchApproval.autonomous_project_id",
        passive_deletes=True,
    )
    reports: Mapped[list[AutonomousResearchReport]] = relationship(
        back_populates="autonomous_project",
        foreign_keys="AutonomousResearchReport.autonomous_project_id",
        passive_deletes=True,
    )


class ResearchObjective(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Versioned research objective scoped strictly to an organization & project."""

    __tablename__ = "research_objectives"
    __table_args__ = (
        UniqueConstraint("autonomous_project_id", "version", name="uq_research_obj_proj_ver"),
        UniqueConstraint("organization_id", "id", name="uq_research_obj_org_id"),
        ForeignKeyConstraint(
            ["organization_id", "autonomous_project_id"],
            ["autonomous_research_projects.organization_id", "autonomous_research_projects.id"],
            name="fk_research_obj_org_proj",
            ondelete="CASCADE",
        ),
        Index("ix_research_obj_proj_active", "autonomous_project_id", "is_active"),
        CheckConstraint("version >= 1", name="research_obj_version_pos"),
        CheckConstraint(
            "research_depth IN ('quick', 'standard', 'deep')", name="research_obj_depth_valid"
        ),
        CheckConstraint("jsonb_typeof(target_countries) = 'array'", name="research_obj_ctry_arr"),
        CheckConstraint("jsonb_typeof(competitor_hints) = 'array'", name="research_obj_comp_arr"),
        CheckConstraint("jsonb_typeof(product_categories) = 'array'", name="research_obj_cats_arr"),
        CheckConstraint("jsonb_typeof(budget_limits_json) = 'object'", name="research_obj_bdg_obj"),
        CheckConstraint(
            "jsonb_typeof(evidence_requirements_json) = 'object'", name="research_obj_ev_obj"
        ),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    autonomous_project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        index=True,
        nullable=False,
    )
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    version: Mapped[int] = mapped_column(
        Integer, default=1, server_default=text("1"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    objective_text: Mapped[str] = mapped_column(Text, nullable=False)
    target_countries: Mapped[list[str]] = mapped_column(
        JSONBType, default=list, server_default=text("'[]'::jsonb"), nullable=False
    )
    competitor_hints: Mapped[list[str]] = mapped_column(
        JSONBType, default=list, server_default=text("'[]'::jsonb"), nullable=False
    )
    product_categories: Mapped[list[str]] = mapped_column(
        JSONBType, default=list, server_default=text("'[]'::jsonb"), nullable=False
    )
    research_depth: Mapped[str] = mapped_column(
        String(32), default="standard", server_default=text("'standard'"), nullable=False
    )
    budget_limits_json: Mapped[dict[str, Any]] = mapped_column(
        JSONBType, default=dict, server_default=text("'{}'::jsonb"), nullable=False
    )
    evidence_requirements_json: Mapped[dict[str, Any]] = mapped_column(
        JSONBType, default=dict, server_default=text("'{}'::jsonb"), nullable=False
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=text("true"), nullable=False
    )

    autonomous_project: Mapped[AutonomousResearchProject] = relationship(
        back_populates="objectives",
        foreign_keys=[autonomous_project_id],
        overlaps="execution_plans",
    )
    plans: Mapped[list[ResearchExecutionPlan]] = relationship(
        back_populates="objective",
        cascade="all, delete-orphan",
        foreign_keys="ResearchExecutionPlan.objective_id",
        overlaps="execution_plans",
    )


class ResearchExecutionPlan(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Structured Agent-1 conditional plan prior to and during graph execution."""

    __tablename__ = "research_execution_plans"
    __table_args__ = (
        UniqueConstraint("objective_id", "version", name="uq_research_exec_plans_obj_ver"),
        UniqueConstraint("organization_id", "id", name="uq_research_exec_plans_org_id"),
        ForeignKeyConstraint(
            ["organization_id", "autonomous_project_id"],
            ["autonomous_research_projects.organization_id", "autonomous_research_projects.id"],
            name="fk_exec_plan_org_proj",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["organization_id", "objective_id"],
            ["research_objectives.organization_id", "research_objectives.id"],
            name="fk_exec_plan_org_obj",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["organization_id", "parent_plan_id"],
            ["research_execution_plans.organization_id", "research_execution_plans.id"],
            name="fk_exec_plan_org_parent",
            ondelete="NO ACTION",
        ),
        Index("ix_exec_plan_org_status", "organization_id", "approval_status"),
        CheckConstraint("version >= 1", name="exec_plan_version_pos"),
        CheckConstraint(
            "approval_status IN ('not_required', 'pending', 'approved', 'rejected')",
            name="exec_plan_approval_valid",
        ),
        CheckConstraint(
            "estimated_cost_usd IS NULL OR estimated_cost_usd >= 0",
            name="exec_plan_cost_nonneg",
        ),
        CheckConstraint(
            "estimated_duration_seconds IS NULL OR estimated_duration_seconds > 0",
            name="exec_plan_dur_pos",
        ),
        CheckConstraint("jsonb_typeof(selected_agents) = 'array'", name="exec_plan_agents_arr"),
        CheckConstraint("jsonb_typeof(research_questions) = 'array'", name="exec_plan_qs_arr"),
        CheckConstraint("jsonb_typeof(required_evidence_types) = 'array'", name="exec_plan_ev_arr"),
        CheckConstraint("jsonb_typeof(selected_sources) = 'array'", name="exec_plan_src_arr"),
        CheckConstraint("jsonb_typeof(planned_tasks) = 'array'", name="exec_plan_tasks_arr"),
        CheckConstraint("jsonb_typeof(missing_information) = 'array'", name="exec_plan_miss_arr"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    autonomous_project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        index=True,
        nullable=False,
    )
    objective_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        index=True,
        nullable=False,
    )
    parent_plan_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)

    version: Mapped[int] = mapped_column(
        Integer, default=1, server_default=text("1"), nullable=False
    )
    interpreted_objective: Mapped[str] = mapped_column(Text, nullable=False)
    selected_agents: Mapped[list[str]] = mapped_column(
        JSONBType, default=list, server_default=text("'[]'::jsonb"), nullable=False
    )
    research_questions: Mapped[list[str]] = mapped_column(
        JSONBType, default=list, server_default=text("'[]'::jsonb"), nullable=False
    )
    required_evidence_types: Mapped[list[str]] = mapped_column(
        JSONBType, default=list, server_default=text("'[]'::jsonb"), nullable=False
    )
    selected_sources: Mapped[list[str]] = mapped_column(
        JSONBType, default=list, server_default=text("'[]'::jsonb"), nullable=False
    )
    planned_tasks: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONBType, default=list, server_default=text("'[]'::jsonb"), nullable=False
    )
    missing_information: Mapped[list[str]] = mapped_column(
        JSONBType, default=list, server_default=text("'[]'::jsonb"), nullable=False
    )
    estimated_cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), nullable=True)
    estimated_duration_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    requires_human_approval: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false"), nullable=False
    )
    approval_status: Mapped[str] = mapped_column(
        String(32),
        default=PlanApprovalStatus.NOT_REQUIRED.value,
        server_default=text("'not_required'"),
        nullable=False,
    )
    plan_hash: Mapped[str] = mapped_column(String(64), nullable=False)

    autonomous_project: Mapped[AutonomousResearchProject] = relationship(
        back_populates="execution_plans",
        foreign_keys=[autonomous_project_id],
        overlaps="objectives,plans",
    )
    objective: Mapped[ResearchObjective] = relationship(
        back_populates="plans",
        foreign_keys=[objective_id],
        overlaps="autonomous_project,execution_plans",
    )


class ResearchFinding(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Canonical 4-class finding record enforcing separation of facts vs. interpretation."""

    __tablename__ = "research_findings"
    __table_args__ = (
        UniqueConstraint("execution_id", "dedup_fingerprint", name="uq_research_findings_exec_fp"),
        UniqueConstraint("organization_id", "id", name="uq_research_findings_org_id"),
        ForeignKeyConstraint(
            ["organization_id", "execution_id"],
            ["research_executions.organization_id", "research_executions.id"],
            name="fk_finding_org_exec",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["organization_id", "contradicts_finding_id"],
            ["research_findings.organization_id", "research_findings.id"],
            name="fk_finding_org_contradiction",
            ondelete="NO ACTION",
        ),
        Index("ix_research_findings_exec_class", "execution_id", "classification"),
        Index(
            "ix_research_findings_org_cat_qa", "organization_id", "finding_category", "qa_status"
        ),
        CheckConstraint(
            "finding_category IN "
            "('competitor', 'product', 'pricing', 'customer', 'market', 'decision')",
            name="finding_cat_valid",
        ),
        CheckConstraint(
            "classification IN "
            "('OBSERVED_FACT', 'CALCULATED_RESULT', 'ASSUMPTION', 'AI_INTERPRETATION')",
            name="finding_class_valid",
        ),
        CheckConstraint(
            "qa_status IN ('verified', 'needs_review', 'rejected', 'incomplete')",
            name="finding_qa_valid",
        ),
        CheckConstraint(
            "confidence_score >= 0 AND confidence_score <= 1",
            name="finding_conf_range",
        ),
        CheckConstraint("jsonb_typeof(structured_payload) = 'object'", name="finding_payload_obj"),
        CheckConstraint("jsonb_typeof(confidence_breakdown) = 'object'", name="finding_conf_obj"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    execution_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        index=True,
        nullable=False,
    )
    agent_name: Mapped[str] = mapped_column(String(80), nullable=False)
    finding_category: Mapped[str] = mapped_column(String(32), nullable=False)
    classification: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    claim_text: Mapped[str] = mapped_column(Text, nullable=False)
    structured_payload: Mapped[dict[str, Any]] = mapped_column(
        JSONBType, default=dict, server_default=text("'{}'::jsonb"), nullable=False
    )
    market_code: Mapped[str | None] = mapped_column(String(8), nullable=True)
    currency_code: Mapped[str | None] = mapped_column(String(8), nullable=True)
    confidence_score: Mapped[Decimal] = mapped_column(
        Numeric(4, 3), default=Decimal("0.500"), server_default=text("0.500"), nullable=False
    )
    confidence_breakdown: Mapped[dict[str, Any]] = mapped_column(
        JSONBType, default=dict, server_default=text("'{}'::jsonb"), nullable=False
    )
    freshness_status: Mapped[str] = mapped_column(
        String(32), default="unknown", server_default=text("'unknown'"), nullable=False
    )
    qa_status: Mapped[str] = mapped_column(
        String(32), default="needs_review", server_default=text("'needs_review'"), nullable=False
    )
    qa_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    contradicts_finding_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), nullable=True
    )
    dedup_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)

    execution: Mapped[ResearchExecution] = relationship(
        foreign_keys=[execution_id],
        overlaps="evidence_links",
    )
    evidence_links: Mapped[list[ResearchEvidenceLink]] = relationship(
        back_populates="finding",
        cascade="all, delete-orphan",
        foreign_keys="ResearchEvidenceLink.finding_id",
        overlaps="recommendation",
    )


class ResearchRecommendation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Evidence-backed strategic decision recommendation with Phase 7/9 linkages."""

    __tablename__ = "research_recommendations"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_research_recs_org_id"),
        ForeignKeyConstraint(
            ["organization_id", "execution_id"],
            ["research_executions.organization_id", "research_executions.id"],
            name="fk_rec_org_exec",
            ondelete="CASCADE",
        ),
        Index("ix_research_recs_org_app", "organization_id", "approval_status"),
        CheckConstraint(
            "priority IN ('low', 'medium', 'high', 'critical')", name="rec_priority_valid"
        ),
        CheckConstraint(
            "qa_status IN ('verified', 'needs_review', 'rejected', 'incomplete')",
            name="rec_qa_valid",
        ),
        CheckConstraint(
            "approval_status IN ('not_required', 'pending', 'approved', 'rejected')",
            name="rec_approval_valid",
        ),
        CheckConstraint("confidence_score >= 0 AND confidence_score <= 1", name="rec_conf_range"),
        CheckConstraint("jsonb_typeof(expected_tradeoffs) = 'array'", name="rec_tradeoffs_arr"),
        CheckConstraint("jsonb_typeof(risks) = 'array'", name="rec_risks_arr"),
        CheckConstraint("jsonb_typeof(assumptions_json) = 'object'", name="rec_assump_obj"),
        CheckConstraint("jsonb_typeof(supporting_finding_ids) = 'array'", name="rec_finds_arr"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    execution_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        index=True,
        nullable=False,
    )
    simulation_run_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("simulation_runs.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    forecast_run_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("forecast_runs.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )

    title: Mapped[str] = mapped_column(String(300), nullable=False)
    action_summary: Mapped[str] = mapped_column(Text, nullable=False)
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    priority: Mapped[str] = mapped_column(
        String(24), default=AutonomousRecommendationPriority.MEDIUM.value, nullable=False
    )
    expected_tradeoffs: Mapped[list[Any]] = mapped_column(
        JSONBType, default=list, server_default=text("'[]'::jsonb"), nullable=False
    )
    risks: Mapped[list[Any]] = mapped_column(
        JSONBType, default=list, server_default=text("'[]'::jsonb"), nullable=False
    )
    assumptions_json: Mapped[dict[str, Any]] = mapped_column(
        JSONBType, default=dict, server_default=text("'{}'::jsonb"), nullable=False
    )
    supporting_finding_ids: Mapped[list[str]] = mapped_column(
        JSONBType, default=list, server_default=text("'[]'::jsonb"), nullable=False
    )
    confidence_score: Mapped[Decimal] = mapped_column(
        Numeric(4, 3), default=Decimal("0.500"), server_default=text("0.500"), nullable=False
    )
    qa_status: Mapped[str] = mapped_column(
        String(32), default="needs_review", server_default=text("'needs_review'"), nullable=False
    )
    approval_status: Mapped[str] = mapped_column(
        String(32),
        default=RecommendationApprovalStatus.PENDING.value,
        server_default=text("'pending'"),
        nullable=False,
    )
    applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    applied_result_json: Mapped[dict[str, Any] | None] = mapped_column(JSONBType, nullable=True)

    evidence_links: Mapped[list[ResearchEvidenceLink]] = relationship(
        back_populates="recommendation",
        cascade="all, delete-orphan",
        foreign_keys="ResearchEvidenceLink.recommendation_id",
        overlaps="finding",
    )


class ResearchEvidenceLink(UUIDPrimaryKeyMixin, Base):
    """Provenance edge tracing findings and recommendations back to verifiable sources."""

    __tablename__ = "research_evidence_links"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "execution_id"],
            ["research_executions.organization_id", "research_executions.id"],
            name="fk_ev_link_org_exec",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["organization_id", "finding_id"],
            ["research_findings.organization_id", "research_findings.id"],
            name="fk_ev_link_org_finding",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["organization_id", "recommendation_id"],
            ["research_recommendations.organization_id", "research_recommendations.id"],
            name="fk_ev_link_org_rec",
            ondelete="CASCADE",
        ),
        Index("ix_ev_link_org_exec", "organization_id", "execution_id"),
        CheckConstraint(
            "finding_id IS NOT NULL OR recommendation_id IS NOT NULL",
            name="ev_link_target_required",
        ),
        CheckConstraint(
            "source_url IS NOT NULL OR raw_evidence_id IS NOT NULL OR "
            "price_observation_id IS NOT NULL OR review_observation_id IS NOT NULL OR "
            "forecast_run_id IS NOT NULL OR simulation_run_id IS NOT NULL OR "
            "product_id IS NOT NULL OR competitor_id IS NOT NULL",
            name="ev_link_source_anchor_required",
        ),
        CheckConstraint("jsonb_typeof(lineage_metadata) = 'object'", name="ev_link_meta_obj"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    execution_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), index=True, nullable=False)
    finding_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), index=True, nullable=True
    )
    recommendation_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), index=True, nullable=True
    )

    source_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("research_sources.id", ondelete="SET NULL"), nullable=True
    )
    connector_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source_type: Mapped[str] = mapped_column(String(48), nullable=False)
    source_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)

    collection_job_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("collection_jobs.id", ondelete="SET NULL"), nullable=True
    )
    raw_evidence_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("raw_evidence_metadata.id", ondelete="SET NULL"),
        nullable=True,
    )
    product_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("products.id", ondelete="SET NULL"), nullable=True
    )
    competitor_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("competitors.id", ondelete="SET NULL"), nullable=True
    )
    price_observation_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("price_observations.id", ondelete="SET NULL"), nullable=True
    )
    review_observation_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("review_observations.id", ondelete="SET NULL"), nullable=True
    )
    forecast_run_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("forecast_runs.id", ondelete="SET NULL"), nullable=True
    )
    simulation_run_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("simulation_runs.id", ondelete="SET NULL"), nullable=True
    )

    market_code: Mapped[str | None] = mapped_column(String(8), nullable=True)
    currency_code: Mapped[str | None] = mapped_column(String(8), nullable=True)
    evidence_excerpt: Mapped[str | None] = mapped_column(Text, nullable=True)
    collected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    observed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    lineage_metadata: Mapped[dict[str, Any]] = mapped_column(
        JSONBType, default=dict, server_default=text("'{}'::jsonb"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    finding: Mapped[ResearchFinding | None] = relationship(
        back_populates="evidence_links",
        foreign_keys=[finding_id],
        overlaps="recommendation",
    )
    recommendation: Mapped[ResearchRecommendation | None] = relationship(
        back_populates="evidence_links",
        foreign_keys=[recommendation_id],
        overlaps="finding",
    )


class ResearchApproval(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Immutable-history Human-in-the-Loop approval ledger with optimistic concurrency."""

    __tablename__ = "research_approvals"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "autonomous_project_id"],
            ["autonomous_research_projects.organization_id", "autonomous_research_projects.id"],
            name="fk_approval_org_proj",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "execution_id"],
            ["research_executions.organization_id", "research_executions.id"],
            name="fk_approval_org_exec",
            ondelete="CASCADE",
        ),
        Index(
            "uq_research_approvals_active_pending",
            "organization_id",
            "approval_type",
            "subject_type",
            "subject_id",
            unique=True,
            postgresql_where=text("status = 'pending'"),
        ),
        Index("ix_research_approvals_org_status", "organization_id", "status"),
        CheckConstraint(
            "approval_type IN ('budget_exceeded', 'plan_scope', 'scope_change', "
            "'consequential_action', 'strategic_recommendation')",
            name="approval_type_valid",
        ),
        CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'expired', 'cancelled')",
            name="approval_status_valid",
        ),
        CheckConstraint("version >= 1", name="approval_version_pos"),
        CheckConstraint(
            "(status NOT IN ('approved', 'rejected')) OR "
            "(decided_at IS NOT NULL AND decided_by_id IS NOT NULL)",
            name="approval_decided_fields_req",
        ),
        CheckConstraint(
            "(status != 'pending') OR (decided_at IS NULL)",
            name="approval_pending_no_decided_at",
        ),
        CheckConstraint("jsonb_typeof(details_json) = 'object'", name="approval_details_obj"),
        CheckConstraint("jsonb_typeof(decision_history) = 'array'", name="approval_hist_arr"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    autonomous_project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        index=True,
        nullable=False,
    )
    execution_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        index=True,
        nullable=True,
    )
    approval_type: Mapped[str] = mapped_column(String(48), nullable=False)
    subject_type: Mapped[str] = mapped_column(String(48), nullable=False)
    subject_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    status: Mapped[str] = mapped_column(
        String(32),
        default=ApprovalStatus.PENDING.value,
        server_default=text("'pending'"),
        nullable=False,
    )
    version: Mapped[int] = mapped_column(
        Integer, default=1, server_default=text("1"), nullable=False
    )

    requested_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    decided_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    summary: Mapped[str] = mapped_column(String(500), nullable=False)
    details_json: Mapped[dict[str, Any]] = mapped_column(
        JSONBType, default=dict, server_default=text("'{}'::jsonb"), nullable=False
    )
    decision_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    decision_history: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONBType, default=list, server_default=text("'[]'::jsonb"), nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    autonomous_project: Mapped[AutonomousResearchProject] = relationship(
        back_populates="approvals",
        foreign_keys=[autonomous_project_id],
    )


class AutonomousResearchReport(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Persisted executive research deliverable tracking strict 4-class evidence totals."""

    __tablename__ = "autonomous_research_reports"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "autonomous_project_id"],
            ["autonomous_research_projects.organization_id", "autonomous_research_projects.id"],
            name="fk_auto_report_org_proj",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "execution_id"],
            ["research_executions.organization_id", "research_executions.id"],
            name="fk_auto_report_org_exec",
            ondelete="RESTRICT",
        ),
        Index("ix_auto_report_org_exec", "organization_id", "execution_id"),
        CheckConstraint(
            "fact_count >= 0 AND calculated_count >= 0 AND "
            "assumption_count >= 0 AND interpretation_count >= 0",
            name="auto_report_counts_nonneg",
        ),
        CheckConstraint("jsonb_typeof(sections_json) = 'object'", name="auto_report_sec_obj"),
        CheckConstraint("jsonb_typeof(limitations_json) = 'array'", name="auto_report_lim_arr"),
        CheckConstraint(
            "jsonb_typeof(confidence_breakdown) = 'object'", name="auto_report_conf_obj"
        ),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    autonomous_project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        index=True,
        nullable=False,
    )
    execution_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        index=True,
        nullable=False,
    )

    title: Mapped[str] = mapped_column(String(300), nullable=False)
    executive_summary: Mapped[str] = mapped_column(Text, nullable=False)
    methodology: Mapped[str] = mapped_column(Text, nullable=False)
    fact_count: Mapped[int] = mapped_column(
        Integer, default=0, server_default=text("0"), nullable=False
    )
    calculated_count: Mapped[int] = mapped_column(
        Integer, default=0, server_default=text("0"), nullable=False
    )
    assumption_count: Mapped[int] = mapped_column(
        Integer, default=0, server_default=text("0"), nullable=False
    )
    interpretation_count: Mapped[int] = mapped_column(
        Integer, default=0, server_default=text("0"), nullable=False
    )
    sections_json: Mapped[dict[str, Any]] = mapped_column(
        JSONBType, default=dict, server_default=text("'{}'::jsonb"), nullable=False
    )
    limitations_json: Mapped[list[str]] = mapped_column(
        JSONBType, default=list, server_default=text("'[]'::jsonb"), nullable=False
    )
    confidence_breakdown: Mapped[dict[str, Any]] = mapped_column(
        JSONBType, default=dict, server_default=text("'{}'::jsonb"), nullable=False
    )

    autonomous_project: Mapped[AutonomousResearchProject] = relationship(
        back_populates="reports",
        foreign_keys=[autonomous_project_id],
    )


async def apply_approval_transition(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    approval_id: uuid.UUID,
    target_status: ApprovalStatus,
    actor_user_id: uuid.UUID | None,
    reason: str | None = None,
    expected_version: int | None = None,
    now: datetime | None = None,
) -> ResearchApproval:
    """Atomically transition a pending approval row using FOR UPDATE row locking.

    Preserves immutable decision history and prevents duplicate or conflicting
    concurrent updates across organizations and worker sessions.
    """
    if target_status == ApprovalStatus.PENDING:
        raise ConflictError("Cannot transition approval back into 'pending' state.")

    ts = now or datetime.now(UTC)
    stmt = (
        select(ResearchApproval)
        .where(
            ResearchApproval.id == approval_id,
            ResearchApproval.organization_id == organization_id,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    approval = (await session.execute(stmt)).scalar_one_or_none()
    if approval is None:
        raise NotFoundError("Approval record not found in organization.")

    if expected_version is not None and approval.version != expected_version:
        raise ConflictError(
            f"Approval version conflict: expected {expected_version}, found {approval.version}."
        )

    if approval.status != ApprovalStatus.PENDING.value:
        raise ConflictError(f"Approval already finalized in terminal state '{approval.status}'.")

    expires_at = approval.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)

    history = list(approval.decision_history or [])
    if expires_at <= ts and target_status in {ApprovalStatus.APPROVED, ApprovalStatus.REJECTED}:
        history.append(
            {
                "from_status": approval.status,
                "to_status": ApprovalStatus.EXPIRED.value,
                "actor_id": str(actor_user_id) if actor_user_id else None,
                "reason": "Approval TTL expired prior to decision.",
                "timestamp": ts.isoformat(),
                "version": approval.version + 1,
            }
        )
        approval.status = ApprovalStatus.EXPIRED.value
        approval.version = approval.version + 1
        approval.decision_reason = reason or "Expired past deadline"
        approval.decided_at = ts
        approval.decision_history = history
        await session.flush()
        raise ConflictError("Approval request has expired and cannot be approved or rejected.")

    if (
        target_status in {ApprovalStatus.APPROVED, ApprovalStatus.REJECTED}
        and actor_user_id is None
    ):
        raise ConflictError("Explicit human actor user_id is required for approval/rejection.")

    history.append(
        {
            "from_status": approval.status,
            "to_status": target_status.value,
            "actor_id": str(actor_user_id) if actor_user_id else None,
            "reason": reason,
            "timestamp": ts.isoformat(),
            "version": approval.version + 1,
        }
    )
    approval.status = target_status.value
    approval.version = approval.version + 1
    approval.decided_by_id = actor_user_id
    approval.decision_reason = reason
    approval.decided_at = ts
    approval.decision_history = history
    await session.flush()
    return approval


async def expire_stale_approvals(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    now: datetime | None = None,
) -> list[ResearchApproval]:
    """Expire overdue pending approvals for an organization while appending history."""
    ts = now or datetime.now(UTC)
    stmt = (
        select(ResearchApproval)
        .where(
            ResearchApproval.organization_id == organization_id,
            ResearchApproval.status == ApprovalStatus.PENDING.value,
            ResearchApproval.expires_at <= ts,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    stale = list((await session.execute(stmt)).scalars().all())
    for item in stale:
        history = list(item.decision_history or [])
        history.append(
            {
                "from_status": ApprovalStatus.PENDING.value,
                "to_status": ApprovalStatus.EXPIRED.value,
                "actor_id": None,
                "reason": "Approval TTL expired automatically.",
                "timestamp": ts.isoformat(),
                "version": item.version + 1,
            }
        )
        item.status = ApprovalStatus.EXPIRED.value
        item.version = item.version + 1
        item.decision_reason = item.decision_reason or "Approval TTL expired."
        item.decided_at = ts
        item.decision_history = history
    if stale:
        await session.flush()
    return stale


_PHASE10_EXTERNAL_ORG_FN_DDL = DDL(
    """
    CREATE OR REPLACE FUNCTION fn_enforce_phase10_external_org()
    RETURNS TRIGGER AS $$
    DECLARE
        ref_org uuid;
    BEGIN
        IF NEW.simulation_run_id IS NOT NULL THEN
            SELECT organization_id INTO ref_org
            FROM simulation_runs WHERE id = NEW.simulation_run_id;
            IF ref_org IS DISTINCT FROM NEW.organization_id THEN
                RAISE EXCEPTION 'Cross-org simulation_run_id forbidden'
                USING ERRCODE = '23514';
            END IF;
        END IF;
        IF NEW.forecast_run_id IS NOT NULL THEN
            SELECT organization_id INTO ref_org
            FROM forecast_runs WHERE id = NEW.forecast_run_id;
            IF ref_org IS DISTINCT FROM NEW.organization_id THEN
                RAISE EXCEPTION 'Cross-org forecast_run_id forbidden'
                USING ERRCODE = '23514';
            END IF;
        END IF;
        IF TG_TABLE_NAME = 'research_evidence_links' THEN
            IF NEW.collection_job_id IS NOT NULL THEN
                SELECT organization_id INTO ref_org
                FROM collection_jobs WHERE id = NEW.collection_job_id;
                IF ref_org IS DISTINCT FROM NEW.organization_id THEN
                    RAISE EXCEPTION 'Cross-org collection_job_id forbidden'
                    USING ERRCODE = '23514';
                END IF;
            END IF;
            IF NEW.raw_evidence_id IS NOT NULL THEN
                SELECT organization_id INTO ref_org
                FROM raw_evidence_metadata WHERE id = NEW.raw_evidence_id;
                IF ref_org IS DISTINCT FROM NEW.organization_id THEN
                    RAISE EXCEPTION 'Cross-org raw_evidence_id forbidden'
                    USING ERRCODE = '23514';
                END IF;
            END IF;
            IF NEW.product_id IS NOT NULL THEN
                SELECT organization_id INTO ref_org
                FROM products WHERE id = NEW.product_id;
                IF ref_org IS DISTINCT FROM NEW.organization_id THEN
                    RAISE EXCEPTION 'Cross-org product_id forbidden'
                    USING ERRCODE = '23514';
                END IF;
            END IF;
            IF NEW.competitor_id IS NOT NULL THEN
                SELECT organization_id INTO ref_org
                FROM competitors WHERE id = NEW.competitor_id;
                IF ref_org IS DISTINCT FROM NEW.organization_id THEN
                    RAISE EXCEPTION 'Cross-org competitor_id forbidden'
                    USING ERRCODE = '23514';
                END IF;
            END IF;
            IF NEW.price_observation_id IS NOT NULL THEN
                SELECT organization_id INTO ref_org
                FROM price_observations WHERE id = NEW.price_observation_id;
                IF ref_org IS DISTINCT FROM NEW.organization_id THEN
                    RAISE EXCEPTION 'Cross-org price_observation_id forbidden'
                    USING ERRCODE = '23514';
                END IF;
            END IF;
            IF NEW.review_observation_id IS NOT NULL THEN
                SELECT organization_id INTO ref_org
                FROM review_observations WHERE id = NEW.review_observation_id;
                IF ref_org IS DISTINCT FROM NEW.organization_id THEN
                    RAISE EXCEPTION 'Cross-org review_observation_id forbidden'
                    USING ERRCODE = '23514';
                END IF;
            END IF;
        END IF;
        RETURN NEW;
    END;
    $$ LANGUAGE plpgsql;
    """
)

_PHASE10_REC_DROP_TRIGGER_DDL = DDL(
    "DROP TRIGGER IF EXISTS trg_phase10_rec_external_org ON research_recommendations"
)
_PHASE10_REC_CREATE_TRIGGER_DDL = DDL(
    """
    CREATE TRIGGER trg_phase10_rec_external_org
    BEFORE INSERT OR UPDATE ON research_recommendations
    FOR EACH ROW EXECUTE FUNCTION fn_enforce_phase10_external_org()
    """
)
_PHASE10_EV_DROP_TRIGGER_DDL = DDL(
    "DROP TRIGGER IF EXISTS trg_phase10_ev_external_org ON research_evidence_links"
)
_PHASE10_EV_CREATE_TRIGGER_DDL = DDL(
    """
    CREATE TRIGGER trg_phase10_ev_external_org
    BEFORE INSERT OR UPDATE ON research_evidence_links
    FOR EACH ROW EXECUTE FUNCTION fn_enforce_phase10_external_org()
    """
)

for _tbl, _ddl in (
    (ResearchRecommendation.__table__, _PHASE10_EXTERNAL_ORG_FN_DDL),
    (ResearchRecommendation.__table__, _PHASE10_REC_DROP_TRIGGER_DDL),
    (ResearchRecommendation.__table__, _PHASE10_REC_CREATE_TRIGGER_DDL),
    (ResearchEvidenceLink.__table__, _PHASE10_EXTERNAL_ORG_FN_DDL),
    (ResearchEvidenceLink.__table__, _PHASE10_EV_DROP_TRIGGER_DDL),
    (ResearchEvidenceLink.__table__, _PHASE10_EV_CREATE_TRIGGER_DDL),
):
    event.listen(_tbl, "after_create", _ddl.execute_if(dialect="postgresql"))
