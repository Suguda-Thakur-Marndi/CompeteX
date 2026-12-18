"""Stage 6 workspace service: projects, objectives, draft plans, runs, findings, & reports."""

from __future__ import annotations

import logging
import re
from datetime import UTC, datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4

from sqlalchemy import case, desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import selectinload

from app.agents.tools.context import AgentToolContext
from app.agents.tools.source_tools import (
    check_market_configuration,
    list_available_sources,
    list_permitted_org_connectors,
)
from app.autonomous_research.agent_registry import (
    AGENT_REGISTRY,
    PHASE10_WORKFLOW_VERSION,
    validate_selected_agents,
)
from app.autonomous_research.approvals import (
    EVENT_APPROVAL_APPROVED,
    WRITE_ROLES,
    ApprovalGovernanceService,
    record_audit_event,
    sanitize_approval_payload,
)
from app.autonomous_research.execution_budget import (
    AUTONOMOUS_DEPTH_PRESETS,
    HARD_MAX_AGENT_EXECUTIONS,
    HARD_MAX_CONCURRENT_AGENTS,
    HARD_MAX_DURATION_SECONDS,
    HARD_MAX_EVIDENCE_RECORDS,
    HARD_MAX_RETRIES,
    HARD_MAX_TOKENS,
    HARD_MAX_TOOL_CALLS,
    resolve_autonomous_budget,
)
from app.autonomous_research.planner import (
    build_deterministic_plan_blueprint,
    select_relevant_agents,
)
from app.autonomous_research.report_export import (
    build_autonomous_report_json_payload,
    render_autonomous_report_pdf,
    safe_export_filename,
)
from app.autonomous_research.schemas import (
    AgentDescriptorRead,
    AutonomousDashboardSummaryRead,
    AutonomousExecutionStartRequest,
    AutonomousProjectCreateRequest,
    AutonomousProjectUpdateRequest,
    BudgetLimitsInput,
    ConfidenceDistributionRead,
    EvidenceCoverageStatsRead,
    ExecutionPlanGenerateRequest,
    ResearchObjectiveUpsertRequest,
    ServerBudgetBoundsRead,
)
from app.autonomous_research.service import AutonomousResearchService
from app.core.config import Settings
from app.core.exceptions import AppError, ConflictError, NotFoundError
from app.jobs.manager import JobManager
from app.models.agent_research import (
    AgentExecutionEvent,
    AgentRun,
    ResearchDepth,
    ResearchExecution,
    ResearchExecutionStatus,
)
from app.models.autonomous_research import (
    ApprovalStatus,
    ApprovalType,
    AutonomousProjectStatus,
    AutonomousResearchProject,
    AutonomousResearchReport,
    EvidenceClassification,
    PlanApprovalStatus,
    RecommendationApprovalStatus,
    ResearchApproval,
    ResearchEvidenceLink,
    ResearchExecutionPlan,
    ResearchFinding,
    ResearchObjective,
    ResearchRecommendation,
)
from app.models.membership import OrganizationRole
from app.models.user import User
from app.repositories.organization import OrganizationRepository
from app.services.common import require_organization_membership

if TYPE_CHECKING:
    from app.jobs.research_manager import ResearchExecutionManager

logger = logging.getLogger(__name__)


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.strip().lower()).strip("-")[:120]
    return slug or f"campaign-{uuid4().hex[:6]}"


def _clean_list(values: list[str] | None, *, upper: bool = False) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for raw in values or []:
        cleaned = str(raw).strip()
        if not cleaned:
            continue
        norm = cleaned.upper() if upper else cleaned
        if norm not in seen:
            seen.add(norm)
            out.append(norm)
    return out


def _clamp_budget_overrides(
    budget_input: BudgetLimitsInput | None,
    *,
    requested_agents: list[str] | None = None,
    require_separation_of_duties: bool | None = None,
) -> dict[str, Any]:
    raw: dict[str, Any] = {}
    if budget_input is not None:
        raw = budget_input.model_dump(exclude_none=True)
        # Clamp explicit fields to server hard limits immediately on ingest
        clamps: dict[str, int | float] = {
            "max_agent_executions": HARD_MAX_AGENT_EXECUTIONS,
            "max_tool_calls": HARD_MAX_TOOL_CALLS,
            "max_retries": HARD_MAX_RETRIES,
            "max_duration_seconds": HARD_MAX_DURATION_SECONDS,
            "max_concurrent_agents": HARD_MAX_CONCURRENT_AGENTS,
            "max_evidence_records": HARD_MAX_EVIDENCE_RECORDS,
            "max_tokens": HARD_MAX_TOKENS,
        }
        for key, cap in clamps.items():
            if key in raw and raw[key] is not None:
                raw[key] = min(cap, raw[key])
        if raw.get("max_cost_usd") is not None:
            raw["max_cost_usd"] = str(raw["max_cost_usd"])
    if requested_agents:
        clean_agents = validate_selected_agents(requested_agents)
        raw["requested_agents"] = [
            k
            for k in clean_agents
            if k not in {"research_planner", "evidence_qa", "research_synthesis"}
        ]
    if require_separation_of_duties is not None:
        raw["require_separation_of_duties"] = bool(require_separation_of_duties)
    return raw


