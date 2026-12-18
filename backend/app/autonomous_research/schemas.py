"""Pydantic v2 API & governance contracts for Phase 10 HITL approvals and pause/resume."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.agent_research import ResearchDepth, ResearchExecutionStatus
from app.models.autonomous_research import (
    ApprovalStatus,
    ApprovalType,
    AutonomousProjectStatus,
    AutonomousRecommendationPriority,
    EvidenceClassification,
    FindingCategory,
    PlanApprovalStatus,
    RecommendationApprovalStatus,
)


class EvidenceRefInput(BaseModel):
    """Typed tenant-scoped evidence reference attached to an approval request."""

    finding_id: UUID | None = None
    recommendation_id: UUID | None = None
    evidence_link_id: UUID | None = None
    execution_plan_id: UUID | None = None
    simulation_run_id: UUID | None = None
    forecast_run_id: UUID | None = None
    product_id: UUID | None = None
    competitor_id: UUID | None = None
    collection_job_id: UUID | None = None
    price_observation_id: UUID | None = None
    review_observation_id: UUID | None = None
    source_url: str | None = Field(default=None, max_length=1000)
    note: str | None = Field(default=None, max_length=400)


class ApprovalCreateRequest(BaseModel):
    """Validated request to raise an idempotent Human-in-the-Loop approval gate."""

    organization_id: UUID
    autonomous_project_id: UUID | None = None
    execution_id: UUID | None = None
    approval_type: ApprovalType
    subject_type: str = Field(min_length=2, max_length=48)
    subject_id: UUID
    summary: str = Field(min_length=3, max_length=500)
    reason: str | None = Field(default=None, max_length=1000)
    requested_action: dict[str, Any] = Field(default_factory=dict)
    details: dict[str, Any] = Field(default_factory=dict)
    evidence_references: list[EvidenceRefInput] = Field(default_factory=list, max_length=50)
    ttl_hours: int | None = Field(default=None, ge=1, le=720)
    expires_at: datetime | None = None
    pause_execution: bool = True
    require_separation_of_duties: bool | None = None

    @field_validator("subject_type", "summary")
    @classmethod
    def clean_required_str(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank")
        return cleaned


class ApprovalDecisionRequest(BaseModel):
    """Approve or reject a pending HITL approval request."""

    decision: Literal["approved", "rejected"]
    reason: str | None = Field(default=None, max_length=1500)
    expected_version: int | None = Field(default=None, ge=1)
    auto_resume: bool = True


class ApprovalActionRequest(BaseModel):
    """Decision payload for explicit /approve or /reject action endpoints."""

    reason: str | None = Field(default=None, max_length=1500)
    expected_version: int | None = Field(default=None, ge=1)
    auto_resume: bool = True


class ApprovalCancelRequest(BaseModel):
    """Cancellation payload for a pending approval request."""

    reason: str | None = Field(default=None, max_length=1500)
    expected_version: int | None = Field(default=None, ge=1)


class ExecutionPauseRequest(BaseModel):
    """Optional reason supplied when manually pausing an execution."""

    reason: str | None = Field(default="Paused by user", max_length=200)


class ExecutionResumeRequest(BaseModel):
    """Safe resume request optionally pinning an approved approval_id and expected version."""

    approval_id: UUID | None = None
    reason: str | None = Field(default=None, max_length=500)


class ExecutionCancelRequest(BaseModel):
    """Optional cancellation reason when stopping a running, paused, or awaiting execution."""

    reason: str | None = Field(default="Cancelled by user", max_length=500)


class ApprovalDecisionHistoryEntry(BaseModel):
    """Single immutable state transition recorded on a ResearchApproval."""

    from_status: str | None = None
    to_status: str
    actor_id: str | None = None
    reason: str | None = None
    timestamp: str
    version: int


class ApprovalRead(BaseModel):
    """Sanitized, tenant-scoped approval record exposed by REST endpoints."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    autonomous_project_id: UUID
    execution_id: UUID | None = None
    approval_type: ApprovalType
    subject_type: str
    subject_id: UUID
    status: ApprovalStatus
    version: int
    requested_by_id: UUID | None = None
    decided_by_id: UUID | None = None
    summary: str
    details_json: dict[str, Any]
    decision_reason: str | None = None
    decision_history: list[dict[str, Any]]
    expires_at: datetime
    decided_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class BudgetLimitsInput(BaseModel):
    """User-requested execution budget limits (always clamped to server-side hard caps)."""

    max_agent_executions: int | None = Field(default=None, ge=1, le=60)
    max_tool_calls: int | None = Field(default=None, ge=1, le=200)
    max_retries: int | None = Field(default=None, ge=0, le=10)
    max_duration_seconds: int | None = Field(default=None, ge=10, le=3600)
    per_agent_timeout_seconds: float | None = Field(default=None, ge=1.0, le=300.0)
    max_concurrent_agents: int | None = Field(default=None, ge=1, le=10)
    max_evidence_records: int | None = Field(default=None, ge=1, le=1000)
    max_tokens: int | None = Field(default=None, ge=100, le=2_000_000)
    max_cost_usd: Decimal | None = Field(default=None, ge=Decimal("0"))


