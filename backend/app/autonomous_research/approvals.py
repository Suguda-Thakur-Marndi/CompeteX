"""Human-in-the-Loop approval governance, RBAC, anti-replay, audit events & expiration."""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any
from uuid import UUID

from sqlalchemy import desc, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agents.llm.provider import _sanitize_error_message
from app.autonomous_research.exceptions import EvidenceValidationError
from app.autonomous_research.schemas import ApprovalCreateRequest, EvidenceRefInput
from app.core.config import Settings
from app.core.exceptions import AuthorizationError, ConflictError, NotFoundError
from app.models.agent_research import (
    AgentExecutionEvent,
    ResearchExecution,
    ResearchExecutionStatus,
)
from app.models.autonomous_research import (
    ApprovalStatus,
    ApprovalType,
    AutonomousResearchProject,
    PlanApprovalStatus,
    RecommendationApprovalStatus,
    ResearchApproval,
    ResearchEvidenceLink,
    ResearchExecutionPlan,
    ResearchFinding,
    ResearchRecommendation,
    apply_approval_transition,
)
from app.models.collection_job import CollectionJob
from app.models.competitor import Competitor
from app.models.connector import ReviewObservation
from app.models.forecasting import ForecastRun
from app.models.membership import OrganizationMembership, OrganizationRole
from app.models.monitoring import (
    AlertSeverity,
    NotificationChannel,
    NotificationDelivery,
    NotificationDeliveryStatus,
    NotificationPreference,
)
from app.models.price_observation import PriceObservation
from app.models.product import Product
from app.models.simulation import SimulationRun
from app.models.user import User
from app.services.common import require_organization_membership

if TYPE_CHECKING:
    from app.jobs.research_manager import ResearchExecutionManager

logger = logging.getLogger(__name__)

WRITE_ROLES = {OrganizationRole.OWNER, OrganizationRole.ADMIN, OrganizationRole.MEMBER}

RESEARCH_PAUSE_KEY_PREFIX = "competex:research_pause:"

EVENT_APPROVAL_REQUESTED = "approval_requested"
EVENT_EXECUTION_PAUSED = "execution_paused"
EVENT_APPROVAL_APPROVED = "approval_approved"
EVENT_APPROVAL_REJECTED = "approval_rejected"
EVENT_APPROVAL_EXPIRED = "approval_expired"
EVENT_APPROVAL_CANCELLED = "approval_cancelled"
EVENT_EXECUTION_RESUMED = "execution_resumed"
EVENT_EXECUTION_CANCELLED = "execution_cancelled"
EVENT_RESUME_FAILURE = "resume_failure"

APPROVAL_AUDIT_EVENT_TYPES: frozenset[str] = frozenset(
    {
        EVENT_APPROVAL_REQUESTED,
        EVENT_EXECUTION_PAUSED,
        EVENT_APPROVAL_APPROVED,
        EVENT_APPROVAL_REJECTED,
        EVENT_APPROVAL_EXPIRED,
        EVENT_APPROVAL_CANCELLED,
        EVENT_EXECUTION_RESUMED,
        EVENT_EXECUTION_CANCELLED,
        EVENT_RESUME_FAILURE,
    }
)

SAFE_REDIRECT_REJECT_TYPES: frozenset[str] = frozenset(
    {
        ApprovalType.SCOPE_CHANGE.value,
        ApprovalType.CONSEQUENTIAL_ACTION.value,
        ApprovalType.STRATEGIC_RECOMMENDATION.value,
    }
)

_NON_SECRET_TOKEN_COUNTER_KEYS: frozenset[str] = frozenset(
    {"max_tokens", "total_tokens", "prompt_tokens", "completion_tokens", "tokens_used"}
)

_SENSITIVE_KEY_TOKENS: tuple[str, ...] = (
    "password",
    "passwd",
    "secret",
    "api_key",
    "apikey",
    "token",
    "authorization",
    "credential",
    "private_key",
    "cookie",
    "auth_header",
)


def sanitize_approval_payload(value: Any, *, depth: int = 0) -> Any:
    """Recursively strip credentials, private keys, cookies, and tokens from approval data."""
    if depth > 6:
        return "[TRUNCATED]"
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, str):
        return _sanitize_error_message(value)[:2000]
    if isinstance(value, list):
        return [sanitize_approval_payload(item, depth=depth + 1) for item in value[:100]]
    if isinstance(value, dict):
        cleaned: dict[str, Any] = {}
        for k, v in value.items():
            key_str = str(k)
            lower_key = key_str.lower()
            if (lower_key not in _NON_SECRET_TOKEN_COUNTER_KEYS or isinstance(v, str)) and any(
                tok in lower_key for tok in _SENSITIVE_KEY_TOKENS
            ):
                cleaned[key_str] = "[REDACTED]"
            else:
                cleaned[key_str] = sanitize_approval_payload(v, depth=depth + 1)
        return cleaned
    return _sanitize_error_message(str(value))[:500]


def _ensure_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


async def _check_entity_org(
    session: AsyncSession,
    *,
    model_cls: type[Any],
    entity_id: UUID,
    organization_id: UUID,
    label: str,
) -> None:
    row = await session.get(model_cls, entity_id)
    if row is None:
        raise EvidenceValidationError(f"Referenced {label} '{entity_id}' does not exist.")
    row_org = getattr(row, "organization_id", None)
    if row_org is not None and row_org != organization_id:
        raise AuthorizationError(
            f"Cross-organization {label} reference is forbidden.",
            details={"entity_type": label, "entity_id": str(entity_id)},
        )


async def validate_same_org_references(
    session: AsyncSession,
    *,
    organization_id: UUID,
    autonomous_project_id: UUID | None = None,
    execution_id: UUID | None = None,
    subject_type: str | None = None,
    subject_id: UUID | None = None,
    evidence_refs: list[dict[str, Any] | EvidenceRefInput] | None = None,
) -> tuple[AutonomousResearchProject | None, ResearchExecution | None]:
    """Validate project, execution, subject, and evidence references share organization_id."""
    project: AutonomousResearchProject | None = None
    execution: ResearchExecution | None = None

    if autonomous_project_id is not None:
        project = await session.get(AutonomousResearchProject, autonomous_project_id)
        if project is None:
            raise NotFoundError("Autonomous research project not found.")
        if project.organization_id != organization_id:
            raise AuthorizationError("Cross-organization autonomous project reference forbidden.")

    if execution_id is not None:
        execution = await session.get(ResearchExecution, execution_id)
        if execution is None:
            raise NotFoundError("Research execution not found.")
        if execution.organization_id != organization_id:
            raise AuthorizationError("Cross-organization research execution reference forbidden.")
        if (
            autonomous_project_id is not None
            and execution.autonomous_project_id is not None
            and execution.autonomous_project_id != autonomous_project_id
        ):
            raise ConflictError(
                "Research execution belongs to a different autonomous research project."
            )

    subject_models: dict[str, type[Any]] = {
        "autonomous_research_project": AutonomousResearchProject,
        "research_execution": ResearchExecution,
        "research_execution_plan": ResearchExecutionPlan,
        "research_recommendation": ResearchRecommendation,
        "research_finding": ResearchFinding,
        "simulation_run": SimulationRun,
        "forecast_run": ForecastRun,
        "product": Product,
        "competitor": Competitor,
        "collection_job": CollectionJob,
    }
    if subject_type and subject_id is not None and subject_type in subject_models:
        await _check_entity_org(
            session,
            model_cls=subject_models[subject_type],
            entity_id=subject_id,
            organization_id=organization_id,
            label=subject_type,
        )

    ev_field_models: list[tuple[str, type[Any]]] = [
        ("finding_id", ResearchFinding),
        ("recommendation_id", ResearchRecommendation),
        ("evidence_link_id", ResearchEvidenceLink),
        ("execution_plan_id", ResearchExecutionPlan),
        ("simulation_run_id", SimulationRun),
        ("forecast_run_id", ForecastRun),
        ("product_id", Product),
        ("competitor_id", Competitor),
        ("collection_job_id", CollectionJob),
        ("price_observation_id", PriceObservation),
        ("review_observation_id", ReviewObservation),
    ]
    for item in evidence_refs or []:
        raw = item.model_dump() if isinstance(item, EvidenceRefInput) else dict(item)
        for field_name, model_cls in ev_field_models:
            val = raw.get(field_name)
            if not val:
                continue
            try:
                uid = UUID(str(val))
            except ValueError as exc:
                raise EvidenceValidationError(
                    f"Invalid UUID for evidence field '{field_name}'."
                ) from exc
            await _check_entity_org(
                session,
                model_cls=model_cls,
                entity_id=uid,
                organization_id=organization_id,
                label=field_name,
            )

    return project, execution


