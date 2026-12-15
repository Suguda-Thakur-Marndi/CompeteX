"""Application service layer for Phase 3 autonomous research orchestration & queries."""

from __future__ import annotations

from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.config import resolve_execution_budget
from app.core.exceptions import NotFoundError
from app.jobs.research_manager import ResearchExecutionManager
from app.models.agent_research import (
    InsightType,
    QAStatus,
    ResearchExecution,
    ResearchExecutionStatus,
)
from app.models.membership import OrganizationRole
from app.models.user import User
from app.repositories.agent_research import (
    ResearchExecutionRepository,
    ResearchResultsRepository,
)
from app.repositories.organization import OrganizationRepository
from app.repositories.research_project import ResearchProjectRepository
from app.schemas.agent_research import (
    AgentActivityResponse,
    AgentExecutionEventRead,
    AgentResearchCreate,
    AgentRunRead,
    DiscoveredCompetitorRead,
    MarketInsightRead,
    ProductMatchRead,
    ResearchEvidenceReferenceRead,
    ResearchExecutionDetailRead,
    ResearchExecutionRead,
    ResearchPlanRead,
)
from app.services.common import require_organization_membership

WRITE_ROLES = {OrganizationRole.OWNER, OrganizationRole.ADMIN, OrganizationRole.MEMBER}