class AutonomousProjectCreateRequest(BaseModel):
    """Create a tenant-scoped AutonomousResearchProject plus its initial ResearchObjective."""

    organization_id: UUID
    name: str = Field(min_length=2, max_length=200)
    slug: str | None = Field(default=None, min_length=2, max_length=160)
    description: str | None = Field(default=None, max_length=2000)
    target_markets: list[str] = Field(default_factory=lambda: ["US"], min_length=1, max_length=20)
    competitor_scope: list[str] = Field(default_factory=list, max_length=50)
    product_categories: list[str] = Field(default_factory=list, max_length=50)
    require_plan_approval: bool = False
    require_action_approval: bool = True
    require_separation_of_duties: bool = False
    objective_title: str = Field(min_length=3, max_length=240)
    objective_text: str = Field(min_length=8, max_length=4000)
    research_depth: ResearchDepth = ResearchDepth.STANDARD
    requested_agents: list[str] = Field(default_factory=list, max_length=9)
    budget_limits: BudgetLimitsInput | None = None

    @field_validator("name", "objective_title", "objective_text")
    @classmethod
    def clean_non_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank")
        return cleaned


class AutonomousProjectUpdateRequest(BaseModel):
    """Update project configuration, market scope, governance defaults, or budget caps."""

    name: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    target_markets: list[str] | None = Field(default=None, min_length=1, max_length=20)
    competitor_scope: list[str] | None = Field(default=None, max_length=50)
    product_categories: list[str] | None = Field(default=None, max_length=50)
    require_plan_approval: bool | None = None
    require_action_approval: bool | None = None
    require_separation_of_duties: bool | None = None
    requested_agents: list[str] | None = Field(default=None, max_length=9)
    budget_limits: BudgetLimitsInput | None = None


class ResearchObjectiveUpsertRequest(BaseModel):
    """Create a new versioned active objective revision preserving historical versions."""

    title: str = Field(min_length=3, max_length=240)
    objective_text: str = Field(min_length=8, max_length=4000)
    target_countries: list[str] = Field(default_factory=lambda: ["US"], min_length=1, max_length=20)
    competitor_hints: list[str] = Field(default_factory=list, max_length=50)
    product_categories: list[str] = Field(default_factory=list, max_length=50)
    research_depth: ResearchDepth = ResearchDepth.STANDARD
    requested_agents: list[str] = Field(default_factory=list, max_length=9)
    budget_limits: BudgetLimitsInput | None = None

    @field_validator("title", "objective_text")
    @classmethod
    def clean_obj_str(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Objective field cannot be blank")
        return cleaned


class ResearchObjectiveRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    autonomous_project_id: UUID
    created_by_id: UUID | None = None
    version: int
    title: str
    objective_text: str
    target_countries: list[str]
    competitor_hints: list[str]
    product_categories: list[str]
    research_depth: ResearchDepth
    budget_limits_json: dict[str, Any]
    evidence_requirements_json: dict[str, Any]
    is_active: bool
    created_at: datetime
    updated_at: datetime


class ExecutionPlanGenerateRequest(BaseModel):
    """Generate a structured draft ResearchExecutionPlan using Agent 1 planner rules."""

    objective_id: UUID | None = None
    requested_agents: list[str] = Field(default_factory=list, max_length=9)
    target_urls: list[str] = Field(default_factory=list, max_length=20)
    budget_limits: BudgetLimitsInput | None = None
    require_plan_approval: bool | None = None
    parent_plan_id: UUID | None = None


class PlanApproveRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=1500)


class ResearchExecutionPlanRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    autonomous_project_id: UUID
    objective_id: UUID
    parent_plan_id: UUID | None = None
    version: int
    interpreted_objective: str
    selected_agents: list[str]
    research_questions: list[str]
    required_evidence_types: list[str]
    selected_sources: list[str]
    planned_tasks: list[dict[str, Any]]
    missing_information: list[str]
    estimated_cost_usd: Decimal | None = None
    estimated_duration_seconds: int | None = None
    requires_human_approval: bool
    approval_status: PlanApprovalStatus
    plan_hash: str
    created_at: datetime
    updated_at: datetime


class AutonomousExecutionStartRequest(BaseModel):
    """Launch an autonomous research execution within server-enforced limits."""

    objective_id: UUID | None = None
    execution_plan_id: UUID | None = None
    category: str | None = Field(default=None, max_length=120)
    brand_or_product: str | None = Field(default=None, max_length=200)
    target_countries: list[str] | None = Field(default=None, max_length=20)
    target_urls: list[str] = Field(default_factory=list, max_length=20)
    research_depth: ResearchDepth | None = None
    requested_agents: list[str] = Field(default_factory=list, max_length=9)
    budget_limits: BudgetLimitsInput | None = None
    model_provider: str | None = Field(default=None, max_length=32)
    model_name: str | None = Field(default=None, max_length=80)
    idempotency_key: str | None = Field(default=None, max_length=128)
    require_plan_approval: bool | None = None
    require_action_approval: bool | None = None
    require_recommendation_approval: bool | None = None
    require_budget_approval: bool | None = None
    allow_live_collection: bool = False


class AutonomousExecutionSummaryRead(BaseModel):
    id: UUID
    organization_id: UUID
    autonomous_project_id: UUID | None = None
    objective_id: UUID | None = None
    execution_plan_id: UUID | None = None
    objective: str
    research_depth: ResearchDepth
    target_countries: list[str]
    status: ResearchExecutionStatus
    current_node: str | None = None
    progress_percent: int
    workflow_version: str
    selected_agents: list[str]
    iterations_completed: int
    collection_tasks_used: int
    tokens_used: int
    estimated_cost_usd: Decimal | None = None
    max_duration_seconds: int
    max_iterations: int
    max_collection_tasks: int
    max_retries: int
    max_tokens: int
    max_cost_usd: Decimal | None = None
    verified_observations_count: int
    paused_at: datetime | None = None
    pause_reason: str | None = None
    error_summary: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    cancelled_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class AutonomousExecutionDetailRead(AutonomousExecutionSummaryRead):
    plan: ResearchExecutionPlanRead | None = None
    findings_count: int = 0
    evidence_links_count: int = 0
    recommendations_count: int = 0
    pending_approvals_count: int = 0
    report_id: UUID | None = None


class AutonomousExecutionListResponse(BaseModel):
    items: list[AutonomousExecutionSummaryRead]
    total: int
    limit: int
    offset: int


class AgentRunRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    execution_id: UUID
    agent_name: str
    node_name: str
    status: str
    iteration_number: int
    retry_count: int
    current_task: str | None = None
    tool_calls_count: int
    tokens_used: int
    estimated_cost_usd: Decimal | None = None
    duration_ms: int | None = None
    error_message: str | None = None
    output_summary: dict[str, Any]
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime


class ExecutionTraceResponse(BaseModel):
    execution_id: UUID
    organization_id: UUID
    status: ResearchExecutionStatus
    current_node: str | None = None
    progress_percent: int
    selected_agents: list[str]
    agent_runs: list[AgentRunRead]
    audit_events: list[AuditEventRead]


class EvidenceLinkRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    execution_id: UUID
    finding_id: UUID | None = None
    recommendation_id: UUID | None = None
    source_id: UUID | None = None
    connector_key: str | None = None
    source_type: str
    source_url: str | None = None
    collection_job_id: UUID | None = None
    raw_evidence_id: UUID | None = None
    product_id: UUID | None = None
    competitor_id: UUID | None = None
    price_observation_id: UUID | None = None
    review_observation_id: UUID | None = None
    forecast_run_id: UUID | None = None
    simulation_run_id: UUID | None = None
    market_code: str | None = None
    currency_code: str | None = None
    evidence_excerpt: str | None = None
    collected_at: datetime
    observed_at: datetime | None = None
    lineage_metadata: dict[str, Any]
    created_at: datetime


class ResearchFindingRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    execution_id: UUID
    agent_name: str
    finding_category: FindingCategory
    classification: EvidenceClassification
    title: str
    claim_text: str
    structured_payload: dict[str, Any]
    market_code: str | None = None
    currency_code: str | None = None
    confidence_score: Decimal
    confidence_breakdown: dict[str, Any]
    freshness_status: str
    qa_status: str
    qa_notes: str | None = None
    contradicts_finding_id: UUID | None = None
    dedup_fingerprint: str
    evidence_links: list[EvidenceLinkRead] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class ResearchFindingListResponse(BaseModel):
    items: list[ResearchFindingRead]
    total: int
    limit: int
    offset: int


class EvidenceLinkListResponse(BaseModel):
    items: list[EvidenceLinkRead]
    total: int
    limit: int
    offset: int


class ResearchRecommendationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    execution_id: UUID
    simulation_run_id: UUID | None = None
    forecast_run_id: UUID | None = None
    title: str
    action_summary: str
    rationale: str
    priority: AutonomousRecommendationPriority
    expected_tradeoffs: list[Any]
    risks: list[Any]
    assumptions_json: dict[str, Any]
    supporting_finding_ids: list[str]
    confidence_score: Decimal
    qa_status: str
    approval_status: RecommendationApprovalStatus
    applied_at: datetime | None = None
    applied_result_json: dict[str, Any] | None = None
    evidence_links: list[EvidenceLinkRead] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class ResearchRecommendationListResponse(BaseModel):
    items: list[ResearchRecommendationRead]
    total: int
    limit: int
    offset: int


class RecommendationDecisionRequest(BaseModel):
    decision: Literal["approved", "rejected"]
    reason: str | None = Field(default=None, max_length=1500)


class AutonomousReportRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    autonomous_project_id: UUID
    execution_id: UUID
    title: str
    executive_summary: str
    methodology: str
    fact_count: int
    calculated_count: int
    assumption_count: int
    interpretation_count: int
    sections_json: dict[str, Any]
    limitations_json: list[str]
    confidence_breakdown: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class AutonomousReportListResponse(BaseModel):
    items: list[AutonomousReportRead]
    total: int
    limit: int
    offset: int


class AutonomousProjectRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    legacy_project_id: UUID | None = None
    created_by_id: UUID | None = None
    name: str
    slug: str
    description: str | None = None
    status: AutonomousProjectStatus
    target_markets: list[str]
    competitor_scope: list[str]
    product_categories: list[str]
    require_plan_approval: bool
    require_action_approval: bool
    default_budget_json: dict[str, Any]
    archived_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class AutonomousProjectDetailRead(AutonomousProjectRead):
    active_objective: ResearchObjectiveRead | None = None
    objectives: list[ResearchObjectiveRead] = Field(default_factory=list)
    plans: list[ResearchExecutionPlanRead] = Field(default_factory=list)
    executions: list[AutonomousExecutionSummaryRead] = Field(default_factory=list)
    pending_approvals_count: int = 0


class AutonomousProjectListResponse(BaseModel):
    items: list[AutonomousProjectRead]
    total: int
    limit: int
    offset: int


class AgentDescriptorRead(BaseModel):
    agent_key: str
    node_name: str
    display_name: str
    phase_role: str
    is_mandatory: bool
    is_parallel_branch: bool


class ServerBudgetBoundsRead(BaseModel):
    hard_max_agent_executions: int
    hard_max_tool_calls: int
    hard_max_retries: int
    hard_max_duration_seconds: int
    hard_max_concurrent_agents: int
    hard_max_evidence_records: int
    hard_max_tokens: int
    depth_presets: dict[str, dict[str, Any]]