class AutonomousWorkspaceService:
    """Tenant-safe API service powering Stage 6 Observatory dashboard, workspace, and exports."""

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

    def _job_manager(self) -> JobManager:
        if self.research_manager is not None:
            return self.research_manager.job_manager
        return JobManager(settings=self.settings, session_factory=self.session_factory)

    def _tool_context(
        self,
        *,
        organization_id: UUID,
        execution_id: UUID | None = None,
        user_id: UUID | None = None,
    ) -> AgentToolContext:
        return AgentToolContext(
            organization_id=organization_id,
            execution_id=execution_id or uuid4(),
            project_id=None,
            user_id=user_id,
            session_factory=self.session_factory,
            job_manager=self._job_manager(),
            settings=self.settings,
            redis_client=self.research_manager.redis_client if self.research_manager else None,
        )

    @staticmethod
    def build_server_bounds_and_catalog() -> tuple[
        list[AgentDescriptorRead], ServerBudgetBoundsRead
    ]:
        """Expose authoritative agent registry and immutable budget caps to clients."""
        catalog = [
            AgentDescriptorRead(
                agent_key=spec.agent_key,
                node_name=spec.node_name,
                display_name=spec.display_name,
                phase_role=spec.phase_role,
                is_mandatory=spec.is_mandatory,
                is_parallel_branch=spec.is_parallel_branch,
            )
            for spec in AGENT_REGISTRY.values()
        ]
        presets = {
            depth.value: {
                "max_agent_executions": preset.max_agent_executions,
                "max_tool_calls": preset.max_tool_calls,
                "max_retries": preset.max_retries,
                "max_duration_seconds": preset.max_duration_seconds,
                "per_agent_timeout_seconds": preset.per_agent_timeout_seconds,
                "max_concurrent_agents": preset.max_concurrent_agents,
                "max_evidence_records": preset.max_evidence_records,
                "max_tokens": preset.max_tokens,
            }
            for depth, preset in AUTONOMOUS_DEPTH_PRESETS.items()
        }
        bounds = ServerBudgetBoundsRead(
            hard_max_agent_executions=HARD_MAX_AGENT_EXECUTIONS,
            hard_max_tool_calls=HARD_MAX_TOOL_CALLS,
            hard_max_retries=HARD_MAX_RETRIES,
            hard_max_duration_seconds=HARD_MAX_DURATION_SECONDS,
            hard_max_concurrent_agents=HARD_MAX_CONCURRENT_AGENTS,
            hard_max_evidence_records=HARD_MAX_EVIDENCE_RECORDS,
            hard_max_tokens=HARD_MAX_TOKENS,
            depth_presets=presets,
        )
        return catalog, bounds

    async def _resolve_org_ids(
        self,
        session: AsyncSession,
        user: User,
        *,
        organization_id: UUID | None = None,
    ) -> list[UUID]:
        if organization_id is not None:
            await require_organization_membership(
                session, organization_id=organization_id, user_id=user.id
            )
            return [organization_id]
        rows = await OrganizationRepository(session).list_for_user(user.id)
        return [org.id for org, _ in rows]

    async def _load_project_checked(
        self,
        session: AsyncSession,
        user: User,
        project_id: UUID,
        *,
        allowed_roles: set[OrganizationRole] | None = None,
    ) -> AutonomousResearchProject:
        proj = (
            await session.execute(
                select(AutonomousResearchProject)
                .where(AutonomousResearchProject.id == project_id)
                .execution_options(populate_existing=True)
            )
        ).scalar_one_or_none()
        if proj is None:
            raise NotFoundError("Autonomous research project not found.")
        await require_organization_membership(
            session,
            organization_id=proj.organization_id,
            user_id=user.id,
            allowed_roles=allowed_roles,
        )
        return proj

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
                .where(
                    ResearchExecution.id == execution_id,
                    ResearchExecution.workflow_version == PHASE10_WORKFLOW_VERSION,
                )
                .execution_options(populate_existing=True)
            )
        ).scalar_one_or_none()
        if execution is None:
            raise NotFoundError("Autonomous research execution not found.")
        await require_organization_membership(
            session,
            organization_id=execution.organization_id,
            user_id=user.id,
            allowed_roles=allowed_roles,
        )
        return execution

    # ------------------------------------------------------------------
    # Dashboard Summary
    # ------------------------------------------------------------------

    async def get_dashboard_summary(
        self,
        session: AsyncSession,
        user: User,
        *,
        organization_id: UUID | None = None,
    ) -> AutonomousDashboardSummaryRead:
        """Compute strictly real PostgreSQL telemetry for the Autonomous Research Dashboard."""
        org_ids = await self._resolve_org_ids(session, user, organization_id=organization_id)
        catalog, bounds = self.build_server_bounds_and_catalog()

        if not org_ids:
            return AutonomousDashboardSummaryRead(
                organization_id=organization_id,
                total_projects=0,
                active_projects=0,
                archived_projects=0,
                active_executions=0,
                paused_executions=0,
                awaiting_approval_executions=0,
                completed_executions=0,
                partially_completed_executions=0,
                failed_executions=0,
                cancelled_executions=0,
                pending_approvals=0,
                evidence_coverage=EvidenceCoverageStatsRead(
                    total_findings=0,
                    verified_findings=0,
                    needs_review_findings=0,
                    rejected_findings=0,
                    incomplete_findings=0,
                    total_evidence_links=0,
                    by_classification={c.value: 0 for c in EvidenceClassification},
                ),
                confidence_distribution=ConfidenceDistributionRead(
                    high_count=0, medium_count=0, low_count=0, average_confidence=None
                ),
                recent_executions=[],
                recent_activity=[],
                latest_recommendations=[],
                agent_catalog=catalog,
                server_budget_limits=bounds,
            )

        gov = ApprovalGovernanceService(
            settings=self.settings,
            session_factory=self.session_factory,
            research_manager=self.research_manager,
        )
        await gov.expire_stale_for_organizations(
            session, organization_ids=org_ids, recover_decided_awaiting=False
        )
        await session.commit()

        proj_counts_rows = (
            await session.execute(
                select(AutonomousResearchProject.status, func.count())
                .where(AutonomousResearchProject.organization_id.in_(org_ids))
                .group_by(AutonomousResearchProject.status)
            )
        ).all()
        proj_by_status = {str(st): int(cnt) for st, cnt in proj_counts_rows}
        active_projects = proj_by_status.get(AutonomousProjectStatus.ACTIVE.value, 0)
        archived_projects = proj_by_status.get(AutonomousProjectStatus.ARCHIVED.value, 0)

        exec_counts_rows = (
            await session.execute(
                select(ResearchExecution.status, func.count())
                .where(
                    ResearchExecution.organization_id.in_(org_ids),
                    ResearchExecution.workflow_version == PHASE10_WORKFLOW_VERSION,
                )
                .group_by(ResearchExecution.status)
            )
        ).all()
        exec_by_status = {str(st): int(cnt) for st, cnt in exec_counts_rows}
        active_execs = (
            exec_by_status.get(ResearchExecutionStatus.PENDING.value, 0)
            + exec_by_status.get(ResearchExecutionStatus.QUEUED.value, 0)
            + exec_by_status.get(ResearchExecutionStatus.RUNNING.value, 0)
        )

        pending_approvals = int(
            (
                await session.execute(
                    select(func.count())
                    .select_from(ResearchApproval)
                    .where(
                        ResearchApproval.organization_id.in_(org_ids),
                        ResearchApproval.status == ApprovalStatus.PENDING.value,
                    )
                )
            ).scalar_one()
        )

        qa_rows = (
            await session.execute(
                select(ResearchFinding.qa_status, func.count())
                .where(ResearchFinding.organization_id.in_(org_ids))
                .group_by(ResearchFinding.qa_status)
            )
        ).all()
        qa_map = {str(k): int(v) for k, v in qa_rows}

        class_rows = (
            await session.execute(
                select(ResearchFinding.classification, func.count())
                .where(ResearchFinding.organization_id.in_(org_ids))
                .group_by(ResearchFinding.classification)
            )
        ).all()
        by_class = {c.value: 0 for c in EvidenceClassification}
        for cls_name, cnt in class_rows:
            if str(cls_name) in by_class:
                by_class[str(cls_name)] = int(cnt)

        total_ev_links = int(
            (
                await session.execute(
                    select(func.count())
                    .select_from(ResearchEvidenceLink)
                    .where(ResearchEvidenceLink.organization_id.in_(org_ids))
                )
            ).scalar_one()
        )

        conf_agg = (
            await session.execute(
                select(
                    func.coalesce(
                        func.sum(
                            case(
                                (ResearchFinding.confidence_score >= Decimal("0.800"), 1),
                                else_=0,
                            )
                        ),
                        0,
                    ),
                    func.coalesce(
                        func.sum(
                            case(
                                (
                                    (ResearchFinding.confidence_score >= Decimal("0.500"))
                                    & (ResearchFinding.confidence_score < Decimal("0.800")),
                                    1,
                                ),
                                else_=0,
                            )
                        ),
                        0,
                    ),
                    func.coalesce(
                        func.sum(
                            case(
                                (ResearchFinding.confidence_score < Decimal("0.500"), 1),
                                else_=0,
                            )
                        ),
                        0,
                    ),
                    func.avg(ResearchFinding.confidence_score),
                ).where(ResearchFinding.organization_id.in_(org_ids))
            )
        ).one()
        high_c = int(conf_agg[0] or 0)
        med_c = int(conf_agg[1] or 0)
        low_c = int(conf_agg[2] or 0)
        avg_c = (
            Decimal(str(conf_agg[3])).quantize(Decimal("0.001"))
            if conf_agg[3] is not None
            else None
        )

        recent_execs = list(
            (
                await session.execute(
                    select(ResearchExecution)
                    .where(
                        ResearchExecution.organization_id.in_(org_ids),
                        ResearchExecution.workflow_version == PHASE10_WORKFLOW_VERSION,
                    )
                    .order_by(desc(ResearchExecution.created_at))
                    .limit(10)
                )
            )
            .scalars()
            .all()
        )

        exec_ids_for_events = [ex.id for ex in recent_execs]
        recent_events: list[AgentExecutionEvent] = []
        if exec_ids_for_events:
            recent_events = list(
                (
                    await session.execute(
                        select(AgentExecutionEvent)
                        .where(
                            AgentExecutionEvent.organization_id.in_(org_ids),
                            AgentExecutionEvent.execution_id.in_(exec_ids_for_events),
                        )
                        .order_by(desc(AgentExecutionEvent.created_at))
                        .limit(12)
                    )
                )
                .scalars()
                .all()
            )
            for ev in recent_events:
                if ev.details:
                    ev.details = sanitize_approval_payload(ev.details)

        latest_recs = list(
            (
                await session.execute(
                    select(ResearchRecommendation)
                    .options(selectinload(ResearchRecommendation.evidence_links))
                    .where(ResearchRecommendation.organization_id.in_(org_ids))
                    .order_by(desc(ResearchRecommendation.created_at))
                    .limit(8)
                )
            )
            .scalars()
            .all()
        )

        return AutonomousDashboardSummaryRead(
            organization_id=organization_id,
            total_projects=active_projects + archived_projects,
            active_projects=active_projects,
            archived_projects=archived_projects,
            active_executions=active_execs,
            paused_executions=exec_by_status.get(ResearchExecutionStatus.PAUSED.value, 0),
            awaiting_approval_executions=exec_by_status.get(
                ResearchExecutionStatus.AWAITING_APPROVAL.value, 0
            ),
            completed_executions=exec_by_status.get(ResearchExecutionStatus.COMPLETED.value, 0),
            partially_completed_executions=exec_by_status.get(
                ResearchExecutionStatus.PARTIALLY_COMPLETED.value, 0
            ),
            failed_executions=exec_by_status.get(ResearchExecutionStatus.FAILED.value, 0),
            cancelled_executions=exec_by_status.get(ResearchExecutionStatus.CANCELLED.value, 0),
            pending_approvals=pending_approvals,
            evidence_coverage=EvidenceCoverageStatsRead(
                total_findings=sum(qa_map.values()),
                verified_findings=qa_map.get("verified", 0),
                needs_review_findings=qa_map.get("needs_review", 0),
                rejected_findings=qa_map.get("rejected", 0),
                incomplete_findings=qa_map.get("incomplete", 0),
                total_evidence_links=total_ev_links,
                by_classification=by_class,
            ),
            confidence_distribution=ConfidenceDistributionRead(
                high_count=high_c,
                medium_count=med_c,
                low_count=low_c,
                average_confidence=avg_c,
            ),
            recent_executions=recent_execs,  # type: ignore[arg-type]
            recent_activity=recent_events,  # type: ignore[arg-type]
            latest_recommendations=latest_recs,  # type: ignore[arg-type]
            agent_catalog=catalog,
            server_budget_limits=bounds,
        )

    # ------------------------------------------------------------------
    # Project & Objective CRUD
    # ------------------------------------------------------------------

    async def create_project(
        self,
        session: AsyncSession,
        user: User,
        payload: AutonomousProjectCreateRequest,
    ) -> tuple[AutonomousResearchProject, ResearchObjective]:
        """Create a tenant-scoped AutonomousResearchProject and initial ResearchObjective."""
        await require_organization_membership(
            session,
            organization_id=payload.organization_id,
            user_id=user.id,
            allowed_roles=WRITE_ROLES,
        )
        slug = _slugify(payload.slug or payload.name)
        existing_slug = (
            await session.execute(
                select(AutonomousResearchProject).where(
                    AutonomousResearchProject.organization_id == payload.organization_id,
                    AutonomousResearchProject.slug == slug,
                )
            )
        ).scalar_one_or_none()
        if existing_slug is not None:
            if payload.slug:
                raise ConflictError(f"Project slug '{slug}' already exists in this organization.")
            slug = f"{slug[:110]}-{uuid4().hex[:6]}"

        markets = _clean_list(payload.target_markets, upper=True) or ["US"]
        competitors = _clean_list(payload.competitor_scope)
        categories = _clean_list(payload.product_categories)
        budget_json = _clamp_budget_overrides(
            payload.budget_limits,
            requested_agents=payload.requested_agents,
            require_separation_of_duties=payload.require_separation_of_duties,
        )

        proj = AutonomousResearchProject(
            organization_id=payload.organization_id,
            created_by_id=user.id,
            name=payload.name,
            slug=slug,
            description=payload.description.strip() if payload.description else None,
            status=AutonomousProjectStatus.ACTIVE.value,
            target_markets=markets,
            competitor_scope=competitors,
            product_categories=categories,
            require_plan_approval=payload.require_plan_approval,
            require_action_approval=payload.require_action_approval,
            default_budget_json=budget_json,
        )
        session.add(proj)
        await session.flush()

        obj = ResearchObjective(
            organization_id=payload.organization_id,
            autonomous_project_id=proj.id,
            created_by_id=user.id,
            version=1,
            title=payload.objective_title,
            objective_text=payload.objective_text,
            target_countries=markets,
            competitor_hints=competitors,
            product_categories=categories,
            research_depth=payload.research_depth.value,
            budget_limits_json=dict(budget_json),
            evidence_requirements_json={},
            is_active=True,
        )
        session.add(obj)
        await session.commit()
        await session.refresh(proj)
        await session.refresh(obj)
        return proj, obj

    async def list_projects(
        self,
        session: AsyncSession,
        user: User,
        *,
        organization_id: UUID | None = None,
        status: AutonomousProjectStatus | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[AutonomousResearchProject], int]:
        org_ids = await self._resolve_org_ids(session, user, organization_id=organization_id)
        if not org_ids:
            return [], 0
        stmt = select(AutonomousResearchProject).where(
            AutonomousResearchProject.organization_id.in_(org_ids)
        )
        cnt_stmt = (
            select(func.count())
            .select_from(AutonomousResearchProject)
            .where(AutonomousResearchProject.organization_id.in_(org_ids))
        )
        if status is not None:
            stmt = stmt.where(AutonomousResearchProject.status == status.value)
            cnt_stmt = cnt_stmt.where(AutonomousResearchProject.status == status.value)
        total = int((await session.execute(cnt_stmt)).scalar_one())
        rows = list(
            (
                await session.execute(
                    stmt.order_by(desc(AutonomousResearchProject.updated_at))
                    .limit(limit)
                    .offset(offset)
                )
            )
            .scalars()
            .all()
        )
        return rows, total

    async def get_project_detail(
        self,
        session: AsyncSession,
        user: User,
        project_id: UUID,
    ) -> dict[str, Any]:
        proj = await self._load_project_checked(session, user, project_id)
        objectives = list(
            (
                await session.execute(
                    select(ResearchObjective)
                    .where(ResearchObjective.autonomous_project_id == proj.id)
                    .order_by(desc(ResearchObjective.version))
                )
            )
            .scalars()
            .all()
        )
        active_obj = next(
            (o for o in objectives if o.is_active), objectives[0] if objectives else None
        )
        plans = list(
            (
                await session.execute(
                    select(ResearchExecutionPlan)
                    .where(ResearchExecutionPlan.autonomous_project_id == proj.id)
                    .order_by(desc(ResearchExecutionPlan.created_at))
                    .limit(20)
                )
            )
            .scalars()
            .all()
        )
        executions = list(
            (
                await session.execute(
                    select(ResearchExecution)
                    .where(
                        ResearchExecution.organization_id == proj.organization_id,
                        ResearchExecution.autonomous_project_id == proj.id,
                        ResearchExecution.workflow_version == PHASE10_WORKFLOW_VERSION,
                    )
                    .order_by(desc(ResearchExecution.created_at))
                    .limit(30)
                )
            )
            .scalars()
            .all()
        )
        pending_approvals_cnt = int(
            (
                await session.execute(
                    select(func.count())
                    .select_from(ResearchApproval)
                    .where(
                        ResearchApproval.organization_id == proj.organization_id,
                        ResearchApproval.autonomous_project_id == proj.id,
                        ResearchApproval.status == ApprovalStatus.PENDING.value,
                    )
                )
            ).scalar_one()
        )
        return {
            "project": proj,
            "active_objective": active_obj,
            "objectives": objectives,
            "plans": plans,
            "executions": executions,
            "pending_approvals_count": pending_approvals_cnt,
        }

    async def update_project(
        self,
        session: AsyncSession,
        user: User,
        project_id: UUID,
        payload: AutonomousProjectUpdateRequest,
    ) -> AutonomousResearchProject:
        proj = await self._load_project_checked(
            session, user, project_id, allowed_roles=WRITE_ROLES
        )
        if payload.name is not None:
            clean_name = payload.name.strip()
            if not clean_name:
                raise AppError(
                    "Project name cannot be blank.",
                    code="VALIDATION_ERROR",
                    status_code=422,
                )
            proj.name = clean_name
        if payload.description is not None:
            proj.description = payload.description.strip() or None
        if payload.target_markets is not None:
            markets = _clean_list(payload.target_markets, upper=True)
            if not markets:
                raise AppError(
                    "At least one market code is required.",
                    code="VALIDATION_ERROR",
                    status_code=422,
                )
            proj.target_markets = markets
        if payload.competitor_scope is not None:
            proj.competitor_scope = _clean_list(payload.competitor_scope)
        if payload.product_categories is not None:
            proj.product_categories = _clean_list(payload.product_categories)
        if payload.require_plan_approval is not None:
            proj.require_plan_approval = payload.require_plan_approval
        if payload.require_action_approval is not None:
            proj.require_action_approval = payload.require_action_approval

        merged_budget = dict(proj.default_budget_json or {})
        if (
            payload.budget_limits is not None
            or payload.requested_agents is not None
            or payload.require_separation_of_duties is not None
        ):
            patch_budget = _clamp_budget_overrides(
                payload.budget_limits,
                requested_agents=payload.requested_agents,
                require_separation_of_duties=payload.require_separation_of_duties,
            )
            merged_budget.update(patch_budget)
            proj.default_budget_json = merged_budget

        await session.commit()
        await session.refresh(proj)
        return proj

    async def archive_project(
        self,
        session: AsyncSession,
        user: User,
        project_id: UUID,
    ) -> AutonomousResearchProject:
        proj = await self._load_project_checked(
            session, user, project_id, allowed_roles=WRITE_ROLES
        )
        if proj.status == AutonomousProjectStatus.ARCHIVED.value:
            return proj
        active_cnt = int(
            (
                await session.execute(
                    select(func.count())
                    .select_from(ResearchExecution)
                    .where(
                        ResearchExecution.organization_id == proj.organization_id,
                        ResearchExecution.autonomous_project_id == proj.id,
                        ResearchExecution.status.in_(
                            [
                                ResearchExecutionStatus.PENDING.value,
                                ResearchExecutionStatus.QUEUED.value,
                                ResearchExecutionStatus.RUNNING.value,
                                ResearchExecutionStatus.AWAITING_APPROVAL.value,
                            ]
                        ),
                    )
                )
            ).scalar_one()
        )
        if active_cnt > 0:
            raise ConflictError(
                "Cannot archive project while active or awaiting-approval executions exist."
            )
        proj.status = AutonomousProjectStatus.ARCHIVED.value
        proj.archived_at = datetime.now(UTC)
        await session.commit()
        await session.refresh(proj)
        return proj

    async def upsert_objective(
        self,
        session: AsyncSession,
        user: User,
        project_id: UUID,
        payload: ResearchObjectiveUpsertRequest,
    ) -> ResearchObjective:
        """Persist a new active ResearchObjective version preserving prior objective history."""
        proj = await self._load_project_checked(
            session, user, project_id, allowed_roles=WRITE_ROLES
        )
        if proj.status == AutonomousProjectStatus.ARCHIVED.value:
            raise ConflictError("Cannot update objectives on an archived project.")

        existing_objs = list(
            (
                await session.execute(
                    select(ResearchObjective)
                    .where(ResearchObjective.autonomous_project_id == proj.id)
                    .order_by(desc(ResearchObjective.version))
                )
            )
            .scalars()
            .all()
        )
        max_ver = max((o.version for o in existing_objs), default=0)
        for old in existing_objs:
            old.is_active = False

        countries = _clean_list(payload.target_countries, upper=True) or list(proj.target_markets)
        hints = _clean_list(payload.competitor_hints)
        categories = _clean_list(payload.product_categories)
        budget_json = _clamp_budget_overrides(
            payload.budget_limits,
            requested_agents=payload.requested_agents,
        )

        new_obj = ResearchObjective(
            organization_id=proj.organization_id,
            autonomous_project_id=proj.id,
            created_by_id=user.id,
            version=max_ver + 1,
            title=payload.title,
            objective_text=payload.objective_text,
            target_countries=countries,
            competitor_hints=hints,
            product_categories=categories,
            research_depth=payload.research_depth.value,
            budget_limits_json=budget_json,
            evidence_requirements_json={},
            is_active=True,
        )
        session.add(new_obj)
        await session.commit()
        await session.refresh(new_obj)
        return new_obj

    # ------------------------------------------------------------------
    # Plan Generation & Approval
    # ------------------------------------------------------------------

    async def generate_execution_plan(
        self,
        session: AsyncSession,
        user: User,
        project_id: UUID,
        payload: ExecutionPlanGenerateRequest,
    ) -> ResearchExecutionPlan:
        """Preview and persist a conditional Agent-1 ResearchExecutionPlan before launching runs."""
        proj = await self._load_project_checked(
            session, user, project_id, allowed_roles=WRITE_ROLES
        )
        if proj.status == AutonomousProjectStatus.ARCHIVED.value:
            raise ConflictError("Cannot plan executions for an archived project.")

        obj: ResearchObjective | None = None
        if payload.objective_id is not None:
            obj = await session.get(ResearchObjective, payload.objective_id)
            if obj is None or obj.autonomous_project_id != proj.id:
                raise NotFoundError("Research objective not found in this project.")
        else:
            obj = (
                await session.execute(
                    select(ResearchObjective)
                    .where(
                        ResearchObjective.autonomous_project_id == proj.id,
                        ResearchObjective.is_active.is_(True),
                    )
                    .order_by(desc(ResearchObjective.version))
                )
            ).scalar_one_or_none()
            if obj is None:
                raise NotFoundError("No active research objective exists for this project.")

        depth = ResearchDepth(obj.research_depth)
        overrides = dict(proj.default_budget_json or {})
        overrides.update(dict(obj.budget_limits_json or {}))
        overrides.update(
            _clamp_budget_overrides(
                payload.budget_limits, requested_agents=payload.requested_agents
            )
        )
        req_agents = payload.requested_agents or overrides.get("requested_agents") or None

        selected_agents = select_relevant_agents(
            objective_text=obj.objective_text,
            requested_agents=list(req_agents) if req_agents else None,
            target_urls=payload.target_urls,
            research_depth=depth.value,
        )
        budget_obj = resolve_autonomous_budget(
            depth=depth, settings=self.settings, overrides=overrides
        )
        target_countries = list(obj.target_countries or proj.target_markets or ["US"])

        tool_ctx = self._tool_context(organization_id=proj.organization_id, user_id=user.id)
        sources = await list_available_sources(tool_ctx)
        market_cfg = await check_market_configuration(tool_ctx, target_countries)
        permitted = await list_permitted_org_connectors(tool_ctx, proj.organization_id)

        blueprint = build_deterministic_plan_blueprint(
            objective_text=obj.objective_text,
            selected_agents=selected_agents,
            target_countries=target_countries,
            target_urls=payload.target_urls,
            budget_obj=budget_obj,
            market_cfg=market_cfg,
            permitted=permitted,
            sources=sources,
        )

        needs_approval = bool(
            proj.require_plan_approval
            if payload.require_plan_approval is None
            else payload.require_plan_approval
        )
        if (
            self.settings.autonomous_approval_max_auto_tool_calls is not None
            and budget_obj.max_tool_calls
            > int(self.settings.autonomous_approval_max_auto_tool_calls)
        ):
            needs_approval = True

        max_ver = (
            await session.execute(
                select(func.max(ResearchExecutionPlan.version)).where(
                    ResearchExecutionPlan.objective_id == obj.id
                )
            )
        ).scalar_one_or_none()
        next_ver = int(max_ver or 0) + 1

        parent_id: UUID | None = None
        if payload.parent_plan_id is not None:
            parent_plan = await session.get(ResearchExecutionPlan, payload.parent_plan_id)
            if parent_plan is None or parent_plan.organization_id != proj.organization_id:
                raise NotFoundError("Parent execution plan not found in this organization.")
            parent_id = parent_plan.id

        plan_row = ResearchExecutionPlan(
            organization_id=proj.organization_id,
            autonomous_project_id=proj.id,
            objective_id=obj.id,
            parent_plan_id=parent_id,
            version=next_ver,
            interpreted_objective=str(blueprint["interpreted_objective"]),
            selected_agents=selected_agents,
            research_questions=list(blueprint["research_questions"]),
            required_evidence_types=list(blueprint["required_evidence_types"]),
            selected_sources=list(blueprint["selected_sources"]),
            planned_tasks=list(blueprint["planned_tasks"]),
            missing_information=list(blueprint["missing_information"]),
            estimated_cost_usd=budget_obj.max_cost_usd,
            estimated_duration_seconds=budget_obj.max_duration_seconds,
            requires_human_approval=needs_approval,
            approval_status=(
                PlanApprovalStatus.PENDING.value
                if needs_approval
                else PlanApprovalStatus.NOT_REQUIRED.value
            ),
            plan_hash=str(blueprint["plan_hash"]),
        )
        session.add(plan_row)
        await session.commit()
        await session.refresh(plan_row)
        return plan_row

    async def approve_plan(
        self,
        session: AsyncSession,
        user: User,
        plan_id: UUID,
        *,
        reason: str | None = None,
    ) -> ResearchExecutionPlan:
        """Explicitly approve a drafted ResearchExecutionPlan cleanly respecting SoD & RBAC."""
        plan = (
            await session.execute(
                select(ResearchExecutionPlan)
                .where(ResearchExecutionPlan.id == plan_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        ).scalar_one_or_none()
        if plan is None:
            raise NotFoundError("Research execution plan not found.")
        await require_organization_membership(
            session,
            organization_id=plan.organization_id,
            user_id=user.id,
            allowed_roles=WRITE_ROLES,
        )
        if plan.approval_status == PlanApprovalStatus.REJECTED.value:
            raise ConflictError("Rejected research execution plan cannot be approved.")
        if plan.approval_status == PlanApprovalStatus.APPROVED.value:
            return plan

        # Resolve any linked pending PLAN_SCOPE approval via Governance Service cleanly
        pending_app = (
            await session.execute(
                select(ResearchApproval).where(
                    ResearchApproval.organization_id == plan.organization_id,
                    ResearchApproval.approval_type == ApprovalType.PLAN_SCOPE.value,
                    ResearchApproval.subject_type == "research_execution_plan",
                    ResearchApproval.subject_id == plan.id,
                    ResearchApproval.status == ApprovalStatus.PENDING.value,
                )
            )
        ).scalar_one_or_none()
        if pending_app is not None:
            gov = ApprovalGovernanceService(
                settings=self.settings,
                session_factory=self.session_factory,
                research_manager=self.research_manager,
            )
            await gov.decide_approval(
                session,
                user,
                approval_id=pending_app.id,
                decision=ApprovalStatus.APPROVED,
                reason=reason or "Plan approved via workspace review.",
                auto_resume=True,
            )
            await session.refresh(plan)
            return plan

        plan.approval_status = PlanApprovalStatus.APPROVED.value
        await session.commit()
        await session.refresh(plan)
        return plan

    # ------------------------------------------------------------------
    # Executions, Trace, Findings & Evidence
    # ------------------------------------------------------------------

    async def start_execution(
        self,
        session: AsyncSession,
        user: User,
        project_id: UUID,
        payload: AutonomousExecutionStartRequest,
    ) -> ResearchExecution:
        """Validate policy, clamp budget to server bounds, create, and enqueue Phase 10 run."""
        proj = await self._load_project_checked(
            session, user, project_id, allowed_roles=WRITE_ROLES
        )
        if proj.status == AutonomousProjectStatus.ARCHIVED.value:
            raise ConflictError("Cannot launch research executions on an archived project.")

        obj: ResearchObjective | None = None
        if payload.objective_id is not None:
            obj = await session.get(ResearchObjective, payload.objective_id)
            if obj is None or obj.autonomous_project_id != proj.id:
                raise NotFoundError("Research objective not found in this project.")
        else:
            obj = (
                await session.execute(
                    select(ResearchObjective)
                    .where(
                        ResearchObjective.autonomous_project_id == proj.id,
                        ResearchObjective.is_active.is_(True),
                    )
                    .order_by(desc(ResearchObjective.version))
                )
            ).scalar_one_or_none()
        if obj is None:
            raise NotFoundError("No active research objective exists for this project.")

        plan_row: ResearchExecutionPlan | None = None
        if payload.execution_plan_id is not None:
            plan_row = await session.get(ResearchExecutionPlan, payload.execution_plan_id)
            if (
                plan_row is None
                or plan_row.organization_id != proj.organization_id
                or plan_row.autonomous_project_id != proj.id
            ):
                raise NotFoundError("Execution plan not found in this project.")

        depth = payload.research_depth or ResearchDepth(obj.research_depth)
        merged_budget: dict[str, Any] = {
            **dict(proj.default_budget_json or {}),
            **dict(obj.budget_limits_json or {}),
            **_clamp_budget_overrides(
                payload.budget_limits,
                requested_agents=payload.requested_agents,
            ),
        }
        exec_flags: dict[str, Any] = {
            "allow_live_collection": bool(payload.allow_live_collection),
        }
        if payload.require_plan_approval is not None:
            merged_budget["require_plan_approval"] = payload.require_plan_approval
            exec_flags["require_plan_approval"] = payload.require_plan_approval
        if payload.require_action_approval is not None:
            merged_budget["require_action_approval"] = payload.require_action_approval
            exec_flags["require_action_approval"] = payload.require_action_approval
        if payload.require_recommendation_approval is not None:
            merged_budget["require_recommendation_approval"] = (
                payload.require_recommendation_approval
            )
            exec_flags["require_recommendation_approval"] = payload.require_recommendation_approval
        if payload.require_budget_approval is not None:
            merged_budget["require_budget_approval"] = payload.require_budget_approval
            exec_flags["require_budget_approval"] = payload.require_budget_approval

        req_agents: list[str] = []
        if payload.requested_agents:
            req_agents = validate_selected_agents(payload.requested_agents)
        elif plan_row is not None and plan_row.selected_agents:
            req_agents = validate_selected_agents(plan_row.selected_agents)
        elif isinstance(merged_budget.get("requested_agents"), list):
            req_agents = validate_selected_agents(merged_budget["requested_agents"])

        target_countries = (
            _clean_list(payload.target_countries, upper=True)
            if payload.target_countries
            else list(obj.target_countries or proj.target_markets or ["US"])
        )
        categories_str = payload.category or (", ".join(obj.product_categories) or None)

        svc = AutonomousResearchService(
            settings=self.settings,
            session_factory=self.session_factory,
            job_manager=self._job_manager(),
            redis_client=self.research_manager.redis_client if self.research_manager else None,
        )
        exec_row = await svc.create_execution(
            session,
            organization_id=proj.organization_id,
            created_by_id=user.id,
            objective_text=obj.objective_text,
            autonomous_project_id=proj.id,
            objective_id=obj.id,
            category=categories_str[:120] if categories_str else None,
            brand_or_product=payload.brand_or_product,
            target_countries=target_countries,
            target_urls=payload.target_urls,
            research_depth=depth,
            budget_overrides=merged_budget,
            model_provider=payload.model_provider,
            model_name=payload.model_name,
            idempotency_key=payload.idempotency_key,
        )
        if plan_row is not None and exec_row.execution_plan_id is None:
            exec_row.execution_plan_id = plan_row.id
        if req_agents and not exec_row.selected_agents:
            exec_row.selected_agents = [
                k
                for k in req_agents
                if k not in {"research_planner", "evidence_qa", "research_synthesis"}
            ]
        if exec_row.qa_summary_payload is None:
            exec_row.qa_summary_payload = exec_flags
        await session.commit()
        await session.refresh(exec_row)

        if self.research_manager is not None:
            exec_row = await self.research_manager.enqueue_execution(session, exec_row)

        return exec_row

    async def list_executions(
        self,
        session: AsyncSession,
        user: User,
        *,
        organization_id: UUID | None = None,
        project_id: UUID | None = None,
        status: ResearchExecutionStatus | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[ResearchExecution], int]:
        org_ids = await self._resolve_org_ids(session, user, organization_id=organization_id)
        if not org_ids:
            return [], 0
        stmt = select(ResearchExecution).where(
            ResearchExecution.organization_id.in_(org_ids),
            ResearchExecution.workflow_version == PHASE10_WORKFLOW_VERSION,
        )
        cnt_stmt = (
            select(func.count())
            .select_from(ResearchExecution)
            .where(
                ResearchExecution.organization_id.in_(org_ids),
                ResearchExecution.workflow_version == PHASE10_WORKFLOW_VERSION,
            )
        )
        if project_id is not None:
            stmt = stmt.where(ResearchExecution.autonomous_project_id == project_id)
            cnt_stmt = cnt_stmt.where(ResearchExecution.autonomous_project_id == project_id)
        if status is not None:
            stmt = stmt.where(ResearchExecution.status == status.value)
            cnt_stmt = cnt_stmt.where(ResearchExecution.status == status.value)
        total = int((await session.execute(cnt_stmt)).scalar_one())
        rows = list(
            (
                await session.execute(
                    stmt.order_by(desc(ResearchExecution.created_at)).limit(limit).offset(offset)
                )
            )
            .scalars()
            .all()
        )
        return rows, total

    async def get_execution_detail(
        self,
        session: AsyncSession,
        user: User,
        execution_id: UUID,
    ) -> dict[str, Any]:
        exec_row = await self._load_execution_checked(session, user, execution_id)
        plan_row = (
            await session.get(ResearchExecutionPlan, exec_row.execution_plan_id)
            if exec_row.execution_plan_id is not None
            else None
        )
        f_cnt = int(
            (
                await session.execute(
                    select(func.count())
                    .select_from(ResearchFinding)
                    .where(ResearchFinding.execution_id == exec_row.id)
                )
            ).scalar_one()
        )
        ev_cnt = int(
            (
                await session.execute(
                    select(func.count())
                    .select_from(ResearchEvidenceLink)
                    .where(ResearchEvidenceLink.execution_id == exec_row.id)
                )
            ).scalar_one()
        )
        rec_cnt = int(
            (
                await session.execute(
                    select(func.count())
                    .select_from(ResearchRecommendation)
                    .where(ResearchRecommendation.execution_id == exec_row.id)
                )
            ).scalar_one()
        )
        app_cnt = int(
            (
                await session.execute(
                    select(func.count())
                    .select_from(ResearchApproval)
                    .where(
                        ResearchApproval.execution_id == exec_row.id,
                        ResearchApproval.status == ApprovalStatus.PENDING.value,
                    )
                )
            ).scalar_one()
        )
        rep_row = (
            await session.execute(
                select(AutonomousResearchReport)
                .where(AutonomousResearchReport.execution_id == exec_row.id)
                .order_by(desc(AutonomousResearchReport.created_at))
                .limit(1)
            )
        ).scalar_one_or_none()
        return {
            "execution": exec_row,
            "plan": plan_row,
            "findings_count": f_cnt,
            "evidence_links_count": ev_cnt,
            "recommendations_count": rec_cnt,
            "pending_approvals_count": app_cnt,
            "report_id": rep_row.id if rep_row is not None else None,
        }

    async def get_execution_trace(
        self,
        session: AsyncSession,
        user: User,
        execution_id: UUID,
    ) -> tuple[ResearchExecution, list[AgentRun], list[AgentExecutionEvent]]:
        exec_row = await self._load_execution_checked(session, user, execution_id)
        runs = list(
            (
                await session.execute(
                    select(AgentRun)
                    .where(
                        AgentRun.organization_id == exec_row.organization_id,
                        AgentRun.execution_id == exec_row.id,
                    )
                    .order_by(AgentRun.created_at.asc())
                )
            )
            .scalars()
            .all()
        )
        for run in runs:
            if run.output_summary:
                run.output_summary = sanitize_approval_payload(run.output_summary)
        events = list(
            (
                await session.execute(
                    select(AgentExecutionEvent)
                    .where(
                        AgentExecutionEvent.organization_id == exec_row.organization_id,
                        AgentExecutionEvent.execution_id == exec_row.id,
                    )
                    .order_by(AgentExecutionEvent.created_at.asc())
                    .limit(300)
                )
            )
            .scalars()
            .all()
        )
        for ev in events:
            if ev.details:
                ev.details = sanitize_approval_payload(ev.details)
        return exec_row, runs, events

    async def list_execution_findings(
        self,
        session: AsyncSession,
        user: User,
        execution_id: UUID,
        *,
        classification: EvidenceClassification | None = None,
        category: str | None = None,
        qa_status: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[ResearchFinding], int]:
        exec_row = await self._load_execution_checked(session, user, execution_id)
        stmt = (
            select(ResearchFinding)
            .options(selectinload(ResearchFinding.evidence_links))
            .where(
                ResearchFinding.organization_id == exec_row.organization_id,
                ResearchFinding.execution_id == exec_row.id,
            )
        )
        cnt_stmt = (
            select(func.count())
            .select_from(ResearchFinding)
            .where(
                ResearchFinding.organization_id == exec_row.organization_id,
                ResearchFinding.execution_id == exec_row.id,
            )
        )
        if classification is not None:
            stmt = stmt.where(ResearchFinding.classification == classification.value)
            cnt_stmt = cnt_stmt.where(ResearchFinding.classification == classification.value)
        if category:
            stmt = stmt.where(ResearchFinding.finding_category == category)
            cnt_stmt = cnt_stmt.where(ResearchFinding.finding_category == category)
        if qa_status:
            stmt = stmt.where(ResearchFinding.qa_status == qa_status)
            cnt_stmt = cnt_stmt.where(ResearchFinding.qa_status == qa_status)
        total = int((await session.execute(cnt_stmt)).scalar_one())
        rows = list(
            (
                await session.execute(
                    stmt.order_by(ResearchFinding.created_at.asc()).limit(limit).offset(offset)
                )
            )
            .scalars()
            .all()
        )
        return rows, total

    async def list_execution_evidence(
        self,
        session: AsyncSession,
        user: User,
        execution_id: UUID,
        *,
        source_type: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[ResearchEvidenceLink], int]:
        exec_row = await self._load_execution_checked(session, user, execution_id)
        stmt = select(ResearchEvidenceLink).where(
            ResearchEvidenceLink.organization_id == exec_row.organization_id,
            ResearchEvidenceLink.execution_id == exec_row.id,
        )
        cnt_stmt = (
            select(func.count())
            .select_from(ResearchEvidenceLink)
            .where(
                ResearchEvidenceLink.organization_id == exec_row.organization_id,
                ResearchEvidenceLink.execution_id == exec_row.id,
            )
        )
        if source_type:
            stmt = stmt.where(ResearchEvidenceLink.source_type == source_type)
            cnt_stmt = cnt_stmt.where(ResearchEvidenceLink.source_type == source_type)
        total = int((await session.execute(cnt_stmt)).scalar_one())
        rows = list(
            (
                await session.execute(
                    stmt.order_by(ResearchEvidenceLink.created_at.asc()).limit(limit).offset(offset)
                )
            )
            .scalars()
            .all()
        )
        return rows, total

    # ------------------------------------------------------------------
    # Recommendations & Decision
    # ------------------------------------------------------------------

    async def list_recommendations(
        self,
        session: AsyncSession,
        user: User,
        *,
        organization_id: UUID | None = None,
        execution_id: UUID | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[ResearchRecommendation], int]:
        if execution_id is not None:
            exec_row = await self._load_execution_checked(session, user, execution_id)
            org_ids = [exec_row.organization_id]
        else:
            org_ids = await self._resolve_org_ids(session, user, organization_id=organization_id)
        if not org_ids:
            return [], 0
        stmt = (
            select(ResearchRecommendation)
            .options(selectinload(ResearchRecommendation.evidence_links))
            .where(ResearchRecommendation.organization_id.in_(org_ids))
        )
        cnt_stmt = (
            select(func.count())
            .select_from(ResearchRecommendation)
            .where(ResearchRecommendation.organization_id.in_(org_ids))
        )
        if execution_id is not None:
            stmt = stmt.where(ResearchRecommendation.execution_id == execution_id)
            cnt_stmt = cnt_stmt.where(ResearchRecommendation.execution_id == execution_id)
        total = int((await session.execute(cnt_stmt)).scalar_one())
        rows = list(
            (
                await session.execute(
                    stmt.order_by(desc(ResearchRecommendation.created_at))
                    .limit(limit)
                    .offset(offset)
                )
            )
            .scalars()
            .all()
        )
        return rows, total

    async def decide_recommendation(
        self,
        session: AsyncSession,
        user: User,
        *,
        recommendation_id: UUID,
        decision: str,
        reason: str | None = None,
    ) -> ResearchRecommendation:
        rec = (
            await session.execute(
                select(ResearchRecommendation)
                .options(selectinload(ResearchRecommendation.evidence_links))
                .where(ResearchRecommendation.id == recommendation_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        ).scalar_one_or_none()
        if rec is None:
            raise NotFoundError("Research recommendation not found.")
        await require_organization_membership(
            session,
            organization_id=rec.organization_id,
            user_id=user.id,
            allowed_roles=WRITE_ROLES,
        )

        # Do not permit bypassing an active blocking HITL approval request
        blocking_approval = (
            await session.execute(
                select(ResearchApproval).where(
                    ResearchApproval.organization_id == rec.organization_id,
                    ResearchApproval.execution_id == rec.execution_id,
                    ResearchApproval.status == ApprovalStatus.PENDING.value,
                    ResearchApproval.approval_type.in_(
                        [
                            ApprovalType.STRATEGIC_RECOMMENDATION.value,
                            ApprovalType.CONSEQUENTIAL_ACTION.value,
                        ]
                    ),
                )
            )
        ).scalar_one_or_none()
        if blocking_approval is not None:
            raise ConflictError(
                f"Recommendation gated by pending approval '{blocking_approval.id}'. "
                "Decide the approval request in Approval Inbox instead."
            )

        now = datetime.now(UTC)
        target_status = (
            RecommendationApprovalStatus.APPROVED.value
            if decision == "approved"
            else RecommendationApprovalStatus.REJECTED.value
        )
        rec.approval_status = target_status
        if target_status == RecommendationApprovalStatus.APPROVED.value:
            rec.applied_at = now
            rec.applied_result_json = {
                "decided_by_id": str(user.id),
                "decision": target_status,
                "reason": reason,
                "decided_at": now.isoformat(),
            }
        else:
            rec.applied_at = None
            rec.applied_result_json = {
                "decided_by_id": str(user.id),
                "decision": target_status,
                "reason": reason,
                "decided_at": now.isoformat(),
            }

        await record_audit_event(
            session,
            organization_id=rec.organization_id,
            execution_id=rec.execution_id,
            event_type=EVENT_APPROVAL_APPROVED if decision == "approved" else "approval_rejected",
            message=f"Recommendation '{rec.title}' {target_status} by user {user.id}.",
            details={"recommendation_id": str(rec.id), "reason": reason},
        )
        await session.commit()
        await session.refresh(rec)
        return rec

    # ------------------------------------------------------------------
    # Consolidated Reports & Exports (JSON / PDF)
    # ------------------------------------------------------------------

    async def create_or_get_report(
        self,
        session: AsyncSession,
        user: User,
        execution_id: UUID,
    ) -> AutonomousResearchReport:
        """Return existing consolidated report or synthesize from verified DB findings/recs."""
        exec_row = await self._load_execution_checked(
            session, user, execution_id, allowed_roles=WRITE_ROLES
        )
        existing = (
            await session.execute(
                select(AutonomousResearchReport)
                .where(
                    AutonomousResearchReport.organization_id == exec_row.organization_id,
                    AutonomousResearchReport.execution_id == exec_row.id,
                )
                .order_by(desc(AutonomousResearchReport.created_at))
                .limit(1)
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing

        allowed_terminal = {
            ResearchExecutionStatus.COMPLETED.value,
            ResearchExecutionStatus.PARTIALLY_COMPLETED.value,
        }
        if exec_row.status not in allowed_terminal:
            raise ConflictError(
                f"Cannot generate report while execution is in status '{exec_row.status}'."
            )

        proj_id = exec_row.autonomous_project_id
        if proj_id is None:
            gov = ApprovalGovernanceService(
                settings=self.settings,
                session_factory=self.session_factory,
                research_manager=self.research_manager,
            )
            proj_id = await gov.ensure_project_for_execution(
                session,
                organization_id=exec_row.organization_id,
                execution=exec_row,
                created_by_id=user.id,
            )

        findings = list(
            (
                await session.execute(
                    select(ResearchFinding).where(ResearchFinding.execution_id == exec_row.id)
                )
            )
            .scalars()
            .all()
        )
        recs = list(
            (
                await session.execute(
                    select(ResearchRecommendation).where(
                        ResearchRecommendation.execution_id == exec_row.id
                    )
                )
            )
            .scalars()
            .all()
        )
        by_cls = {c.value: 0 for c in EvidenceClassification}
        for f in findings:
            if f.qa_status != "rejected" and f.classification in by_cls:
                by_cls[f.classification] += 1

        avg_conf = (
            (
                sum(
                    (f.confidence_score for f in findings if f.qa_status != "rejected"),
                    Decimal("0"),
                )
                / Decimal(max(1, sum(1 for f in findings if f.qa_status != "rejected")))
            ).quantize(Decimal("0.001"))
            if any(f.qa_status != "rejected" for f in findings)
            else Decimal("0.000")
        )
        limitations = [
            f"{f.title}: {f.claim_text}"
            for f in findings
            if f.classification == EvidenceClassification.ASSUMPTION.value
            or f.qa_status != "verified"
        ][:12]
        if not findings:
            limitations.append("No verified domain findings were recorded for this execution.")

        report = AutonomousResearchReport(
            organization_id=exec_row.organization_id,
            autonomous_project_id=proj_id,
            execution_id=exec_row.id,
            title=f"Autonomous Decision Report: {exec_row.objective[:220]}",
            executive_summary=(
                f"Consolidated {sum(by_cls.values())} non-rejected findings and "
                f"{len(recs)} strategic recommendations for markets: "
                f"{', '.join(exec_row.target_countries or ['US'])}."
            ),
            methodology=(
                "Conditional 9-agent LangGraph research with deterministic "
                "Phase 4/6/7/9 analytics, strict 4-class taxonomy, and Agent 8 QA."
            ),
            fact_count=by_cls[EvidenceClassification.OBSERVED_FACT.value],
            calculated_count=by_cls[EvidenceClassification.CALCULATED_RESULT.value],
            assumption_count=by_cls[EvidenceClassification.ASSUMPTION.value],
            interpretation_count=by_cls[EvidenceClassification.AI_INTERPRETATION.value],
            sections_json={
                "selected_agents": list(exec_row.selected_agents or []),
                "recommendations_count": len(recs),
            },
            limitations_json=limitations,
            confidence_breakdown={
                "average_confidence": str(avg_conf),
                "verified_findings_count": sum(1 for f in findings if f.qa_status == "verified"),
            },
        )
        session.add(report)
        await session.commit()
        await session.refresh(report)
        return report

    async def list_reports(
        self,
        session: AsyncSession,
        user: User,
        *,
        organization_id: UUID | None = None,
        project_id: UUID | None = None,
        execution_id: UUID | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[AutonomousResearchReport], int]:
        org_ids = await self._resolve_org_ids(session, user, organization_id=organization_id)
        if not org_ids:
            return [], 0
        stmt = select(AutonomousResearchReport).where(
            AutonomousResearchReport.organization_id.in_(org_ids)
        )
        cnt_stmt = (
            select(func.count())
            .select_from(AutonomousResearchReport)
            .where(AutonomousResearchReport.organization_id.in_(org_ids))
        )
        if project_id is not None:
            stmt = stmt.where(AutonomousResearchReport.autonomous_project_id == project_id)
            cnt_stmt = cnt_stmt.where(AutonomousResearchReport.autonomous_project_id == project_id)
        if execution_id is not None:
            stmt = stmt.where(AutonomousResearchReport.execution_id == execution_id)
            cnt_stmt = cnt_stmt.where(AutonomousResearchReport.execution_id == execution_id)
        total = int((await session.execute(cnt_stmt)).scalar_one())
        rows = list(
            (
                await session.execute(
                    stmt.order_by(desc(AutonomousResearchReport.created_at))
                    .limit(limit)
                    .offset(offset)
                )
            )
            .scalars()
            .all()
        )
        return rows, total

    async def get_report_detail(
        self,
        session: AsyncSession,
        user: User,
        report_id: UUID,
    ) -> AutonomousResearchReport:
        report = (
            await session.execute(
                select(AutonomousResearchReport).where(AutonomousResearchReport.id == report_id)
            )
        ).scalar_one_or_none()
        if report is None:
            raise NotFoundError("Autonomous research report not found.")
        await require_organization_membership(
            session, organization_id=report.organization_id, user_id=user.id
        )
        return report

    async def export_report(
        self,
        session: AsyncSession,
        user: User,
        *,
        report_id: UUID,
        export_format: str,
    ) -> tuple[bytes | str, str, str]:
        """Export an AutonomousResearchReport cleanly as JSON or paginated ReportLab PDF."""
        report = await self.get_report_detail(session, user, report_id)
        exec_row = await session.get(ResearchExecution, report.execution_id)

        findings = list(
            (
                await session.execute(
                    select(ResearchFinding)
                    .where(ResearchFinding.execution_id == report.execution_id)
                    .order_by(ResearchFinding.created_at.asc())
                )
            )
            .scalars()
            .all()
        )
        evidence_links = list(
            (
                await session.execute(
                    select(ResearchEvidenceLink)
                    .where(ResearchEvidenceLink.execution_id == report.execution_id)
                    .order_by(ResearchEvidenceLink.created_at.asc())
                )
            )
            .scalars()
            .all()
        )
        recs = list(
            (
                await session.execute(
                    select(ResearchRecommendation)
                    .where(ResearchRecommendation.execution_id == report.execution_id)
                    .order_by(ResearchRecommendation.created_at.asc())
                )
            )
            .scalars()
            .all()
        )
        approvals = list(
            (
                await session.execute(
                    select(ResearchApproval)
                    .where(ResearchApproval.execution_id == report.execution_id)
                    .order_by(ResearchApproval.created_at.asc())
                )
            )
            .scalars()
            .all()
        )

        bundle: dict[str, Any] = {
            "report": report,
            "objective_summary": exec_row.objective if exec_row is not None else None,
            "markets": list(exec_row.target_countries or []) if exec_row is not None else [],
            "findings": [
                {
                    "id": str(f.id),
                    "agent_name": f.agent_name,
                    "finding_category": f.finding_category,
                    "classification": f.classification,
                    "title": f.title,
                    "claim_text": f.claim_text,
                    "market_code": f.market_code,
                    "currency_code": f.currency_code,
                    "confidence_score": str(f.confidence_score),
                    "freshness_status": f.freshness_status,
                    "qa_status": f.qa_status,
                }
                for f in findings
            ],
            "evidence_links": [
                {
                    "id": str(ev.id),
                    "connector_key": ev.connector_key,
                    "source_type": ev.source_type,
                    "source_url": ev.source_url,
                    "market_code": ev.market_code,
                    "currency_code": ev.currency_code,
                    "evidence_excerpt": ev.evidence_excerpt,
                    "collected_at": ev.collected_at.isoformat(),
                    "observed_at": ev.observed_at.isoformat() if ev.observed_at else None,
                    "simulation_run_id": str(ev.simulation_run_id)
                    if ev.simulation_run_id
                    else None,
                    "forecast_run_id": str(ev.forecast_run_id) if ev.forecast_run_id else None,
                }
                for ev in evidence_links
            ],
            "recommendations": [
                {
                    "id": str(r.id),
                    "title": r.title,
                    "action_summary": r.action_summary,
                    "rationale": r.rationale,
                    "priority": r.priority,
                    "approval_status": r.approval_status,
                    "confidence_score": str(r.confidence_score),
                    "expected_tradeoffs": list(r.expected_tradeoffs or []),
                    "risks": list(r.risks or []),
                    "simulation_run_id": str(r.simulation_run_id) if r.simulation_run_id else None,
                    "forecast_run_id": str(r.forecast_run_id) if r.forecast_run_id else None,
                }
                for r in recs
            ],
            "approvals": [
                {
                    "id": str(a.id),
                    "approval_type": a.approval_type,
                    "status": a.status,
                    "summary": a.summary,
                    "decision_reason": a.decision_reason,
                    "decided_at": a.decided_at.isoformat() if a.decided_at else None,
                }
                for a in approvals
            ],
        }

        fname_base = safe_export_filename(report.title, str(report.id))
        fmt = export_format.strip().lower()
        if fmt == "pdf":
            return (
                render_autonomous_report_pdf(bundle),
                "application/pdf",
                f"{fname_base}.pdf",
            )
        if fmt == "json":
            return (
                build_autonomous_report_json_payload(bundle),
                "application/json",
                f"{fname_base}.json",
            )
        raise AppError(
            "Unsupported export format; expected 'json' or 'pdf'.",
            code="VALIDATION_ERROR",
            status_code=422,
        )