def is_separation_of_duties_required(
    *,
    settings: Settings,
    project: AutonomousResearchProject | None = None,
    approval: ResearchApproval | None = None,
) -> bool:
    """Resolve whether requester self-approval is prohibited by platform, project, or gate."""
    if settings.autonomous_approval_require_separation_of_duties:
        return True
    if project is not None and isinstance(project.default_budget_json, dict):
        cfg = project.default_budget_json
        if cfg.get("require_separation_of_duties") or cfg.get("separation_of_duties"):
            return True
    if approval is not None and isinstance(approval.details_json, dict):
        det = approval.details_json
        if det.get("require_separation_of_duties") or det.get("separation_of_duties"):
            return True
    return False


async def record_audit_event(
    session: AsyncSession,
    *,
    organization_id: UUID,
    execution_id: UUID | None,
    event_type: str,
    message: str,
    details: dict[str, Any] | None = None,
    agent_name: str = "Approval Governance",
) -> AgentExecutionEvent | None:
    """Persist a sanitized governance event cleanly onto AgentExecutionEvent."""
    if execution_id is None:
        return None
    clean_details = sanitize_approval_payload(details or {})
    clean_msg = _sanitize_error_message(message)[:2000]
    row = AgentExecutionEvent(
        organization_id=organization_id,
        execution_id=execution_id,
        agent_run_id=None,
        agent_name=agent_name[:64],
        event_type=event_type[:64],
        message=clean_msg,
        details=clean_details,
        created_at=datetime.now(UTC),
    )
    session.add(row)
    await session.flush()
    return row