class EvidenceCoverageStatsRead(BaseModel):
    total_findings: int
    verified_findings: int
    needs_review_findings: int
    rejected_findings: int
    incomplete_findings: int
    total_evidence_links: int
    by_classification: dict[str, int]


class ConfidenceDistributionRead(BaseModel):
    high_count: int
    medium_count: int
    low_count: int
    average_confidence: Decimal | None = None


class AutonomousDashboardSummaryRead(BaseModel):
    organization_id: UUID | None = None
    total_projects: int
    active_projects: int
    archived_projects: int
    active_executions: int
    paused_executions: int
    awaiting_approval_executions: int
    completed_executions: int
    partially_completed_executions: int
    failed_executions: int
    cancelled_executions: int
    pending_approvals: int
    evidence_coverage: EvidenceCoverageStatsRead
    confidence_distribution: ConfidenceDistributionRead
    recent_executions: list[AutonomousExecutionSummaryRead]
    recent_activity: list[AuditEventRead]
    latest_recommendations: list[ResearchRecommendationRead]
    agent_catalog: list[AgentDescriptorRead]
    server_budget_limits: ServerBudgetBoundsRead


class ApprovalListResponse(BaseModel):
    """Paginated listing of HITL approvals scoped to authorized organizations."""

    items: list[ApprovalRead]
    total: int
    limit: int
    offset: int


class AuditEventRead(BaseModel):
    """Sanitized governance audit event derived from AgentExecutionEvent."""

    id: UUID
    organization_id: UUID
    execution_id: UUID
    agent_run_id: UUID | None = None
    agent_name: str
    event_type: str
    message: str
    details: dict[str, Any] | None = None
    created_at: datetime


class ApprovalHistoryResponse(BaseModel):
    """Combined immutable decision_history & persisted execution audit events for one approval."""

    approval_id: UUID
    organization_id: UUID
    execution_id: UUID | None = None
    approval_type: ApprovalType
    status: ApprovalStatus
    version: int
    decision_history: list[dict[str, Any]]
    audit_events: list[AuditEventRead]


class ExecutionGovernanceStatusRead(BaseModel):
    """Safe, bounded execution & pause/resume telemetry (zero raw internal graph state)."""

    execution_id: UUID
    organization_id: UUID
    autonomous_project_id: UUID | None = None
    execution_plan_id: UUID | None = None
    workflow_version: str
    status: ResearchExecutionStatus
    current_node: str | None = None
    progress_percent: int
    paused_at: datetime | None = None
    pause_reason: str | None = None
    error_summary: str | None = None
    selected_agents: list[str]
    has_checkpoint: bool = False
    checkpoint_step: int | None = None
    completed_agents: list[str] = Field(default_factory=list)
    node_statuses: dict[str, str] = Field(default_factory=dict)
    pending_gate_node: str | None = None
    pending_approvals: list[ApprovalRead] = Field(default_factory=list)
    latest_approval: ApprovalRead | None = None
    can_pause: bool = False
    can_resume: bool = False
    can_cancel: bool = False
    started_at: datetime | None = None
    completed_at: datetime | None = None
    cancelled_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class BudgetLimitsInput(BaseModel):
    """User-requested execution budget limits (always clamped to server-side hard caps)."""

    max_agent_executions: int | None = Field(default=None, ge=1, le=60)
    max_tool_calls: int | None = Field(default=None, ge=1, le=200)
    max_retries: int | None = Field(default=None, ge=0, le=10)
    max_duration_seconds: int | None = Field(default=None, ge=10, le=3600)
    per_agent_timeout_seconds: float | None = Field(default=None, ge=1.0, le=300.0)
    max_concurrent_agents: int | None = Field(default=None, ge=1, le=10)
    max_evidence_records: int | None = Field(default=None, ge=1, le=1000)
    max_tokens: int | None = Field(default=None, ge=100, le=2_000_000)
    max_cost_usd: Decimal | None = Field(default=None, ge=Decimal("0"))


