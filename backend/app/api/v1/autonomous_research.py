"""Versioned Phase 10 Stage 5 HITL approval governance and execution control endpoints."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Query, status

from app.api.deps import CurrentUser, DbSession, ResearchManagerDep
from app.autonomous_research.approvals import ApprovalGovernanceService, sanitize_approval_payload
from app.autonomous_research.schemas import (
    ApprovalActionRequest,
    ApprovalCancelRequest,
    ApprovalCreateRequest,
    ApprovalDecisionRequest,
    ApprovalHistoryResponse,
    ApprovalListResponse,
    ApprovalRead,
    AuditEventRead,
    ExecutionCancelRequest,
    ExecutionGovernanceStatusRead,
    ExecutionPauseRequest,
    ExecutionResumeRequest,
)
from app.core.config import get_settings
from app.models.agent_research import ResearchExecutionStatus
from app.models.autonomous_research import ApprovalStatus, ApprovalType

router = APIRouter(
    prefix="/autonomous-research",
    tags=["Autonomous Research Governance"],
)


def _gov(research_manager: ResearchManagerDep) -> ApprovalGovernanceService:
    return ApprovalGovernanceService(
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