class ApprovalGovernanceService:
    """Tenant-isolated Human-in-the-Loop approval lifecycle, RBAC & execution governance."""

    def __init__(
        self,
        *,
        settings: Settings,
        session_factory: async_sessionmaker[AsyncSession],
        research_manager: ResearchExecutionManager | None = None,
    ) -> None:
        self.settings = settings
        self.session_factory = session_factory
        self.research_manager = research_manager

    async def _publish_event(
        self,
        execution_id: UUID | None,
        event_type: str,
        payload: dict[str, Any],
    ) -> None:
        if execution_id is not None and self.research_manager is not None:
            await self.research_manager.publish_event(
                execution_id,
                {"type": event_type, "data": sanitize_approval_payload(payload)},
            )

    async def ensure_project_for_execution(
        self,
        session: AsyncSession,
        *,
        organization_id: UUID,
        execution: ResearchExecution | None,
        created_by_id: UUID | None,
    ) -> UUID:
        """Return explicit project ID or lazily create an org-scoped default workspace."""
        if execution is not None and execution.autonomous_project_id is not None:
            return execution.autonomous_project_id

        slug = "default-autonomous-workspace"
        stmt = select(AutonomousResearchProject).where(
            AutonomousResearchProject.organization_id == organization_id,
            AutonomousResearchProject.slug == slug,
        )
        existing = (await session.execute(stmt)).scalar_one_or_none()
        if existing is None:
            try:
                async with session.begin_nested():
                    existing = AutonomousResearchProject(
                        organization_id=organization_id,
                        created_by_id=created_by_id,
                        name="Default Autonomous Workspace",
                        slug=slug,
                        description="Auto-created project container for standalone executions.",
                        target_markets=(
                            list(execution.target_countries)
                            if execution and execution.target_countries
                            else ["US"]
                        ),
                    )
                    session.add(existing)
                    await session.flush()
            except IntegrityError:
                existing = (await session.execute(stmt)).scalar_one()

        if execution is not None and execution.autonomous_project_id is None:
            execution.autonomous_project_id = existing.id
            await session.flush()
        return existing.id

    async def create_approval_request(
        self,
        session: AsyncSession,
        *,
        organization_id: UUID,
        approval_type: ApprovalType,
        subject_type: str,
        subject_id: UUID,
        summary: str,
        requested_by_id: UUID | None = None,
        autonomous_project_id: UUID | None = None,
        execution_id: UUID | None = None,
        reason: str | None = None,
        details: dict[str, Any] | None = None,
        evidence_refs: list[dict[str, Any] | EvidenceRefInput] | None = None,
        ttl_hours: int | None = None,
        expires_at: datetime | None = None,
        pause_execution: bool = True,
        pause_node_name: str | None = None,
        require_separation_of_duties: bool | None = None,
    ) -> tuple[ResearchApproval, bool]:
        """Idempotently create a pending approval request, validate evidence, & pause execution."""
        now = datetime.now(UTC)
        project, execution = await validate_same_org_references(
            session,
            organization_id=organization_id,
            autonomous_project_id=autonomous_project_id,
            execution_id=execution_id,
            subject_type=subject_type,
            subject_id=subject_id,
            evidence_refs=evidence_refs,
        )
        proj_id = autonomous_project_id or await self.ensure_project_for_execution(
            session,
            organization_id=organization_id,
            execution=execution,
            created_by_id=requested_by_id or (execution.created_by_id if execution else None),
        )
        if project is None:
            project = await session.get(AutonomousResearchProject, proj_id)

        # Expire overdue duplicate candidates for this subject first cleanly
        overdue_stmt = (
            select(ResearchApproval)
            .where(
                ResearchApproval.organization_id == organization_id,
                ResearchApproval.approval_type == approval_type.value,
                ResearchApproval.subject_type == subject_type,
                ResearchApproval.subject_id == subject_id,
                ResearchApproval.status == ApprovalStatus.PENDING.value,
                ResearchApproval.expires_at <= now,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        for stale in (await session.execute(overdue_stmt)).scalars().all():
            await apply_approval_transition(
                session,
                organization_id=organization_id,
                approval_id=stale.id,
                target_status=ApprovalStatus.EXPIRED,
                actor_user_id=None,
                reason="Approval TTL elapsed prior to new request.",
                now=now,
            )
            await record_audit_event(
                session,
                organization_id=organization_id,
                execution_id=stale.execution_id,
                event_type=EVENT_APPROVAL_EXPIRED,
                message=f"Approval {stale.id} expired cleanly.",
                details={"approval_id": str(stale.id), "approval_type": stale.approval_type},
            )

        # Check active pending duplicate safely
        active_stmt = (
            select(ResearchApproval)
            .where(
                ResearchApproval.organization_id == organization_id,
                ResearchApproval.approval_type == approval_type.value,
                ResearchApproval.subject_type == subject_type,
                ResearchApproval.subject_id == subject_id,
                ResearchApproval.status == ApprovalStatus.PENDING.value,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        existing = (await session.execute(active_stmt)).scalar_one_or_none()
        if existing is not None:
            if execution is not None and pause_execution:
                await self._mark_execution_awaiting_approval(
                    session,
                    execution=execution,
                    approval=existing,
                    node_name=pause_node_name,
                    now=now,
                )
            return existing, False

        eff_expires = _ensure_utc(
            expires_at
            or (
                now
                + timedelta(
                    hours=int(ttl_hours or self.settings.autonomous_approval_default_ttl_hours)
                )
            )
        )
        if eff_expires <= now:
            eff_expires = now + timedelta(seconds=1)

        sanitized_ev = [
            sanitize_approval_payload(
                e.model_dump(exclude_none=True) if isinstance(e, EvidenceRefInput) else e
            )
            for e in (evidence_refs or [])
        ]
        det_payload = sanitize_approval_payload(dict(details or {}))
        det_payload.setdefault("evidence_references", sanitized_ev)
        if reason:
            det_payload["reason"] = _sanitize_error_message(reason)[:1000]
        if require_separation_of_duties is not None:
            det_payload["require_separation_of_duties"] = bool(require_separation_of_duties)

        clean_summary = _sanitize_error_message(summary.strip())[:500]
        initial_history = [
            {
                "from_status": None,
                "to_status": ApprovalStatus.PENDING.value,
                "actor_id": str(requested_by_id) if requested_by_id else None,
                "reason": _sanitize_error_message(reason)[:1000] if reason else clean_summary,
                "timestamp": now.isoformat(),
                "version": 1,
            }
        ]
        created_new = True
        try:
            async with session.begin_nested():
                approval = ResearchApproval(
                    organization_id=organization_id,
                    autonomous_project_id=proj_id,
                    execution_id=execution_id,
                    approval_type=approval_type.value,
                    subject_type=subject_type[:48],
                    subject_id=subject_id,
                    status=ApprovalStatus.PENDING.value,
                    version=1,
                    requested_by_id=requested_by_id,
                    summary=clean_summary,
                    details_json=det_payload,
                    decision_history=initial_history,
                    expires_at=eff_expires,
                )
                session.add(approval)
                await session.flush()
        except IntegrityError:
            approval = (await session.execute(active_stmt)).scalar_one()
            created_new = False

        if created_new:
            await record_audit_event(
                session,
                organization_id=organization_id,
                execution_id=execution_id,
                event_type=EVENT_APPROVAL_REQUESTED,
                message=f"Approval requested ({approval_type.value}): {clean_summary}",
                details={
                    "approval_id": str(approval.id),
                    "approval_type": approval.approval_type,
                    "subject_type": approval.subject_type,
                    "subject_id": str(approval.subject_id),
                    "expires_at": eff_expires.isoformat(),
                    "evidence_references": sanitized_ev,
                },
            )
            await self._publish_event(
                execution_id,
                EVENT_APPROVAL_REQUESTED,
                {
                    "approval_id": str(approval.id),
                    "approval_type": approval.approval_type,
                    "status": approval.status,
                },
            )

        if execution is not None and pause_execution:
            await self._mark_execution_awaiting_approval(
                session,
                execution=execution,
                approval=approval,
                node_name=pause_node_name,
                now=now,
            )

        return approval, created_new

    async def _mark_execution_awaiting_approval(
        self,
        session: AsyncSession,
        *,
        execution: ResearchExecution,
        approval: ResearchApproval,
        node_name: str | None,
        now: datetime,
    ) -> None:
        was_waiting = execution.status == ResearchExecutionStatus.AWAITING_APPROVAL.value
        execution.status = ResearchExecutionStatus.AWAITING_APPROVAL.value
        execution.paused_at = execution.paused_at or now
        execution.pause_reason = f"Awaiting {approval.approval_type} approval: {approval.summary}"[
            :200
        ]
        if node_name:
            execution.current_node = node_name[:64]

        if (
            approval.approval_type == ApprovalType.PLAN_SCOPE.value
            and execution.execution_plan_id is not None
        ):
            plan = await session.get(ResearchExecutionPlan, execution.execution_plan_id)
            if plan is not None and plan.approval_status != PlanApprovalStatus.APPROVED.value:
                plan.requires_human_approval = True
                plan.approval_status = PlanApprovalStatus.PENDING.value

        await session.flush()
        if not was_waiting:
            await record_audit_event(
                session,
                organization_id=execution.organization_id,
                execution_id=execution.id,
                event_type=EVENT_EXECUTION_PAUSED,
                message=f"Execution paused awaiting '{approval.approval_type}' approval.",
                details={
                    "approval_id": str(approval.id),
                    "approval_type": approval.approval_type,
                    "node_name": execution.current_node,
                },
            )
            await self._publish_event(
                execution.id,
                EVENT_EXECUTION_PAUSED,
                {
                    "execution_id": str(execution.id),
                    "status": execution.status,
                    "approval_id": str(approval.id),
                },
            )
            await self._dispatch_approval_inapp_notifications(
                session, execution=execution, approval=approval, now=now
            )

    async def _dispatch_approval_inapp_notifications(
        self,
        session: AsyncSession,
        *,
        execution: ResearchExecution,
        approval: ResearchApproval,
        now: datetime,
    ) -> None:
        """Reuse Phase 5 NotificationDelivery ledger to notify authorized reviewers in-app."""
        member_rows = (
            await session.execute(
                select(OrganizationMembership, User)
                .join(User, User.id == OrganizationMembership.user_id)
                .where(
                    OrganizationMembership.organization_id == execution.organization_id,
                    OrganizationMembership.role.in_(
                        [OrganizationRole.OWNER.value, OrganizationRole.ADMIN.value]
                    ),
                    User.is_active.is_(True),
                )
            )
        ).all()
        if not member_rows:
            return
        prefs_by_user = {
            row.user_id: row
            for row in (
                await session.execute(
                    select(NotificationPreference).where(
                        NotificationPreference.organization_id == execution.organization_id
                    )
                )
            )
            .scalars()
            .all()
        }
        for _, reviewer in member_rows:
            pref = prefs_by_user.get(reviewer.id)
            if pref is not None and not pref.in_app_enabled:
                continue
            session.add(
                NotificationDelivery(
                    organization_id=execution.organization_id,
                    user_id=reviewer.id,
                    alert_event_id=None,
                    channel=NotificationChannel.IN_APP.value,
                    recipient=reviewer.email,
                    title=f"Approval Required: {approval.approval_type}",
                    message=approval.summary[:500],
                    severity=AlertSeverity.HIGH.value,
                    is_read=False,
                    delivery_status=NotificationDeliveryStatus.DELIVERED.value,
                    attempt_count=1,
                    max_attempts=1,
                    delivered_at=now,
                )
            )
        await session.flush()

    async def request_approval_api(
        self,
        session: AsyncSession,
        user: User,
        payload: ApprovalCreateRequest,
    ) -> ResearchApproval:
        """API entry point validating org membership & WRITE_ROLES before requesting approval."""
        await require_organization_membership(
            session,
            organization_id=payload.organization_id,
            user_id=user.id,
            allowed_roles=WRITE_ROLES,
        )
        details = dict(payload.details or {})
        if payload.requested_action:
            details["requested_action"] = payload.requested_action
        approval, _ = await self.create_approval_request(
            session,
            organization_id=payload.organization_id,
            autonomous_project_id=payload.autonomous_project_id,
            execution_id=payload.execution_id,
            approval_type=payload.approval_type,
            subject_type=payload.subject_type,
            subject_id=payload.subject_id,
            summary=payload.summary,
            requested_by_id=user.id,
            reason=payload.reason,
            details=details,
            evidence_refs=list(payload.evidence_references),
            ttl_hours=payload.ttl_hours,
            expires_at=payload.expires_at,
            pause_execution=payload.pause_execution,
            require_separation_of_duties=payload.require_separation_of_duties,
        )
        await session.commit()
        await session.refresh(approval)
        return approval

    async def list_approvals(
        self,
        session: AsyncSession,
        user: User,
        *,
        organization_id: UUID | None = None,
        project_id: UUID | None = None,
        execution_id: UUID | None = None,
        approval_type: ApprovalType | None = None,
        status: ApprovalStatus | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[ResearchApproval], int]:
        """List approvals across authorized organizations with automatic lazy expiry."""
        org_ids = await self._resolve_user_org_ids(session, user, organization_id=organization_id)
        if not org_ids:
            return [], 0

        await self.expire_stale_for_organizations(session, organization_ids=org_ids)
        await session.commit()

        conditions = [ResearchApproval.organization_id.in_(org_ids)]
        if project_id is not None:
            conditions.append(ResearchApproval.autonomous_project_id == project_id)
        if execution_id is not None:
            conditions.append(ResearchApproval.execution_id == execution_id)
        if approval_type is not None:
            conditions.append(ResearchApproval.approval_type == approval_type.value)
        if status is not None:
            conditions.append(ResearchApproval.status == status.value)

        total = int(
            (
                await session.execute(select(func.count(ResearchApproval.id)).where(*conditions))
            ).scalar()
            or 0
        )
        rows = list(
            (
                await session.execute(
                    select(ResearchApproval)
                    .where(*conditions)
                    .order_by(desc(ResearchApproval.created_at))
                    .limit(limit)
                    .offset(offset)
                )
            )
            .scalars()
            .all()
        )
        return rows, total

    async def get_approval(
        self,
        session: AsyncSession,
        user: User,
        approval_id: UUID,
    ) -> ResearchApproval:
        """Retrieve a single approval verifying membership and expiring if past TTL."""
        approval = await session.get(ResearchApproval, approval_id)
        if approval is None:
            raise NotFoundError("Approval request not found.")
        await require_organization_membership(
            session,
            organization_id=approval.organization_id,
            user_id=user.id,
        )
        changed = await self.expire_stale_for_organizations(
            session, organization_ids=[approval.organization_id]
        )
        if changed:
            await session.commit()
            await session.refresh(approval)
        return approval

    async def get_approval_history(
        self,
        session: AsyncSession,
        user: User,
        approval_id: UUID,
    ) -> tuple[ResearchApproval, list[AgentExecutionEvent]]:
        """Return immutable decision_history plus sanitized governance audit events."""
        approval = await self.get_approval(session, user, approval_id)
        events: list[AgentExecutionEvent] = []
        if approval.execution_id is not None:
            rows = list(
                (
                    await session.execute(
                        select(AgentExecutionEvent)
                        .where(
                            AgentExecutionEvent.organization_id == approval.organization_id,
                            AgentExecutionEvent.execution_id == approval.execution_id,
                            AgentExecutionEvent.event_type.in_(tuple(APPROVAL_AUDIT_EVENT_TYPES)),
                        )
                        .order_by(AgentExecutionEvent.created_at.asc())
                    )
                )
                .scalars()
                .all()
            )
            aid_str = str(approval.id)
            events = [
                ev
                for ev in rows
                if not ev.details
                or not ev.details.get("approval_id")
                or str(ev.details.get("approval_id")) == aid_str
            ]
        return approval, events

    async def decide_approval(
        self,
        session: AsyncSession,
        user: User,
        *,
        approval_id: UUID,
        decision: ApprovalStatus,
        reason: str | None = None,
        expected_version: int | None = None,
        auto_resume: bool = True,
    ) -> ResearchApproval:
        """Atomically approve or reject a pending request, enforcing RBAC, SoD & lifecycle."""
        if decision not in {ApprovalStatus.APPROVED, ApprovalStatus.REJECTED}:
            raise ConflictError("Decision must be 'approved' or 'rejected'.")

        row = (
            await session.execute(
                select(ResearchApproval)
                .where(ResearchApproval.id == approval_id)
                .execution_options(populate_existing=True)
            )
        ).scalar_one_or_none()
        if row is None:
            raise NotFoundError("Approval request not found.")

        await require_organization_membership(
            session,
            organization_id=row.organization_id,
            user_id=user.id,
            allowed_roles=WRITE_ROLES,
        )
        actor_id = user.id

        project = await session.get(AutonomousResearchProject, row.autonomous_project_id)
        if (
            decision == ApprovalStatus.APPROVED
            and row.requested_by_id is not None
            and row.requested_by_id == actor_id
            and is_separation_of_duties_required(
                settings=self.settings, project=project, approval=row
            )
        ):
            raise AuthorizationError(
                "Separation-of-duties policy forbids approving your own request.",
                details={"approval_id": str(approval_id)},
            )

        now = datetime.now(UTC)
        clean_reason = _sanitize_error_message(reason)[:1500] if reason else None

        try:
            updated = await apply_approval_transition(
                session,
                organization_id=row.organization_id,
                approval_id=approval_id,
                target_status=decision,
                actor_user_id=actor_id,
                reason=clean_reason,
                expected_version=expected_version,
                now=now,
            )
        except ConflictError as exc:
            # Persist EXPIRED state cleanly if apply_approval_transition expired an overdue row
            if "expired" in exc.message.lower():
                await record_audit_event(
                    session,
                    organization_id=row.organization_id,
                    execution_id=row.execution_id,
                    event_type=EVENT_APPROVAL_EXPIRED,
                    message=f"Approval {row.id} expired before human decision.",
                    details={"approval_id": str(row.id), "approval_type": row.approval_type},
                )
                if row.execution_id is not None:
                    await self._reconcile_expired_execution(
                        session, execution_id=row.execution_id, expired_approval=row, now=now
                    )
                await session.commit()
            raise

        # Sync subject entity status cleanly
        await self._sync_subject_after_decision(session, approval=updated, now=now)

        ev_type = (
            EVENT_APPROVAL_APPROVED
            if decision == ApprovalStatus.APPROVED
            else EVENT_APPROVAL_REJECTED
        )
        await record_audit_event(
            session,
            organization_id=updated.organization_id,
            execution_id=updated.execution_id,
            event_type=ev_type,
            message=(
                f"Approval {updated.approval_type} {decision.value} by user {actor_id}."
                + (f" Reason: {clean_reason}" if clean_reason else "")
            ),
            details={
                "approval_id": str(updated.id),
                "approval_type": updated.approval_type,
                "decided_by_id": str(actor_id),
                "version": updated.version,
                "reason": clean_reason,
            },
        )
        await self._publish_event(
            updated.execution_id,
            ev_type,
            {
                "approval_id": str(updated.id),
                "status": updated.status,
                "decided_by_id": str(actor_id),
            },
        )

        should_enqueue = False
        if updated.execution_id is not None:
            exec_row = (
                await session.execute(
                    select(ResearchExecution)
                    .where(ResearchExecution.id == updated.execution_id)
                    .with_for_update()
                    .execution_options(populate_existing=True)
                )
            ).scalar_one_or_none()
            if (
                exec_row is not None
                and exec_row.status == ResearchExecutionStatus.AWAITING_APPROVAL.value
            ):
                if decision == ApprovalStatus.APPROVED:
                    exec_row.paused_at = None
                    if auto_resume and self.research_manager is not None:
                        exec_row.status = ResearchExecutionStatus.QUEUED.value
                        exec_row.pause_reason = None
                        should_enqueue = True
                        await record_audit_event(
                            session,
                            organization_id=updated.organization_id,
                            execution_id=exec_row.id,
                            event_type=EVENT_EXECUTION_RESUMED,
                            message=f"Execution queued to resume after approval {updated.id}.",
                            details={"approval_id": str(updated.id)},
                        )
                    else:
                        exec_row.pause_reason = "Approved; awaiting explicit resume"
                else:
                    # Handle rejection outcome by approval_type cleanly
                    should_enqueue = await self._handle_rejection_execution_state(
                        session,
                        execution=exec_row,
                        approval=updated,
                        auto_resume=auto_resume,
                        now=now,
                    )

        await session.commit()
        await session.refresh(updated)

        if (
            should_enqueue
            and updated.execution_id is not None
            and self.research_manager is not None
        ):
            try:
                await self.research_manager._push_to_queues(updated.execution_id)
            except Exception as exc:
                await self._record_resume_failure_safe(
                    organization_id=updated.organization_id,
                    execution_id=updated.execution_id,
                    error_message=_sanitize_error_message(f"{type(exc).__name__}: {exc}"),
                )

        return updated

    async def _handle_rejection_execution_state(
        self,
        session: AsyncSession,
        *,
        execution: ResearchExecution,
        approval: ResearchApproval,
        auto_resume: bool,
        now: datetime,
    ) -> bool:
        """Terminate pre-domain runs or enqueue safe redirect according to approval_type."""
        is_redirect = approval.approval_type in SAFE_REDIRECT_REJECT_TYPES or (
            approval.approval_type == ApprovalType.BUDGET_EXCEEDED.value
            and execution.current_node == "action_approval_gate"
        )
        if not is_redirect:
            execution.status = ResearchExecutionStatus.CANCELLED.value
            execution.cancelled_at = now
            execution.paused_at = None
            execution.pause_reason = None
            execution.error_summary = (
                f"Execution terminated cleanly: {approval.approval_type} rejected."
            )[:2000]
            await record_audit_event(
                session,
                organization_id=execution.organization_id,
                execution_id=execution.id,
                event_type=EVENT_EXECUTION_CANCELLED,
                message=execution.error_summary,
                details={"approval_id": str(approval.id), "approval_type": approval.approval_type},
            )
            return False

        # Safe redirect path: queue graph checkpoint continuation with rejection decision
        execution.paused_at = None
        if auto_resume and self.research_manager is not None:
            execution.status = ResearchExecutionStatus.QUEUED.value
            execution.pause_reason = f"Redirecting safely after {approval.approval_type} rejection"[
                :200
            ]
            return True

        execution.status = ResearchExecutionStatus.AWAITING_APPROVAL.value
        execution.pause_reason = (
            f"Rejected {approval.approval_type}; safe-redirect awaiting resume"[:200]
        )
        return False

    async def _sync_subject_after_decision(
        self,
        session: AsyncSession,
        *,
        approval: ResearchApproval,
        now: datetime,
    ) -> None:
        target_plan_status = (
            PlanApprovalStatus.APPROVED.value
            if approval.status == ApprovalStatus.APPROVED.value
            else PlanApprovalStatus.REJECTED.value
        )
        target_rec_status = (
            RecommendationApprovalStatus.APPROVED.value
            if approval.status == ApprovalStatus.APPROVED.value
            else RecommendationApprovalStatus.REJECTED.value
        )

        if approval.subject_type == "research_execution_plan":
            plan = await session.get(ResearchExecutionPlan, approval.subject_id)
            if plan is not None and plan.organization_id == approval.organization_id:
                plan.approval_status = target_plan_status
        elif (
            approval.execution_id is not None
            and approval.approval_type == ApprovalType.PLAN_SCOPE.value
        ):
            exec_row = await session.get(ResearchExecution, approval.execution_id)
            if exec_row is not None and exec_row.execution_plan_id is not None:
                plan = await session.get(ResearchExecutionPlan, exec_row.execution_plan_id)
                if plan is not None and plan.organization_id == approval.organization_id:
                    plan.approval_status = target_plan_status

        if approval.subject_type == "research_recommendation":
            rec = await session.get(ResearchRecommendation, approval.subject_id)
            if rec is not None and rec.organization_id == approval.organization_id:
                rec.approval_status = target_rec_status
                if approval.status == ApprovalStatus.APPROVED.value:
                    rec.applied_at = rec.applied_at or now
        elif approval.approval_type in {
            ApprovalType.STRATEGIC_RECOMMENDATION.value,
            ApprovalType.CONSEQUENTIAL_ACTION.value,
        }:
            rec_ids = list((approval.details_json or {}).get("recommendation_ids") or [])
            for raw_id in rec_ids:
                try:
                    rid = UUID(str(raw_id))
                except ValueError:
                    continue
                rec = await session.get(ResearchRecommendation, rid)
                if rec is not None and rec.organization_id == approval.organization_id:
                    rec.approval_status = target_rec_status

    async def cancel_approval(
        self,
        session: AsyncSession,
        user: User,
        *,
        approval_id: UUID,
        reason: str | None = None,
        expected_version: int | None = None,
    ) -> ResearchApproval:
        """Cancel a pending approval request cleanly (409 if already decided/expired)."""
        row = (
            await session.execute(
                select(ResearchApproval)
                .where(ResearchApproval.id == approval_id)
                .execution_options(populate_existing=True)
            )
        ).scalar_one_or_none()
        if row is None:
            raise NotFoundError("Approval request not found.")
        await require_organization_membership(
            session,
            organization_id=row.organization_id,
            user_id=user.id,
            allowed_roles=WRITE_ROLES,
        )
        now = datetime.now(UTC)
        clean_reason = _sanitize_error_message(reason)[:1500] if reason else "Cancelled by user."
        await self.expire_stale_for_organizations(session, organization_ids=[row.organization_id])

        updated = await apply_approval_transition(
            session,
            organization_id=row.organization_id,
            approval_id=approval_id,
            target_status=ApprovalStatus.CANCELLED,
            actor_user_id=user.id,
            reason=clean_reason,
            expected_version=expected_version,
            now=now,
        )
        await record_audit_event(
            session,
            organization_id=updated.organization_id,
            execution_id=updated.execution_id,
            event_type=EVENT_APPROVAL_CANCELLED,
            message=f"Approval {updated.id} cancelled by user {user.id}.",
            details={"approval_id": str(updated.id), "reason": clean_reason},
        )
        if updated.execution_id is not None:
            exec_row = await session.get(ResearchExecution, updated.execution_id)
            if (
                exec_row is not None
                and exec_row.status == ResearchExecutionStatus.AWAITING_APPROVAL.value
            ):
                rem_stmt = select(func.count(ResearchApproval.id)).where(
                    ResearchApproval.execution_id == exec_row.id,
                    ResearchApproval.status == ApprovalStatus.PENDING.value,
                )
                remaining = int((await session.execute(rem_stmt)).scalar() or 0)
                if remaining == 0:
                    exec_row.status = ResearchExecutionStatus.CANCELLED.value
                    exec_row.cancelled_at = now
                    exec_row.paused_at = None
                    exec_row.pause_reason = None
                    exec_row.error_summary = f"Pending approval {updated.id} was cancelled."
                    await record_audit_event(
                        session,
                        organization_id=exec_row.organization_id,
                        execution_id=exec_row.id,
                        event_type=EVENT_EXECUTION_CANCELLED,
                        message=exec_row.error_summary,
                        details={"approval_id": str(updated.id)},
                    )
        await session.commit()
        await session.refresh(updated)
        return updated

    async def pause_execution(
        self,
        session: AsyncSession,
        user: User,
        *,
        execution_id: UUID,
        reason: str | None = None,
    ) -> ResearchExecution:
        """Manually pause a pending, queued, or running Phase 10 execution at safe boundary."""
        execution = await self._load_execution_checked(
            session, user, execution_id, allowed_roles=WRITE_ROLES
        )
        pausable = {
            ResearchExecutionStatus.PENDING.value,
            ResearchExecutionStatus.QUEUED.value,
            ResearchExecutionStatus.RUNNING.value,
        }
        if execution.status not in pausable:
            raise ConflictError(
                f"Research execution in status '{execution.status}' cannot be paused."
            )

        now = datetime.now(UTC)
        clean_reason = _sanitize_error_message(reason or "Paused by user")[:200]
        if self.research_manager is not None:
            await self.research_manager.signal_pause(execution.id)

        execution.status = ResearchExecutionStatus.PAUSED.value
        execution.paused_at = execution.paused_at or now
        execution.pause_reason = clean_reason
        await record_audit_event(
            session,
            organization_id=execution.organization_id,
            execution_id=execution.id,
            event_type=EVENT_EXECUTION_PAUSED,
            message=f"Execution paused manually by user {user.id}: {clean_reason}",
            details={"paused_by_id": str(user.id), "reason": clean_reason},
        )
        await session.commit()
        await session.refresh(execution)
        await self._publish_event(
            execution.id,
            EVENT_EXECUTION_PAUSED,
            {"execution_id": str(execution.id), "status": execution.status, "reason": clean_reason},
        )
        return execution

    async def cancel_execution(
        self,
        session: AsyncSession,
        user: User,
        *,
        execution_id: UUID,
        reason: str | None = None,
    ) -> ResearchExecution:
        """Cancel an active, paused, or awaiting_approval execution & cancel pending approvals."""
        execution = await self._load_execution_checked(
            session, user, execution_id, allowed_roles=WRITE_ROLES
        )
        cancellable = {
            ResearchExecutionStatus.PENDING.value,
            ResearchExecutionStatus.QUEUED.value,
            ResearchExecutionStatus.RUNNING.value,
            ResearchExecutionStatus.PAUSED.value,
            ResearchExecutionStatus.AWAITING_APPROVAL.value,
        }
        if execution.status not in cancellable:
            raise ConflictError(
                f"Research execution in status '{execution.status}' cannot be cancelled."
            )
        clean_reason = _sanitize_error_message(reason or "Cancelled by user")[:500]
        await self.cancel_pending_approvals_for_execution(
            session,
            execution=execution,
            actor_user_id=user.id,
            reason=clean_reason,
        )
        if self.research_manager is not None:
            cancelled = await self.research_manager.cancel_execution(session, execution)
        else:
            now = datetime.now(UTC)
            execution.status = ResearchExecutionStatus.CANCELLED.value
            execution.cancelled_at = now
            execution.paused_at = None
            execution.pause_reason = None
            execution.error_summary = clean_reason[:2000]
            await record_audit_event(
                session,
                organization_id=execution.organization_id,
                execution_id=execution.id,
                event_type=EVENT_EXECUTION_CANCELLED,
                message=f"Execution cancelled by user {user.id}: {clean_reason}",
                details={"cancelled_by_id": str(user.id), "reason": clean_reason},
            )
            await session.commit()
            cancelled = execution
        await session.refresh(cancelled)
        return cancelled

    async def cancel_pending_approvals_for_execution(
        self,
        session: AsyncSession,
        *,
        execution: ResearchExecution,
        actor_user_id: UUID | None,
        reason: str,
    ) -> int:
        """Atomically cancel all pending approvals attached to an execution being cancelled."""
        now = datetime.now(UTC)
        stmt = (
            select(ResearchApproval)
            .where(
                ResearchApproval.organization_id == execution.organization_id,
                ResearchApproval.execution_id == execution.id,
                ResearchApproval.status == ApprovalStatus.PENDING.value,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        pending = list((await session.execute(stmt)).scalars().all())
        for item in pending:
            await apply_approval_transition(
                session,
                organization_id=execution.organization_id,
                approval_id=item.id,
                target_status=ApprovalStatus.CANCELLED,
                actor_user_id=actor_user_id,
                reason=f"Parent execution cancelled: {reason}"[:1500],
                now=now,
            )
            await record_audit_event(
                session,
                organization_id=execution.organization_id,
                execution_id=execution.id,
                event_type=EVENT_APPROVAL_CANCELLED,
                message=f"Approval {item.id} cancelled because parent execution was cancelled.",
                details={"approval_id": str(item.id)},
            )
        return len(pending)

    async def verify_approval_for_resume(
        self,
        session: AsyncSession,
        *,
        execution: ResearchExecution,
        gate_node: str | None = None,
        approval_id_hint: UUID | None = None,
        allow_rejected_redirect: bool = False,
        consume: bool = False,
        now: datetime | None = None,
    ) -> ResearchApproval | None:
        """Enforce anti-pending, anti-expired, anti-replay & anti-stale gate verification."""
        ts = now or datetime.now(UTC)
        await self.expire_stale_for_organizations(
            session, organization_ids=[execution.organization_id], now=ts
        )

        # Reject if ANY pending approval currently blocks the execution
        pending_stmt = select(ResearchApproval).where(
            ResearchApproval.organization_id == execution.organization_id,
            ResearchApproval.execution_id == execution.id,
            ResearchApproval.status == ApprovalStatus.PENDING.value,
        )
        pending = (await session.execute(pending_stmt)).scalar_one_or_none()
        if pending is not None:
            raise ConflictError(
                f"Execution cannot resume while approval '{pending.id}' remains pending."
            )

        target_approval: ResearchApproval | None = None
        if approval_id_hint is not None:
            target_approval = (
                await session.execute(
                    select(ResearchApproval)
                    .where(
                        ResearchApproval.id == approval_id_hint,
                        ResearchApproval.organization_id == execution.organization_id,
                    )
                    .with_for_update()
                    .execution_options(populate_existing=True)
                )
            ).scalar_one_or_none()
            if target_approval is None:
                raise ConflictError("Referenced approval cannot be found in this organization.")
            if target_approval.execution_id != execution.id:
                raise ConflictError(
                    "Replay rejected: approval belongs to a different research execution."
                )
        elif gate_node in {"plan_approval_gate", "action_approval_gate"}:
            candidates = list(
                (
                    await session.execute(
                        select(ResearchApproval)
                        .where(
                            ResearchApproval.organization_id == execution.organization_id,
                            ResearchApproval.execution_id == execution.id,
                        )
                        .order_by(desc(ResearchApproval.created_at))
                        .with_for_update()
                        .execution_options(populate_existing=True)
                    )
                )
                .scalars()
                .all()
            )
            for item in candidates:
                det_gate = (item.details_json or {}).get("gate_node")
                if det_gate == gate_node or det_gate is None:
                    target_approval = item
                    break

        if target_approval is None:
            if gate_node in {"plan_approval_gate", "action_approval_gate"}:
                raise ConflictError(
                    f"No valid decided approval record found for gate '{gate_node}'."
                )
            return None

        details = dict(target_approval.details_json or {})
        det_gate = details.get("gate_node")
        if gate_node and det_gate and det_gate != gate_node:
            raise ConflictError(
                f"Approval '{target_approval.id}' belongs to '{det_gate}', not '{gate_node}'."
            )

        if details.get("consumed_at") is not None:
            raise ConflictError(
                f"Replay rejected: approval '{target_approval.id}' was already consumed."
            )

        allowed_statuses = {ApprovalStatus.APPROVED.value}
        if allow_rejected_redirect:
            allowed_statuses.add(ApprovalStatus.REJECTED.value)

        if target_approval.status == ApprovalStatus.EXPIRED.value:
            raise ConflictError(
                f"Approval '{target_approval.id}' has expired and cannot resume execution."
            )
        if target_approval.status == ApprovalStatus.CANCELLED.value:
            raise ConflictError(
                f"Approval '{target_approval.id}' was cancelled and cannot resume execution."
            )
        if target_approval.status not in allowed_statuses:
            raise ConflictError(
                f"Approval '{target_approval.id}' in state "
                f"'{target_approval.status}' cannot resume."
            )

        expected_plan_hash = details.get("plan_hash")
        if expected_plan_hash and execution.execution_plan_id is not None:
            plan = await session.get(ResearchExecutionPlan, execution.execution_plan_id)
            if plan is not None and plan.plan_hash != expected_plan_hash:
                raise ConflictError(
                    "Stale approval rejected: execution plan hash changed after approval."
                )

        if consume:
            details["consumed_at"] = ts.isoformat()
            details["consumed_execution_id"] = str(execution.id)
            target_approval.details_json = details
            await session.flush()

        return target_approval

    async def resume_execution_safe(
        self,
        session: AsyncSession,
        user: User,
        *,
        execution_id: UUID,
        approval_id: UUID | None = None,
        reason: str | None = None,
    ) -> ResearchExecution:
        """Validate RBAC, approval state, anti-replay, and checkpoint before resuming."""
        execution = await self._load_execution_checked(
            session, user, execution_id, allowed_roles=WRITE_ROLES
        )
        resumable = {
            ResearchExecutionStatus.PAUSED.value,
            ResearchExecutionStatus.AWAITING_APPROVAL.value,
            ResearchExecutionStatus.FAILED.value,
            ResearchExecutionStatus.CANCELLED.value,
            ResearchExecutionStatus.PARTIALLY_COMPLETED.value,
        }
        if execution.status not in resumable:
            raise ConflictError(
                f"Research execution in status '{execution.status}' cannot be resumed."
            )

        gate_hint = (
            execution.current_node
            if execution.current_node in {"plan_approval_gate", "action_approval_gate"}
            else None
        )
        if (
            execution.status == ResearchExecutionStatus.AWAITING_APPROVAL.value
            or gate_hint is not None
            or approval_id is not None
        ):
            try:
                await self.verify_approval_for_resume(
                    session,
                    execution=execution,
                    gate_node=gate_hint,
                    approval_id_hint=approval_id,
                    allow_rejected_redirect=False,
                    consume=False,
                )
            except ConflictError as exc:
                await record_audit_event(
                    session,
                    organization_id=execution.organization_id,
                    execution_id=execution.id,
                    event_type=EVENT_RESUME_FAILURE,
                    message=f"Blocked unsafe resume attempt: {exc.message}",
                    details={"approval_id": str(approval_id) if approval_id else None},
                )
                await session.commit()
                raise

        if self.research_manager is not None:
            await self.research_manager.clear_pause(execution.id)

        execution.status = ResearchExecutionStatus.QUEUED.value
        execution.paused_at = None
        execution.pause_reason = None
        execution.error_summary = None
        execution.cancelled_at = None
        execution.completed_at = None
        await record_audit_event(
            session,
            organization_id=execution.organization_id,
            execution_id=execution.id,
            event_type=EVENT_EXECUTION_RESUMED,
            message=(
                f"Execution queued to resume by user {user.id}."
                + (f" Note: {_sanitize_error_message(reason)}" if reason else "")
            ),
            details={"resumed_by_id": str(user.id)},
        )
        await session.commit()
        if self.research_manager is not None:
            try:
                await self.research_manager._push_to_queues(execution.id)
            except Exception as exc:
                await self._record_resume_failure_safe(
                    organization_id=execution.organization_id,
                    execution_id=execution.id,
                    error_message=_sanitize_error_message(f"{type(exc).__name__}: {exc}"),
                )
                raise
        await session.refresh(execution)
        return execution

    async def get_execution_governance_status(
        self,
        session: AsyncSession,
        user: User,
        execution_id: UUID,
    ) -> dict[str, Any]:
        """Return redacted pause/resume & approval telemetry (no internal raw state blobs)."""
        execution = await self._load_execution_checked(session, user, execution_id)
        await self.expire_stale_for_organizations(
            session, organization_ids=[execution.organization_id]
        )
        await session.commit()
        await session.refresh(execution)

        approvals = list(
            (
                await session.execute(
                    select(ResearchApproval)
                    .where(
                        ResearchApproval.organization_id == execution.organization_id,
                        ResearchApproval.execution_id == execution.id,
                    )
                    .order_by(desc(ResearchApproval.created_at))
                )
            )
            .scalars()
            .all()
        )
        pending = [a for a in approvals if a.status == ApprovalStatus.PENDING.value]

        ckpt_info: dict[str, Any] = {
            "has_checkpoint": False,
            "step": None,
            "completed_agents": [],
            "node_statuses": {},
            "next_nodes": [],
        }
        if self.research_manager is not None:
            from app.autonomous_research.checkpoint import extract_checkpoint_progress

            cp = await self.research_manager.ensure_checkpointer()
            ckpt_info = await extract_checkpoint_progress(
                cp,
                execution.langgraph_thread_id,
                checkpoint_ns=execution.checkpoint_ns or "",
            )

        pending_gate = None
        for node in ckpt_info.get("next_nodes") or []:
            if isinstance(node, str) and "gate" in node:
                pending_gate = node
                break
        if (
            pending_gate is None
            and execution.status == ResearchExecutionStatus.AWAITING_APPROVAL.value
        ):
            pending_gate = execution.current_node

        return {
            "execution": execution,
            "pending_approvals": pending,
            "latest_approval": approvals[0] if approvals else None,
            "checkpoint": ckpt_info,
            "pending_gate_node": pending_gate,
        }

    async def expire_stale_for_organizations(
        self,
        session: AsyncSession,
        *,
        organization_ids: list[UUID] | None = None,
        now: datetime | None = None,
        recover_decided_awaiting: bool = False,
    ) -> dict[str, Any]:
        """Idempotently expire overdue pending approvals & unstick orphaned awaiting runs."""
        ts = now or datetime.now(UTC)
        stmt = select(ResearchApproval).where(
            ResearchApproval.status == ApprovalStatus.PENDING.value,
            ResearchApproval.expires_at <= ts,
        )
        if organization_ids is not None:
            stmt = stmt.where(ResearchApproval.organization_id.in_(organization_ids))
        stmt = stmt.with_for_update(skip_locked=True).execution_options(populate_existing=True)

        overdue = list((await session.execute(stmt)).scalars().all())
        expired_count = 0
        affected_exec_ids: dict[UUID, ResearchApproval] = {}

        for item in overdue:
            await apply_approval_transition(
                session,
                organization_id=item.organization_id,
                approval_id=item.id,
                target_status=ApprovalStatus.EXPIRED,
                actor_user_id=None,
                reason="Approval TTL expired automatically.",
                now=ts,
            )
            await record_audit_event(
                session,
                organization_id=item.organization_id,
                execution_id=item.execution_id,
                event_type=EVENT_APPROVAL_EXPIRED,
                message=f"Approval {item.id} ({item.approval_type}) expired automatically.",
                details={"approval_id": str(item.id), "approval_type": item.approval_type},
            )
            await self._publish_event(
                item.execution_id,
                EVENT_APPROVAL_EXPIRED,
                {"approval_id": str(item.id), "status": ApprovalStatus.EXPIRED.value},
            )
            expired_count += 1
            if item.execution_id is not None:
                affected_exec_ids[item.execution_id] = item

        reconciled_count = 0
        requeue_ids: list[UUID] = []
        wait_stmt = select(ResearchExecution).where(
            ResearchExecution.workflow_version == "phase10_v1",
            ResearchExecution.status == ResearchExecutionStatus.AWAITING_APPROVAL.value,
        )
        if organization_ids is not None:
            wait_stmt = wait_stmt.where(ResearchExecution.organization_id.in_(organization_ids))
        wait_stmt = wait_stmt.with_for_update(skip_locked=True).execution_options(
            populate_existing=True
        )

        for exec_row in (await session.execute(wait_stmt)).scalars().all():
            app_stmt = (
                select(ResearchApproval)
                .where(
                    ResearchApproval.organization_id == exec_row.organization_id,
                    ResearchApproval.execution_id == exec_row.id,
                )
                .order_by(desc(ResearchApproval.created_at))
            )
            exec_approvals = list((await session.execute(app_stmt)).scalars().all())
            has_pending = any(
                a.status == ApprovalStatus.PENDING.value and _ensure_utc(a.expires_at) > ts
                for a in exec_approvals
            )
            if has_pending:
                continue

            if not exec_approvals:
                exec_row.status = ResearchExecutionStatus.FAILED.value
                exec_row.paused_at = None
                exec_row.pause_reason = None
                exec_row.error_summary = (
                    "Execution left in awaiting_approval without an approval record; "
                    "marked failed for safe recovery."
                )
                exec_row.completed_at = ts
                await record_audit_event(
                    session,
                    organization_id=exec_row.organization_id,
                    execution_id=exec_row.id,
                    event_type=EVENT_RESUME_FAILURE,
                    message=exec_row.error_summary,
                )
                reconciled_count += 1
                continue

            latest = exec_approvals[0]
            if latest.status in {ApprovalStatus.EXPIRED.value, ApprovalStatus.CANCELLED.value}:
                await self._reconcile_expired_execution(
                    session,
                    execution_id=exec_row.id,
                    expired_approval=latest,
                    now=ts,
                    exec_row=exec_row,
                )
                reconciled_count += 1
            elif recover_decided_awaiting and latest.status == ApprovalStatus.APPROVED.value:
                det = dict(latest.details_json or {})
                if det.get("consumed_at") is None:
                    exec_row.status = ResearchExecutionStatus.QUEUED.value
                    exec_row.paused_at = None
                    exec_row.pause_reason = None
                    await record_audit_event(
                        session,
                        organization_id=exec_row.organization_id,
                        execution_id=exec_row.id,
                        event_type=EVENT_EXECUTION_RESUMED,
                        message=(
                            f"Recovered waiting execution {exec_row.id} with approved gate "
                            f"{latest.id}; re-queued cleanly."
                        ),
                        details={"approval_id": str(latest.id)},
                    )
                    reconciled_count += 1
                    requeue_ids.append(exec_row.id)
                else:
                    exec_row.status = ResearchExecutionStatus.FAILED.value
                    exec_row.paused_at = None
                    exec_row.pause_reason = None
                    exec_row.completed_at = ts
                    exec_row.error_summary = (
                        f"Execution waiting on already-consumed approval {latest.id}; "
                        "marked failed for safe recovery."
                    )
                    await record_audit_event(
                        session,
                        organization_id=exec_row.organization_id,
                        execution_id=exec_row.id,
                        event_type=EVENT_RESUME_FAILURE,
                        message=exec_row.error_summary,
                        details={"approval_id": str(latest.id)},
                    )
                    reconciled_count += 1
            elif recover_decided_awaiting and latest.status == ApprovalStatus.REJECTED.value:
                should_q = await self._handle_rejection_execution_state(
                    session,
                    execution=exec_row,
                    approval=latest,
                    auto_resume=True,
                    now=ts,
                )
                reconciled_count += 1
                if should_q:
                    requeue_ids.append(exec_row.id)

        if expired_count or reconciled_count:
            await session.flush()

        return {
            "expired": expired_count,
            "reconciled": reconciled_count,
            "requeue_ids": requeue_ids,
        }

    async def _reconcile_expired_execution(
        self,
        session: AsyncSession,
        *,
        execution_id: UUID,
        expired_approval: ResearchApproval,
        now: datetime,
        exec_row: ResearchExecution | None = None,
    ) -> None:
        target = exec_row or await session.get(ResearchExecution, execution_id)
        if target is None or target.status != ResearchExecutionStatus.AWAITING_APPROVAL.value:
            return
        if (
            expired_approval.approval_type == ApprovalType.PLAN_SCOPE.value
            and target.execution_plan_id is not None
        ):
            plan = await session.get(ResearchExecutionPlan, target.execution_plan_id)
            if plan is not None and plan.approval_status == PlanApprovalStatus.PENDING.value:
                plan.approval_status = PlanApprovalStatus.REJECTED.value

        target.status = ResearchExecutionStatus.CANCELLED.value
        target.cancelled_at = now
        target.paused_at = None
        target.pause_reason = None
        target.error_summary = (
            f"Execution stopped cleanly because approval {expired_approval.id} "
            f"({expired_approval.approval_type}) reached '{expired_approval.status}'."
        )[:2000]
        await record_audit_event(
            session,
            organization_id=target.organization_id,
            execution_id=target.id,
            event_type=EVENT_EXECUTION_CANCELLED,
            message=target.error_summary,
            details={"approval_id": str(expired_approval.id), "status": expired_approval.status},
        )
        await self._publish_event(
            target.id,
            EVENT_EXECUTION_CANCELLED,
            {
                "execution_id": str(target.id),
                "status": target.status,
                "reason": target.error_summary,
            },
        )

    async def _record_resume_failure_safe(
        self,
        *,
        organization_id: UUID,
        execution_id: UUID,
        error_message: str,
    ) -> None:
        async with self.session_factory() as session:
            exec_row = await session.get(ResearchExecution, execution_id)
            if exec_row is not None:
                exec_row.status = ResearchExecutionStatus.FAILED.value
                exec_row.error_summary = f"Resume failed: {error_message}"[:2000]
                exec_row.completed_at = datetime.now(UTC)
            await record_audit_event(
                session,
                organization_id=organization_id,
                execution_id=execution_id,
                event_type=EVENT_RESUME_FAILURE,
                message=f"Execution resume failed safely: {error_message}",
            )
            await session.commit()

    async def _load_execution_checked(
        self,
        session: AsyncSession,
        user: User,
        execution_id: UUID,
        *,
        allowed_roles: set[OrganizationRole] | None = None,
    ) -> ResearchExecution:
        execution = (
            await session.execute(
                select(ResearchExecution)
                .where(ResearchExecution.id == execution_id)
                .execution_options(populate_existing=True)
            )
        ).scalar_one_or_none()
        if execution is None:
            raise NotFoundError("Research execution not found.")
        await require_organization_membership(
            session,
            organization_id=execution.organization_id,
            user_id=user.id,
            allowed_roles=allowed_roles,
        )
        return execution

    @staticmethod
    async def _resolve_user_org_ids(
        session: AsyncSession,
        user: User,
        *,
        organization_id: UUID | None,
    ) -> list[UUID]:
        if organization_id is not None:
            await require_organization_membership(
                session,
                organization_id=organization_id,
                user_id=user.id,
            )
            return [organization_id]
        from app.repositories.organization import OrganizationRepository

        rows = await OrganizationRepository(session).list_for_user(user.id)
        return [org.id for org, _ in rows]


async def run_approval_expiration_tick(
    *,
    settings: Settings,
    session_factory: async_sessionmaker[AsyncSession],
    research_manager: ResearchExecutionManager | None = None,
) -> dict[str, Any]:
    """Executed during worker startup & periodic scheduler loop without duplicating daemons."""
    svc = ApprovalGovernanceService(
        settings=settings,
        session_factory=session_factory,
        research_manager=research_manager,
    )
    async with session_factory() as session:
        res = await svc.expire_stale_for_organizations(session, recover_decided_awaiting=True)
        await session.commit()
    requeue_ids = list(res.pop("requeue_ids", []))
    if research_manager is not None:
        for eid in requeue_ids:
            await research_manager._push_to_queues(eid)
    res["requeued"] = len(requeue_ids)
    return res