class AutonomousProjectCreateRequest(BaseModel):
    """Create a tenant-scoped AutonomousResearchProject plus its initial ResearchObjective."""

    organization_id: UUID
    name: str = Field(min_length=2, max_length=200)
    slug: str | None = Field(default=None, min_length=2, max_length=160)
    description: str | None = Field(default=None, max_length=2000)
    target_markets: list[str] = Field(default_factory=lambda: ["US"], min_length=1, max_length=20)
    competitor_scope: list[str] = Field(default_factory=list, max_length=50)
    product_categories: list[str] = Field(default_factory=list, max_length=50)
    require_plan_approval: bool = False
    require_action_approval: bool = True
    require_separation_of_duties: bool = False
    objective_title: str = Field(min_length=3, max_length=240)
    objective_text: str = Field(min_length=8, max_length=4000)
    research_depth: ResearchDepth = ResearchDepth.STANDARD
    requested_agents: list[str] = Field(default_factory=list, max_length=9)
    budget_limits: BudgetLimitsInput | None = None

    @field_validator("name", "objective_title", "objective_text")
    @classmethod
    def clean_non_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank")
        return cleaned


class AutonomousProjectUpdateRequest(BaseModel):
    """Update project configuration, market scope, governance defaults, or budget caps."""

    name: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    target_markets: list[str] | None = Field(default=None, min_length=1, max_length=20)
    competitor_scope: list[str] | None = Field(default=None, max_length=50)
    product_categories: list[str] | None = Field(default=None, max_length=50)
    require_plan_approval: bool | None = None
    require_action_approval: bool | None = None
    require_separation_of_duties: bool | None = None
    requested_agents: list[str] | None = Field(default=None, max_length=9)
    budget_limits: BudgetLimitsInput | None = None


class ResearchObjectiveUpsertRequest(BaseModel):
    """Create a new versioned active objective revision preserving historical versions."""

    title: str = Field(min_length=3, max_length=240)
    objective_text: str = Field(min_length=8, max_length=4000)
    target_countries: list[str] = Field(default_factory=lambda: ["US"], min_length=1, max_length=20)
    competitor_hints: list[str] = Field(default_factory=list, max_length=50)
    product_categories: list[str] = Field(default_factory=list, max_length=50)
    research_depth: ResearchDepth = ResearchDepth.STANDARD
    requested_agents: list[str] = Field(default_factory=list, max_length=9)
    budget_limits: BudgetLimitsInput | None = None

    @field_validator("title", "objective_text")
    @classmethod
    def clean_obj_str(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Objective field cannot be blank")
        return cleaned


class ResearchObjectiveRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    autonomous_project_id: UUID
    created_by_id: UUID | None = None
    version: int
    title: str
    objective_text: str
    target_countries: list[str]
    competitor_hints: list[str]
    product_categories: list[str]
    research_depth: ResearchDepth
    budget_limits_json: dict[str, Any]
    evidence_requirements_json: dict[str, Any]
    is_active: bool
    created_at: datetime
    updated_at: datetime


class ExecutionPlanGenerateRequest(BaseModel):
    """Generate a structured draft ResearchExecutionPlan using Agent 1 planner rules."""

    objective_id: UUID | None = None
    requested_agents: list[str] = Field(default_factory=list, max_length=9)
    target_urls: list[str] = Field(default_factory=list, max_length=20)
    budget_limits: BudgetLimitsInput | None = None
    require_plan_approval: bool | None = None
    parent_plan_id: UUID | None = None


class PlanApproveRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=1500)


class ResearchExecutionPlanRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    autonomous_project_id: UUID
    objective_id: UUID
    parent_plan_id: UUID | None = None
    version: int
    interpreted_objective: str
    selected_agents: list[str]
    research_questions: list[str]
    required_evidence_types: list[str]
    selected_sources: list[str]
    planned_tasks: list[dict[str, Any]]
    missing_information: list[str]
    estimated_cost_usd: Decimal | None = None
    estimated_duration_seconds: int | None = None
    requires_human_approval: bool
    approval_status: PlanApprovalStatus
    plan_hash: str
    created_at: datetime
    updated_at: datetime