class AgentResearchService:
    """Enforces multi-tenant RBAC and exposes Phase 3 research operations."""

    def __init__(
        self,
        session: AsyncSession,
        *,
        research_manager: ResearchExecutionManager,
    ) -> None:
        self.session = session
        self.research_manager = research_manager
        self.exec_repo = ResearchExecutionRepository(session)
        self.results_repo = ResearchResultsRepository(session)
        self.org_repo = OrganizationRepository(session)
        self.project_repo = ResearchProjectRepository(session)

    async def start_research(
        self,
        user: User,
        payload: AgentResearchCreate,
    ) -> ResearchExecutionRead:
        await require_organization_membership(
            self.session,
            organization_id=payload.organization_id,
            user_id=user.id,
            allowed_roles=WRITE_ROLES,
        )

        if payload.idempotency_key:
            existing = await self.exec_repo.get_by_idempotency_key(
                organization_id=payload.organization_id,
                idempotency_key=payload.idempotency_key,
            )
            if existing is not None:
                return ResearchExecutionRead.model_validate(existing)

        if payload.project_id is not None:
            project = await self.project_repo.get_by_id(payload.project_id)
            if project is None or project.organization_id != payload.organization_id:
                raise NotFoundError("Research project not found in organization")

        budget = resolve_execution_budget(
            depth=payload.research_depth,
            settings=self.research_manager.settings,
            max_duration_seconds=payload.max_duration_seconds,
            max_iterations=payload.max_iterations,
            max_collection_tasks=payload.max_collection_tasks,
            max_tokens=payload.max_tokens,
            max_cost_usd=payload.max_cost_usd,
        )

        execution_id = uuid4()
        execution = await self.exec_repo.create(
            id=execution_id,
            organization_id=payload.organization_id,
            project_id=payload.project_id,
            created_by_id=user.id,
            objective=payload.objective,
            category=payload.category,
            brand_or_product=payload.brand_or_product,
            target_countries=payload.target_countries,
            research_depth=payload.research_depth.value,
            target_urls=payload.target_urls,
            status=ResearchExecutionStatus.PENDING.value,
            current_node="queued",
            progress_percent=0,
            langgraph_thread_id=str(execution_id),
            checkpoint_ns="",
            model_provider=payload.model_provider,
            model_name=payload.model_name,
            max_duration_seconds=budget.max_duration_seconds,
            max_iterations=budget.max_iterations,
            max_collection_tasks=budget.max_collection_tasks,
            max_retries=budget.max_retries,
            max_tokens=budget.max_tokens,
            max_cost_usd=budget.max_cost_usd,
            follow_up_interval_hours=payload.follow_up_interval_hours,
            idempotency_key=payload.idempotency_key,
        )
        enqueued = await self.research_manager.enqueue_execution(self.session, execution)
        return ResearchExecutionRead.model_validate(enqueued)

    async def list_executions(
        self,
        user: User,
        *,
        organization_id: UUID | None = None,
        project_id: UUID | None = None,
        status: ResearchExecutionStatus | None = None,
    ) -> list[ResearchExecutionRead]:
        org_ids = await self._resolve_org_scope(user, organization_id)
        rows = await self.exec_repo.list_for_organizations(
            org_ids,
            project_id=project_id,
            status=status,
        )
        return [ResearchExecutionRead.model_validate(row) for row in rows]

    async def get_execution_detail(
        self,
        user: User,
        research_id: UUID,
    ) -> ResearchExecutionDetailRead:
        execution = await self._load_authorized_execution(
            user,
            research_id,
            include_details=True,
        )
        base = ResearchExecutionRead.model_validate(execution)
        matches = [
            ProductMatchRead(
                id=m.id,
                execution_id=m.execution_id,
                primary_product_id=m.primary_product_id,
                matched_product_id=m.matched_product_id,
                primary_product_title=m.primary_product.title if m.primary_product else None,
                matched_product_title=m.matched_product.title if m.matched_product else None,
                match_confidence=m.match_confidence,
                validation_status=m.validation_status,
                qa_status=m.qa_status,
                matched_identifiers=m.matched_identifiers,
                differences=m.differences,
                matching_explanation=m.matching_explanation,
                created_at=m.created_at,
            )
            for m in execution.product_matches
        ]
        return ResearchExecutionDetailRead(
            **base.model_dump(),
            review_summary_payload=execution.review_summary_payload,
            pricing_summary_payload=execution.pricing_summary_payload,
            qa_summary_payload=execution.qa_summary_payload,
            plan=ResearchPlanRead.model_validate(execution.plan) if execution.plan else None,
            agent_runs=[AgentRunRead.model_validate(r) for r in execution.agent_runs],
            events=[AgentExecutionEventRead.model_validate(e) for e in execution.events],
            discovered_competitors=[
                DiscoveredCompetitorRead.model_validate(c) for c in execution.discovered_competitors
            ],
            product_matches=matches,
            insights=[MarketInsightRead.model_validate(i) for i in execution.insights],
            evidence_references=[
                ResearchEvidenceReferenceRead.model_validate(ev)
                for ev in execution.evidence_references
            ],
        )

    async def cancel_execution(
        self,
        user: User,
        research_id: UUID,
    ) -> ResearchExecutionRead:
        execution = await self._load_authorized_execution(
            user,
            research_id,
            allowed_roles=WRITE_ROLES,
        )
        cancelled = await self.research_manager.cancel_execution(self.session, execution)
        return ResearchExecutionRead.model_validate(cancelled)

    async def resume_execution(
        self,
        user: User,
        research_id: UUID,
    ) -> ResearchExecutionRead:
        execution = await self._load_authorized_execution(
            user,
            research_id,
            allowed_roles=WRITE_ROLES,
        )
        resumed = await self.research_manager.resume_execution(self.session, execution)
        return ResearchExecutionRead.model_validate(resumed)

    async def get_agent_activity(
        self,
        user: User,
        research_id: UUID,
    ) -> AgentActivityResponse:
        execution = await self._load_authorized_execution(user, research_id)
        runs = await self.exec_repo.list_agent_runs(execution.id)
        events = await self.exec_repo.list_events(execution.id)
        return AgentActivityResponse(
            execution_id=execution.id,
            status=ResearchExecutionStatus(execution.status),
            current_node=execution.current_node,
            progress_percent=execution.progress_percent,
            agent_runs=[AgentRunRead.model_validate(r) for r in runs],
            events=[AgentExecutionEventRead.model_validate(e) for e in events],
        )

    async def list_insights(
        self,
        user: User,
        research_id: UUID,
        *,
        insight_type: InsightType | None = None,
        qa_status: QAStatus | None = None,
    ) -> list[MarketInsightRead]:
        execution = await self._load_authorized_execution(user, research_id)
        rows = await self.results_repo.list_insights(
            organization_ids=[execution.organization_id],
            execution_id=execution.id,
            insight_type=insight_type.value if insight_type else None,
            qa_status=qa_status.value if qa_status else None,
        )
        return [MarketInsightRead.model_validate(row) for row in rows]

    async def list_evidence(
        self,
        user: User,
        research_id: UUID,
    ) -> list[ResearchEvidenceReferenceRead]:
        execution = await self._load_authorized_execution(user, research_id)
        rows = await self.results_repo.list_evidence_references(
            organization_id=execution.organization_id,
            execution_id=execution.id,
        )
        return [ResearchEvidenceReferenceRead.model_validate(row) for row in rows]

    async def list_org_competitors(
        self,
        user: User,
        *,
        organization_id: UUID | None = None,
        execution_id: UUID | None = None,
    ) -> list[DiscoveredCompetitorRead]:
        org_ids = await self._resolve_org_scope(user, organization_id)
        rows = await self.results_repo.list_discovered_competitors(
            organization_ids=org_ids,
            execution_id=execution_id,
        )
        return [DiscoveredCompetitorRead.model_validate(row) for row in rows]

    async def list_org_insights(
        self,
        user: User,
        *,
        organization_id: UUID | None = None,
        insight_type: InsightType | None = None,
    ) -> list[MarketInsightRead]:
        org_ids = await self._resolve_org_scope(user, organization_id)
        rows = await self.results_repo.list_insights(
            organization_ids=org_ids,
            insight_type=insight_type.value if insight_type else None,
        )
        return [MarketInsightRead.model_validate(row) for row in rows]

    async def verify_stream_access(self, user: User, research_id: UUID) -> ResearchExecution:
        return await self._load_authorized_execution(user, research_id)

    async def _load_authorized_execution(
        self,
        user: User,
        research_id: UUID,
        *,
        include_details: bool = False,
        allowed_roles: set[OrganizationRole] | None = None,
    ) -> ResearchExecution:
        execution = await self.exec_repo.get_by_id(research_id, include_details=include_details)
        if execution is None:
            raise NotFoundError("Research execution not found")
        await require_organization_membership(
            self.session,
            organization_id=execution.organization_id,
            user_id=user.id,
            allowed_roles=allowed_roles,
        )
        return execution

    async def _resolve_org_scope(
        self,
        user: User,
        organization_id: UUID | None,
    ) -> list[UUID]:
        if organization_id is not None:
            await require_organization_membership(
                self.session,
                organization_id=organization_id,
                user_id=user.id,
            )
            return [organization_id]
        rows = await self.org_repo.list_for_user(user.id)
        return [org.id for org, _ in rows]
