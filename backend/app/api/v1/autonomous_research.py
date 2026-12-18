"""Versioned Phase 10 HITL approval governance and full research workspace endpoints."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Query, Response, status

from app.api.deps import CurrentUser, DbSession, ResearchManagerDep
from app.autonomous_research.approvals import ApprovalGovernanceService, sanitize_approval_payload
from app.autonomous_research.schemas import (
    AgentRunRead,
    ApprovalActionRequest,
    ApprovalCancelRequest,
    ApprovalCreateRequest,
    ApprovalDecisionRequest,
    ApprovalHistoryResponse,
    ApprovalListResponse,
    ApprovalRead,
    AuditEventRead,
    AutonomousDashboardSummaryRead,
    AutonomousExecutionDetailRead,
    AutonomousExecutionListResponse,
    AutonomousExecutionStartRequest,
    AutonomousExecutionSummaryRead,
    AutonomousProjectCreateRequest,
    AutonomousProjectDetailRead,
    AutonomousProjectListResponse,
    AutonomousProjectRead,
    AutonomousProjectUpdateRequest,
    AutonomousReportListResponse,
    AutonomousReportRead,
    EvidenceLinkListResponse,
    EvidenceLinkRead,
    ExecutionCancelRequest,
    ExecutionGovernanceStatusRead,
    ExecutionPauseRequest,
    ExecutionPlanGenerateRequest,
    ExecutionResumeRequest,
    ExecutionTraceResponse,
    PlanApproveRequest,
    RecommendationDecisionRequest,
    ResearchExecutionPlanRead,
    ResearchFindingListResponse,
    ResearchFindingRead,
    ResearchObjectiveRead,
    ResearchObjectiveUpsertRequest,
    ResearchRecommendationListResponse,
    ResearchRecommendationRead,
)
from app.autonomous_research.workspace import AutonomousWorkspaceService
from app.core.config import get_settings
from app.models.agent_research import ResearchDepth, ResearchExecutionStatus
from app.models.autonomous_research import (
    ApprovalStatus,
    ApprovalType,
    AutonomousProjectStatus,
    AutonomousRecommendationPriority,
    EvidenceClassification,
    FindingCategory,
    RecommendationApprovalStatus,
)

router = APIRouter(
    prefix="/autonomous-research",
    tags=["Autonomous Research Governance & Workspace"],
)


def _gov(research_manager: ResearchManagerDep) -> ApprovalGovernanceService:
    return ApprovalGovernanceService(
        settings=get_settings(),
        session_factory=research_manager.session_factory,
        research_manager=research_manager,
    )


def _ws(research_manager: ResearchManagerDep) -> AutonomousWorkspaceService:
    return AutonomousWorkspaceService(
        settings=get_settings(),
        session_factory=research_manager.session_factory,
        research_manager=research_manager,
    )


def _to_approval_read(row) -> ApprovalRead:
    return ApprovalRead(
        id=row.id,
        organization_id=row.organization_id,
        autonomous_project_id=row.autonomous_project_id,
        execution_id=row.execution_id,
        approval_type=ApprovalType(row.approval_type),
        subject_type=row.subject_type,
        subject_id=row.subject_id,
        status=ApprovalStatus(row.status),
        version=row.version,
        requested_by_id=row.requested_by_id,
        decided_by_id=row.decided_by_id,
        summary=row.summary,
        details_json=sanitize_approval_payload(dict(row.details_json or {})),
        decision_reason=row.decision_reason,
        decision_history=sanitize_approval_payload(list(row.decision_history or [])),
        expires_at=row.expires_at,
        decided_at=row.decided_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _to_exec_summary(ex) -> AutonomousExecutionSummaryRead:
    return AutonomousExecutionSummaryRead(
        id=ex.id,
        organization_id=ex.organization_id,
        autonomous_project_id=ex.autonomous_project_id,
        objective_id=ex.objective_id,
        execution_plan_id=ex.execution_plan_id,
        objective=ex.objective,
        research_depth=ResearchDepth(ex.research_depth),
        target_countries=list(ex.target_countries or []),
        status=ResearchExecutionStatus(ex.status),
        current_node=ex.current_node,
        progress_percent=ex.progress_percent,
        workflow_version=ex.workflow_version,
        selected_agents=list(ex.selected_agents or []),
        iterations_used=ex.iterations_used,
        collection_tasks_used=ex.collection_tasks_used,
        retries_used=ex.retries_used,
        total_tokens=ex.total_tokens,
        estimated_cost_usd=ex.estimated_cost_usd,
        max_duration_seconds=ex.max_duration_seconds,
        max_iterations=ex.max_iterations,
        max_collection_tasks=ex.max_collection_tasks,
        max_retries=ex.max_retries,
        max_tokens=ex.max_tokens,
        max_cost_usd=ex.max_cost_usd,
        verified_observations_count=ex.verified_observations_count,
        paused_at=ex.paused_at,
        pause_reason=ex.pause_reason,
        error_summary=ex.error_summary,
        started_at=ex.started_at,
        completed_at=ex.completed_at,
        cancelled_at=ex.cancelled_at,
        created_at=ex.created_at,
        updated_at=ex.updated_at,
    )


def _to_project_detail(bundle: dict) -> AutonomousProjectDetailRead:
    p = bundle["project"]
    return AutonomousProjectDetailRead(
        id=p.id,
        organization_id=p.organization_id,
        legacy_project_id=p.legacy_project_id,
        created_by_id=p.created_by_id,
        name=p.name,
        slug=p.slug,
        description=p.description,
        status=AutonomousProjectStatus(p.status),
        target_markets=list(p.target_markets or []),
        competitor_scope=list(p.competitor_scope or []),
        product_categories=list(p.product_categories or []),
        require_plan_approval=p.require_plan_approval,
        require_action_approval=p.require_action_approval,
        default_budget_json=dict(p.default_budget_json or {}),
        archived_at=p.archived_at,
        created_at=p.created_at,
        updated_at=p.updated_at,
        active_objective=(
            ResearchObjectiveRead.model_validate(bundle["active_objective"])
            if bundle.get("active_objective") is not None
            else None
        ),
        objectives=[
            ResearchObjectiveRead.model_validate(o) for o in bundle.get("objectives") or []
        ],
        plans=[ResearchExecutionPlanRead.model_validate(pl) for pl in bundle.get("plans") or []],
        executions=[_to_exec_summary(ex) for ex in bundle.get("executions") or []],
        pending_approvals_count=int(bundle.get("pending_approvals_count") or 0),
    )


def _to_finding_read(row) -> ResearchFindingRead:
    return ResearchFindingRead(
        id=row.id,
        organization_id=row.organization_id,
        execution_id=row.execution_id,
        agent_name=row.agent_name,
        finding_category=FindingCategory(row.finding_category),
        classification=EvidenceClassification(row.classification),
        title=row.title,
        claim_text=row.claim_text,
        structured_payload=dict(row.structured_payload or {}),
        market_code=row.market_code,
        currency_code=row.currency_code,
        confidence_score=row.confidence_score,
        confidence_breakdown=dict(row.confidence_breakdown or {}),
        freshness_status=row.freshness_status,
        qa_status=row.qa_status,
        qa_notes=row.qa_notes,
        contradicts_finding_id=row.contradicts_finding_id,
        dedup_fingerprint=row.dedup_fingerprint,
        evidence_links=[EvidenceLinkRead.model_validate(e) for e in row.evidence_links or []],
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _to_rec_read(row) -> ResearchRecommendationRead:
    return ResearchRecommendationRead(
        id=row.id,
        organization_id=row.organization_id,
        execution_id=row.execution_id,
        simulation_run_id=row.simulation_run_id,
        forecast_run_id=row.forecast_run_id,
        title=row.title,
        action_summary=row.action_summary,
        rationale=row.rationale,
        priority=AutonomousRecommendationPriority(row.priority),
        expected_tradeoffs=list(row.expected_tradeoffs or []),
        risks=list(row.risks or []),
        assumptions_json=dict(row.assumptions_json or {}),
        supporting_finding_ids=list(row.supporting_finding_ids or []),
        confidence_score=row.confidence_score,
        qa_status=row.qa_status,
        approval_status=RecommendationApprovalStatus(row.approval_status),
        applied_at=row.applied_at,
        applied_result_json=row.applied_result_json,
        evidence_links=[EvidenceLinkRead.model_validate(e) for e in row.evidence_links or []],
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


# ----------------------------------------------------------------------
# Dashboard & Projects / Objectives / Plans / Executions
# ----------------------------------------------------------------------


@router.get(
    "/dashboard",
    response_model=AutonomousDashboardSummaryRead,
    summary="Retrieve autonomous research dashboard telemetry, bounds, & evidence stats",
)
async def get_dashboard_summary(
    current_user: CurrentUser,
    session: DbSession,
    research_manager: ResearchManagerDep,
    organization_id: UUID | None = Query(default=None),
) -> AutonomousDashboardSummaryRead:
    """Return real persisted metrics, server budget bounds, and agent registry metadata."""
    return await _ws(research_manager).get_dashboard_summary(
        session, current_user, organization_id=organization_id
    )


@router.post(
    "/projects",
    response_model=AutonomousProjectDetailRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create an autonomous research project and initial objective",
)
async def create_autonomous_project(
    payload: AutonomousProjectCreateRequest,
    current_user: CurrentUser,
    session: DbSession,
    research_manager: ResearchManagerDep,
) -> AutonomousProjectDetailRead:
    proj, _ = await _ws(research_manager).create_project(session, current_user, payload)
    bundle = await _ws(research_manager).get_project_detail(session, current_user, proj.id)
    return _to_project_detail(bundle)


@router.get(
    "/projects",
    response_model=AutonomousProjectListResponse,
    summary="List organization autonomous research projects",
)
async def list_autonomous_projects(
    current_user: CurrentUser,
    session: DbSession,
    research_manager: ResearchManagerDep,
    organization_id: UUID | None = Query(default=None),
    project_status: AutonomousProjectStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> AutonomousProjectListResponse:
    rows, total = await _ws(research_manager).list_projects(
        session,
        current_user,
        organization_id=organization_id,
        status=project_status,
        limit=limit,
        offset=offset,
    )
    return AutonomousProjectListResponse(
        items=[AutonomousProjectRead.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/projects/{project_id}",
    response_model=AutonomousProjectDetailRead,
    summary="Retrieve autonomous project details, objectives, plans, & executions",
)
async def get_autonomous_project(
    project_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    research_manager: ResearchManagerDep,
) -> AutonomousProjectDetailRead:
    bundle = await _ws(research_manager).get_project_detail(session, current_user, project_id)
    return _to_project_detail(bundle)


@router.patch(
    "/projects/{project_id}",
    response_model=AutonomousProjectRead,
    summary="Update autonomous project settings, scope, or default budgets",
)
async def update_autonomous_project(
    project_id: UUID,
    payload: AutonomousProjectUpdateRequest,
    current_user: CurrentUser,
    session: DbSession,
    research_manager: ResearchManagerDep,
) -> AutonomousProjectRead:
    row = await _ws(research_manager).update_project(session, current_user, project_id, payload)
    return AutonomousProjectRead.model_validate(row)


@router.post(
    "/projects/{project_id}/archive",
    response_model=AutonomousProjectRead,
    summary="Archive an autonomous research project",
)
async def archive_autonomous_project(
    project_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    research_manager: ResearchManagerDep,
) -> AutonomousProjectRead:
    row = await _ws(research_manager).archive_project(session, current_user, project_id)
    return AutonomousProjectRead.model_validate(row)


@router.patch(
    "/projects/{project_id}/objective",
    response_model=ResearchObjectiveRead,
    summary="Create a new versioned research objective on a project",
)
async def upsert_project_objective(
    project_id: UUID,
    payload: ResearchObjectiveUpsertRequest,
    current_user: CurrentUser,
    session: DbSession,
    research_manager: ResearchManagerDep,
) -> ResearchObjectiveRead:
    row = await _ws(research_manager).upsert_objective(session, current_user, project_id, payload)
    return ResearchObjectiveRead.model_validate(row)


@router.post(
    "/projects/{project_id}/plans",
    response_model=ResearchExecutionPlanRead,
    status_code=status.HTTP_201_CREATED,
    summary="Preview & persist a structured Agent-1 execution plan",
)
async def generate_execution_plan(
    project_id: UUID,
    payload: ExecutionPlanGenerateRequest,
    current_user: CurrentUser,
    session: DbSession,
    research_manager: ResearchManagerDep,
) -> ResearchExecutionPlanRead:
    row = await _ws(research_manager).generate_execution_plan(
        session, current_user, project_id, payload
    )
    return ResearchExecutionPlanRead.model_validate(row)


@router.post(
    "/plans/{plan_id}/approve",
    response_model=ResearchExecutionPlanRead,
    summary="Approve a draft execution plan and resolve linked pending approval gates",
)
async def approve_execution_plan(
    plan_id: UUID,
    payload: PlanApproveRequest,
    current_user: CurrentUser,
    session: DbSession,
    research_manager: ResearchManagerDep,
) -> ResearchExecutionPlanRead:
    row = await _ws(research_manager).approve_plan(
        session, current_user, plan_id, reason=payload.reason
    )
    return ResearchExecutionPlanRead.model_validate(row)


@router.post(
    "/projects/{project_id}/executions",
    response_model=AutonomousExecutionSummaryRead,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Launch an autonomous research execution within server budget limits",
)
async def start_autonomous_execution(
    project_id: UUID,
    payload: AutonomousExecutionStartRequest,
    current_user: CurrentUser,
    session: DbSession,
    research_manager: ResearchManagerDep,
) -> AutonomousExecutionSummaryRead:
    row = await _ws(research_manager).start_execution(session, current_user, project_id, payload)
    return _to_exec_summary(row)


@router.get(
    "/executions",
    response_model=AutonomousExecutionListResponse,
    summary="List organization autonomous research executions",
)
async def list_autonomous_executions(
    current_user: CurrentUser,
    session: DbSession,
    research_manager: ResearchManagerDep,
    organization_id: UUID | None = Query(default=None),
    project_id: UUID | None = Query(default=None),
    exec_status: ResearchExecutionStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> AutonomousExecutionListResponse:
    rows, total = await _ws(research_manager).list_executions(
        session,
        current_user,
        organization_id=organization_id,
        project_id=project_id,
        status=exec_status,
        limit=limit,
        offset=offset,
    )
    return AutonomousExecutionListResponse(
        items=[_to_exec_summary(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/executions/{execution_id}",
    response_model=AutonomousExecutionDetailRead,
    summary="Retrieve autonomous execution detail, plan, budget usage, & artifact counts",
)
async def get_autonomous_execution_detail(
    execution_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    research_manager: ResearchManagerDep,
) -> AutonomousExecutionDetailRead:
    bundle = await _ws(research_manager).get_execution_detail(session, current_user, execution_id)
    summary = _to_exec_summary(bundle["execution"])
    return AutonomousExecutionDetailRead(
        **summary.model_dump(),
        plan=(
            ResearchExecutionPlanRead.model_validate(bundle["plan"])
            if bundle.get("plan") is not None
            else None
        ),
        findings_count=int(bundle["findings_count"]),
        evidence_links_count=int(bundle["evidence_links_count"]),
        recommendations_count=int(bundle["recommendations_count"]),
        pending_approvals_count=int(bundle["pending_approvals_count"]),
        report_id=bundle.get("report_id"),
    )


@router.get(
    "/executions/{execution_id}/trace",
    response_model=ExecutionTraceResponse,
    summary="Retrieve per-agent run telemetry & sanitized execution audit event log",
)
async def get_execution_trace(
    execution_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    research_manager: ResearchManagerDep,
) -> ExecutionTraceResponse:
    ex, runs, events = await _ws(research_manager).get_execution_trace(
        session, current_user, execution_id
    )
    return ExecutionTraceResponse(
        execution_id=ex.id,
        organization_id=ex.organization_id,
        status=ResearchExecutionStatus(ex.status),
        current_node=ex.current_node,
        progress_percent=ex.progress_percent,
        selected_agents=list(ex.selected_agents or []),
        agent_runs=[AgentRunRead.model_validate(r) for r in runs],
        audit_events=[AuditEventRead.model_validate(ev) for ev in events],
    )


@router.get(
    "/executions/{execution_id}/findings",
    response_model=ResearchFindingListResponse,
    summary="List filterable 4-class findings with linked evidence provenance",
)
async def list_execution_findings(
    execution_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    research_manager: ResearchManagerDep,
    classification: EvidenceClassification | None = Query(default=None),
    category: FindingCategory | None = Query(default=None),
    qa_status: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> ResearchFindingListResponse:
    rows, total = await _ws(research_manager).list_execution_findings(
        session,
        current_user,
        execution_id,
        classification=classification,
        category=category.value if category else None,
        qa_status=qa_status,
        limit=limit,
        offset=offset,
    )
    return ResearchFindingListResponse(
        items=[_to_finding_read(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/executions/{execution_id}/evidence",
    response_model=EvidenceLinkListResponse,
    summary="List source provenance links attached to an execution",
)
async def list_execution_evidence(
    execution_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    research_manager: ResearchManagerDep,
    source_type: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> EvidenceLinkListResponse:
    rows, total = await _ws(research_manager).list_execution_evidence(
        session,
        current_user,
        execution_id,
        source_type=source_type,
        limit=limit,
        offset=offset,
    )
    return EvidenceLinkListResponse(
        items=[EvidenceLinkRead.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/executions/{execution_id}/recommendations",
    response_model=ResearchRecommendationListResponse,
    summary="List strategic recommendations produced by an execution",
)
async def list_execution_recommendations(
    execution_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    research_manager: ResearchManagerDep,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> ResearchRecommendationListResponse:
    rows, total = await _ws(research_manager).list_recommendations(
        session, current_user, execution_id=execution_id, limit=limit, offset=offset
    )
    return ResearchRecommendationListResponse(
        items=[_to_rec_read(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/recommendations",
    response_model=ResearchRecommendationListResponse,
    summary="List strategic recommendations across organization executions",
)
async def list_organization_recommendations(
    current_user: CurrentUser,
    session: DbSession,
    research_manager: ResearchManagerDep,
    organization_id: UUID | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> ResearchRecommendationListResponse:
    rows, total = await _ws(research_manager).list_recommendations(
        session, current_user, organization_id=organization_id, limit=limit, offset=offset
    )
    return ResearchRecommendationListResponse(
        items=[_to_rec_read(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/recommendations/{recommendation_id}/decision",
    response_model=ResearchRecommendationRead,
    summary="Approve or reject a strategic recommendation (respects active HITL gates)",
)
async def decide_recommendation(
    recommendation_id: UUID,
    payload: RecommendationDecisionRequest,
    current_user: CurrentUser,
    session: DbSession,
    research_manager: ResearchManagerDep,
) -> ResearchRecommendationRead:
    row = await _ws(research_manager).decide_recommendation(
        session,
        current_user,
        recommendation_id=recommendation_id,
        decision=payload.decision,
        reason=payload.reason,
    )
    return _to_rec_read(row)


@router.post(
    "/executions/{execution_id}/report",
    response_model=AutonomousReportRead,
    status_code=status.HTTP_201_CREATED,
    summary="Consolidate or retrieve persisted autonomous decision report",
)
async def create_execution_report(
    execution_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    research_manager: ResearchManagerDep,
) -> AutonomousReportRead:
    row = await _ws(research_manager).create_or_get_report(session, current_user, execution_id)
    return AutonomousReportRead.model_validate(row)


@router.get(
    "/reports",
    response_model=AutonomousReportListResponse,
    summary="List persisted autonomous research reports",
)
async def list_autonomous_reports(
    current_user: CurrentUser,
    session: DbSession,
    research_manager: ResearchManagerDep,
    organization_id: UUID | None = Query(default=None),
    project_id: UUID | None = Query(default=None),
    execution_id: UUID | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> AutonomousReportListResponse:
    rows, total = await _ws(research_manager).list_reports(
        session,
        current_user,
        organization_id=organization_id,
        project_id=project_id,
        execution_id=execution_id,
        limit=limit,
        offset=offset,
    )
    return AutonomousReportListResponse(
        items=[AutonomousReportRead.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/reports/{report_id}",
    response_model=AutonomousReportRead,
    summary="Retrieve one autonomous research report",
)
async def get_autonomous_report(
    report_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    research_manager: ResearchManagerDep,
) -> AutonomousReportRead:
    row = await _ws(research_manager).get_report_detail(session, current_user, report_id)
    return AutonomousReportRead.model_validate(row)


@router.get(
    "/reports/{report_id}/export",
    summary="Export an autonomous research report as JSON or ReportLab PDF",
)
async def export_autonomous_report(
    report_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    research_manager: ResearchManagerDep,
    export_format: str = Query(default="json", alias="format"),
) -> Response:
    payload, media_type, filename = await _ws(research_manager).export_report(
        session, current_user, report_id=report_id, export_format=export_format
    )
    return Response(
        content=payload,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ----------------------------------------------------------------------
# Stage 5 HITL Approvals & Execution Control (Preserved)
# ----------------------------------------------------------------------


@router.post(
    "/approvals",
    response_model=ApprovalRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create an idempotent HITL approval request",
)
async def create_approval_request(
    payload: ApprovalCreateRequest,
    current_user: CurrentUser,
    session: DbSession,
    research_manager: ResearchManagerDep,
) -> ApprovalRead:
    """Create or return an active pending approval gate with validated same-org evidence."""
    row = await _gov(research_manager).request_approval_api(session, current_user, payload)
    return _to_approval_read(row)


@router.get(
    "/approvals",
    response_model=ApprovalListResponse,
    summary="List organization HITL approval requests",
)
async def list_approvals(
    current_user: CurrentUser,
    session: DbSession,
    research_manager: ResearchManagerDep,
    organization_id: UUID | None = Query(default=None),
    project_id: UUID | None = Query(default=None),
    execution_id: UUID | None = Query(default=None),
    approval_type: ApprovalType | None = Query(default=None),
    approval_status: ApprovalStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> ApprovalListResponse:
    """List approval requests scoped strictly to the caller's organizations."""
    rows, total = await _gov(research_manager).list_approvals(
        session,
        current_user,
        organization_id=organization_id,
        project_id=project_id,
        execution_id=execution_id,
        approval_type=approval_type,
        status=approval_status,
        limit=limit,
        offset=offset,
    )
    return ApprovalListResponse(
        items=[_to_approval_read(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/approvals/{approval_id}",
    response_model=ApprovalRead,
    summary="Retrieve a single HITL approval request",
)
async def get_approval(
    approval_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    research_manager: ResearchManagerDep,
) -> ApprovalRead:
    """Return one tenant-scoped approval request with automatic overdue expiry check."""
    row = await _gov(research_manager).get_approval(session, current_user, approval_id)
    return _to_approval_read(row)


@router.get(
    "/approvals/{approval_id}/history",
    response_model=ApprovalHistoryResponse,
    summary="Retrieve immutable approval decision history and audit events",
)
async def get_approval_history(
    approval_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    research_manager: ResearchManagerDep,
) -> ApprovalHistoryResponse:
    """Return immutable transition history and linked governance audit events cleanly."""
    approval, events = await _gov(research_manager).get_approval_history(
        session, current_user, approval_id
    )
    return ApprovalHistoryResponse(
        approval_id=approval.id,
        organization_id=approval.organization_id,
        execution_id=approval.execution_id,
        approval_type=ApprovalType(approval.approval_type),
        status=ApprovalStatus(approval.status),
        version=approval.version,
        decision_history=sanitize_approval_payload(list(approval.decision_history or [])),
        audit_events=[
            AuditEventRead(
                id=ev.id,
                organization_id=ev.organization_id,
                execution_id=ev.execution_id,
                agent_run_id=ev.agent_run_id,
                agent_name=ev.agent_name,
                event_type=ev.event_type,
                message=ev.message,
                details=sanitize_approval_payload(ev.details) if ev.details else None,
                created_at=ev.created_at,
            )
            for ev in events
        ],
    )


@router.post(
    "/approvals/{approval_id}/decide",
    response_model=ApprovalRead,
    summary="Submit human approval or rejection decision",
)
async def decide_approval(
    approval_id: UUID,
    payload: ApprovalDecisionRequest,
    current_user: CurrentUser,
    session: DbSession,
    research_manager: ResearchManagerDep,
) -> ApprovalRead:
    """Atomically approve or reject a pending request, enforcing RBAC and SoD policy."""
    row = await _gov(research_manager).decide_approval(
        session,
        current_user,
        approval_id=approval_id,
        decision=ApprovalStatus(payload.decision),
        reason=payload.reason,
        expected_version=payload.expected_version,
        auto_resume=payload.auto_resume,
    )
    return _to_approval_read(row)


@router.post(
    "/approvals/{approval_id}/approve",
    response_model=ApprovalRead,
    summary="Approve a pending HITL request",
)
async def approve_request(
    approval_id: UUID,
    payload: ApprovalActionRequest,
    current_user: CurrentUser,
    session: DbSession,
    research_manager: ResearchManagerDep,
) -> ApprovalRead:
    """Approve a pending request and optionally trigger safe checkpoint resumption."""
    row = await _gov(research_manager).decide_approval(
        session,
        current_user,
        approval_id=approval_id,
        decision=ApprovalStatus.APPROVED,
        reason=payload.reason,
        expected_version=payload.expected_version,
        auto_resume=payload.auto_resume,
    )
    return _to_approval_read(row)


@router.post(
    "/approvals/{approval_id}/reject",
    response_model=ApprovalRead,
    summary="Reject a pending HITL request",
)
async def reject_request(
    approval_id: UUID,
    payload: ApprovalActionRequest,
    current_user: CurrentUser,
    session: DbSession,
    research_manager: ResearchManagerDep,
) -> ApprovalRead:
    """Reject a pending request and safely terminate or redirect the paused execution."""
    row = await _gov(research_manager).decide_approval(
        session,
        current_user,
        approval_id=approval_id,
        decision=ApprovalStatus.REJECTED,
        reason=payload.reason,
        expected_version=payload.expected_version,
        auto_resume=payload.auto_resume,
    )
    return _to_approval_read(row)


@router.post(
    "/approvals/{approval_id}/cancel",
    response_model=ApprovalRead,
    summary="Cancel a pending HITL approval request",
)
async def cancel_approval(
    approval_id: UUID,
    payload: ApprovalCancelRequest,
    current_user: CurrentUser,
    session: DbSession,
    research_manager: ResearchManagerDep,
) -> ApprovalRead:
    """Cancel a pending approval request cleanly (409 if already decided or expired)."""
    row = await _gov(research_manager).cancel_approval(
        session,
        current_user,
        approval_id=approval_id,
        reason=payload.reason,
        expected_version=payload.expected_version,
    )
    return _to_approval_read(row)


@router.get(
    "/executions/{execution_id}/status",
    response_model=ExecutionGovernanceStatusRead,
    summary="Retrieve execution pause/resume & approval gate status",
)
async def get_execution_governance_status(
    execution_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    research_manager: ResearchManagerDep,
) -> ExecutionGovernanceStatusRead:
    """Return safe, redacted execution governance status without raw internal graph state."""
    bundle = await _gov(research_manager).get_execution_governance_status(
        session, current_user, execution_id
    )
    ex = bundle["execution"]
    ckpt = bundle["checkpoint"]
    pending = [_to_approval_read(a) for a in bundle["pending_approvals"]]
    latest = _to_approval_read(bundle["latest_approval"]) if bundle["latest_approval"] else None

    pausable = {
        ResearchExecutionStatus.PENDING.value,
        ResearchExecutionStatus.QUEUED.value,
        ResearchExecutionStatus.RUNNING.value,
    }
    resumable_statuses = {
        ResearchExecutionStatus.PAUSED.value,
        ResearchExecutionStatus.FAILED.value,
        ResearchExecutionStatus.CANCELLED.value,
        ResearchExecutionStatus.PARTIALLY_COMPLETED.value,
    }
    cancellable = pausable | {
        ResearchExecutionStatus.PAUSED.value,
        ResearchExecutionStatus.AWAITING_APPROVAL.value,
    }
    can_resume = (ex.status in resumable_statuses) or (
        ex.status == ResearchExecutionStatus.AWAITING_APPROVAL.value
        and not pending
        and latest is not None
        and latest.status == ApprovalStatus.APPROVED
    )
    return ExecutionGovernanceStatusRead(
        execution_id=ex.id,
        organization_id=ex.organization_id,
        autonomous_project_id=ex.autonomous_project_id,
        execution_plan_id=ex.execution_plan_id,
        workflow_version=ex.workflow_version,
        status=ResearchExecutionStatus(ex.status),
        current_node=ex.current_node,
        progress_percent=ex.progress_percent,
        paused_at=ex.paused_at,
        pause_reason=ex.pause_reason,
        error_summary=ex.error_summary,
        selected_agents=list(ex.selected_agents or []),
        has_checkpoint=bool(ckpt.get("has_checkpoint")),
        checkpoint_step=ckpt.get("step"),
        completed_agents=list(ckpt.get("completed_agents") or []),
        node_statuses=dict(ckpt.get("node_statuses") or {}),
        pending_gate_node=bundle["pending_gate_node"],
        pending_approvals=pending,
        latest_approval=latest,
        can_pause=ex.status in pausable,
        can_resume=can_resume,
        can_cancel=ex.status in cancellable,
        started_at=ex.started_at,
        completed_at=ex.completed_at,
        cancelled_at=ex.cancelled_at,
        created_at=ex.created_at,
        updated_at=ex.updated_at,
    )


@router.post(
    "/executions/{execution_id}/pause",
    response_model=ExecutionGovernanceStatusRead,
    summary="Manually pause an autonomous research execution",
)
async def pause_execution(
    execution_id: UUID,
    payload: ExecutionPauseRequest,
    current_user: CurrentUser,
    session: DbSession,
    research_manager: ResearchManagerDep,
) -> ExecutionGovernanceStatusRead:
    """Pause an active pending/queued/running execution cleanly at the next safe node boundary."""
    await _gov(research_manager).pause_execution(
        session,
        current_user,
        execution_id=execution_id,
        reason=payload.reason,
    )
    return await get_execution_governance_status(
        execution_id, current_user, session, research_manager
    )


@router.post(
    "/executions/{execution_id}/resume",
    response_model=ExecutionGovernanceStatusRead,
    summary="Safely resume a paused or approved execution from checkpoint",
)
async def resume_execution(
    execution_id: UUID,
    payload: ExecutionResumeRequest,
    current_user: CurrentUser,
    session: DbSession,
    research_manager: ResearchManagerDep,
) -> ExecutionGovernanceStatusRead:
    """Verify non-pending, non-expired, unconsumed approval and resume from checkpoint."""
    await _gov(research_manager).resume_execution_safe(
        session,
        current_user,
        execution_id=execution_id,
        approval_id=payload.approval_id,
        reason=payload.reason,
    )
    return await get_execution_governance_status(
        execution_id, current_user, session, research_manager
    )


@router.post(
    "/executions/{execution_id}/cancel",
    response_model=ExecutionGovernanceStatusRead,
    summary="Cancel an execution and all attached pending approvals",
)
async def cancel_execution(
    execution_id: UUID,
    payload: ExecutionCancelRequest,
    current_user: CurrentUser,
    session: DbSession,
    research_manager: ResearchManagerDep,
) -> ExecutionGovernanceStatusRead:
    """Cancel an active, paused, or awaiting_approval execution and its pending approvals."""
    await _gov(research_manager).cancel_execution(
        session,
        current_user,
        execution_id=execution_id,
        reason=payload.reason,
    )
    return await get_execution_governance_status(
        execution_id, current_user, session, research_manager
    )