class AutonomousExecutionStartRequest(BaseModel):
    """Launch an autonomous research execution within server-enforced limits."""

    objective_id: UUID | None = None
    execution_plan_id: UUID | None = None
    category: str | None = Field(default=None, max_length=120)
    brand_or_product: str | None = Field(default=None, max_length=200)
    target_countries: list[str] | None = Field(default=None, max_length=20)
    target_urls: list[str] = Field(default_factory=list, max_length=20)
    research_depth: ResearchDepth | None = None
    requested_agents: list[str] = Field(default_factory=list, max_length=9)
    budget_limits: BudgetLimitsInput | None = None
    model_provider: str | None = Field(default=None, max_length=32)
    model_name: str | None = Field(default=None, max_length=80)
    idempotency_key: str | None = Field(default=None, max_length=128)
    require_plan_approval: bool | None = None
    require_action_approval: bool | None = None
    require_recommendation_approval: bool | None = None
    require_budget_approval: bool | None = None
    allow_live_collection: bool = False


class AutonomousExecutionSummaryRead(BaseModel):
    id: UUID
    organization_id: UUID
    autonomous_project_id: UUID | None = None
    objective_id: UUID | None = None
    execution_plan_id: UUID | None = None
    objective: str
    research_depth: ResearchDepth
    target_countries: list[str]
    status: ResearchExecutionStatus
    current_node: str | None = None
    progress_percent: int
    workflow_version: str
    selected_agents: list[str]
    iterations_completed: int
    collection_tasks_used: int
    tokens_used: int
    estimated_cost_usd: Decimal | None = None
    max_duration_seconds: int
    max_iterations: int
    max_collection_tasks: int
    max_retries: int
    max_tokens: int
    max_cost_usd: Decimal | None = None
    verified_observations_count: int
    paused_at: datetime | None = None
    pause_reason: str | None = None
    error_summary: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    cancelled_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class AutonomousExecutionDetailRead(AutonomousExecutionSummaryRead):
    plan: ResearchExecutionPlanRead | None = None
    findings_count: int = 0
    evidence_links_count: int = 0
    recommendations_count: int = 0
    pending_approvals_count: int = 0
    report_id: UUID | None = None


class AutonomousExecutionListResponse(BaseModel):
    items: list[AutonomousExecutionSummaryRead]
    total: int
    limit: int
    offset: int


class AgentRunRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    execution_id: UUID
    agent_name: str
    node_name: str
    status: str
    iteration_number: int
    retry_count: int
    current_task: str | None = None
    tool_calls_count: int
    tokens_used: int
    estimated_cost_usd: Decimal | None = None
    duration_ms: int | None = None
    error_message: str | None = None
    output_summary: dict[str, Any]
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime


class ExecutionTraceResponse(BaseModel):
    execution_id: UUID
    organization_id: UUID
    status: ResearchExecutionStatus
    current_node: str | None = None
    progress_percent: int
    selected_agents: list[str]
    agent_runs: list[AgentRunRead]
    audit_events: list[AuditEventRead]


class EvidenceLinkRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    execution_id: UUID
    finding_id: UUID | None = None
    recommendation_id: UUID | None = None
    source_id: UUID | None = None
    connector_key: str | None = None
    source_type: str
    source_url: str | None = None
    collection_job_id: UUID | None = None
    raw_evidence_id: UUID | None = None
    product_id: UUID | None = None
    competitor_id: UUID | None = None
    price_observation_id: UUID | None = None
    review_observation_id: UUID | None = None
    forecast_run_id: UUID | None = None
    simulation_run_id: UUID | None = None
    market_code: str | None = None
    currency_code: str | None = None
    evidence_excerpt: str | None = None
    collected_at: datetime
    observed_at: datetime | None = None
    lineage_metadata: dict[str, Any]
    created_at: datetime


class ResearchFindingRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    execution_id: UUID
    agent_name: str
    finding_category: FindingCategory
    classification: EvidenceClassification
    title: str
    claim_text: str
    structured_payload: dict[str, Any]
    market_code: str | None = None
    currency_code: str | None = None
    confidence_score: Decimal
    confidence_breakdown: dict[str, Any]
    freshness_status: str
    qa_status: str
    qa_notes: str | None = None
    contradicts_finding_id: UUID | None = None
    dedup_fingerprint: str
    evidence_links: list[EvidenceLinkRead] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class ResearchFindingListResponse(BaseModel):
    items: list[ResearchFindingRead]
    total: int
    limit: int
    offset: int


class EvidenceLinkListResponse(BaseModel):
    items: list[EvidenceLinkRead]
    total: int
    limit: int
    offset: int


class ResearchRecommendationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    execution_id: UUID
    simulation_run_id: UUID | None = None
    forecast_run_id: UUID | None = None
    title: str
    action_summary: str
    rationale: str
    priority: AutonomousRecommendationPriority
    expected_tradeoffs: list[Any]
    risks: list[Any]
    assumptions_json: dict[str, Any]
    supporting_finding_ids: list[str]
    confidence_score: Decimal
    qa_status: str
    approval_status: RecommendationApprovalStatus
    applied_at: datetime | None = None
    applied_result_json: dict[str, Any] | None = None
    evidence_links: list[EvidenceLinkRead] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class ResearchRecommendationListResponse(BaseModel):
    items: list[ResearchRecommendationRead]
    total: int
    limit: int
    offset: int


class RecommendationDecisionRequest(BaseModel):
    decision: Literal["approved", "rejected"]
    reason: str | None = Field(default=None, max_length=1500)


class AutonomousReportRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    autonomous_project_id: UUID
    execution_id: UUID
    title: str
    executive_summary: str
    methodology: str
    fact_count: int
    calculated_count: int
    assumption_count: int
    interpretation_count: int
    sections_json: dict[str, Any]
    limitations_json: list[str]
    confidence_breakdown: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class AutonomousReportListResponse(BaseModel):
    items: list[AutonomousReportRead]
    total: int
    limit: int
    offset: int


class AutonomousProjectRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    legacy_project_id: UUID | None = None
    created_by_id: UUID | None = None
    name: str
    slug: str
    description: str | None = None
    status: AutonomousProjectStatus
    target_markets: list[str]
    competitor_scope: list[str]
    product_categories: list[str]
    require_plan_approval: bool
    require_action_approval: bool
    default_budget_json: dict[str, Any]
    archived_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class AutonomousProjectDetailRead(AutonomousProjectRead):
    active_objective: ResearchObjectiveRead | None = None
    objectives: list[ResearchObjectiveRead] = Field(default_factory=list)
    plans: list[ResearchExecutionPlanRead] = Field(default_factory=list)
    executions: list[AutonomousExecutionSummaryRead] = Field(default_factory=list)
    pending_approvals_count: int = 0


class AutonomousProjectListResponse(BaseModel):
    items: list[AutonomousProjectRead]
    total: int
    limit: int
    offset: int


class AgentDescriptorRead(BaseModel):
    agent_key: str
    node_name: str
    display_name: str
    phase_role: str
    is_mandatory: bool
    is_parallel_branch: bool


class ServerBudgetBoundsRead(BaseModel):
    hard_max_agent_executions: int
    hard_max_tool_calls: int
    hard_max_retries: int
    hard_max_duration_seconds: int
    hard_max_concurrent_agents: int
    hard_max_evidence_records: int
    hard_max_tokens: int
    depth_presets: dict[str, dict[str, Any]]


class EvidenceCoverageStatsRead(BaseModel):
    total_findings: int
    verified_findings: int
    needs_review_findings: int
    rejected_findings: int
    incomplete_findings: int
    total_evidence_links: int
    by_classification: dict[str, int]


class ConfidenceDistributionRead(BaseModel):
    high_count: int
    medium_count: int
    low_count: int
    average_confidence: Decimal | None = None


class AutonomousDashboardSummaryRead(BaseModel):
    organization_id: UUID | None = None
    total_projects: int
    active_projects: int
    archived_projects: int
    active_executions: int
    paused_executions: int
    awaiting_approval_executions: int
    completed_executions: int
    partially_completed_executions: int
    failed_executions: int
    cancelled_executions: int
    pending_approvals: int
    evidence_coverage: EvidenceCoverageStatsRead
    confidence_distribution: ConfidenceDistributionRead
    recent_executions: list[AutonomousExecutionSummaryRead]
    recent_activity: list[AuditEventRead]
    latest_recommendations: list[ResearchRecommendationRead]
    agent_catalog: list[AgentDescriptorRead]
    server_budget_limits: ServerBudgetBoundsRead
