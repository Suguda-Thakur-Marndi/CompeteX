"""Async PostgreSQL repositories for Phase 3 autonomous research persistence."""

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import delete, desc, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.agent_research import (
    AgentExecutionEvent,
    AgentRun,
    DiscoveredCompetitor,
    MarketInsight,
    ProductMatchResult,
    ResearchEvidenceReference,
    ResearchExecution,
    ResearchExecutionStatus,
    ResearchPlanRecord,
)


class ResearchExecutionRepository:
    """Queries and persistence for ResearchExecution, plans, agent runs, and events."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_id(
        self,
        execution_id: UUID,
        *,
        include_details: bool = False,
    ) -> ResearchExecution | None:
        stmt = select(ResearchExecution).where(ResearchExecution.id == execution_id)
        if include_details:
            stmt = stmt.options(
                selectinload(ResearchExecution.plan),
                selectinload(ResearchExecution.agent_runs),
                selectinload(ResearchExecution.events),
                selectinload(ResearchExecution.discovered_competitors),
                selectinload(ResearchExecution.product_matches).selectinload(
                    ProductMatchResult.primary_product
                ),
                selectinload(ResearchExecution.product_matches).selectinload(
                    ProductMatchResult.matched_product
                ),
                selectinload(ResearchExecution.insights),
                selectinload(ResearchExecution.evidence_references),
            )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_idempotency_key(
        self,
        *,
        organization_id: UUID,
        idempotency_key: str,
    ) -> ResearchExecution | None:
        stmt = select(ResearchExecution).where(
            ResearchExecution.organization_id == organization_id,
            ResearchExecution.idempotency_key == idempotency_key,
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_for_organizations(
        self,
        organization_ids: list[UUID],
        *,
        project_id: UUID | None = None,
        status: ResearchExecutionStatus | None = None,
        limit: int = 50,
    ) -> list[ResearchExecution]:
        if not organization_ids:
            return []
        stmt = select(ResearchExecution).where(
            ResearchExecution.organization_id.in_(organization_ids)
        )
        if project_id is not None:
            stmt = stmt.where(ResearchExecution.project_id == project_id)
        if status is not None:
            stmt = stmt.where(ResearchExecution.status == status.value)
        stmt = stmt.order_by(desc(ResearchExecution.created_at)).limit(limit)
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def list_recoverable_executions(self) -> list[ResearchExecution]:
        stmt = select(ResearchExecution).where(
            ResearchExecution.status.in_(
                [
                    ResearchExecutionStatus.PENDING.value,
                    ResearchExecutionStatus.QUEUED.value,
                    ResearchExecutionStatus.RUNNING.value,
                ]
            )
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def list_due_scheduled_executions(self, now: datetime) -> list[ResearchExecution]:
        stmt = select(ResearchExecution).where(
            ResearchExecution.next_scheduled_at.is_not(None),
            ResearchExecution.next_scheduled_at <= now,
            ResearchExecution.follow_up_interval_hours.is_not(None),
            ResearchExecution.status.in_(
                [
                    ResearchExecutionStatus.COMPLETED.value,
                    ResearchExecutionStatus.PARTIALLY_COMPLETED.value,
                ]
            ),
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def create(self, **fields: Any) -> ResearchExecution:
        execution = ResearchExecution(**fields)
        self.session.add(execution)
        await self.session.flush()
        return execution

    async def upsert_plan(
        self,
        *,
        organization_id: UUID,
        execution_id: UUID,
        fields: dict[str, Any],
    ) -> ResearchPlanRecord:
        stmt = select(ResearchPlanRecord).where(ResearchPlanRecord.execution_id == execution_id)
        existing = (await self.session.execute(stmt)).scalar_one_or_none()
        if existing is None:
            plan = ResearchPlanRecord(
                organization_id=organization_id,
                execution_id=execution_id,
                **fields,
            )
            self.session.add(plan)
            await self.session.flush()
            return plan
        for key, value in fields.items():
            setattr(existing, key, value)
        await self.session.flush()
        return existing

    async def create_agent_run(self, **fields: Any) -> AgentRun:
        run = AgentRun(**fields)
        self.session.add(run)
        await self.session.flush()
        return run

    async def list_agent_runs(self, execution_id: UUID) -> list[AgentRun]:
        stmt = (
            select(AgentRun)
            .where(AgentRun.execution_id == execution_id)
            .order_by(AgentRun.created_at.asc())
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def add_event(self, **fields: Any) -> AgentExecutionEvent:
        event = AgentExecutionEvent(**fields)
        self.session.add(event)
        await self.session.flush()
        return event

    async def list_events(
        self, execution_id: UUID, *, limit: int = 200
    ) -> list[AgentExecutionEvent]:
        stmt = (
            select(AgentExecutionEvent)
            .where(AgentExecutionEvent.execution_id == execution_id)
            .order_by(AgentExecutionEvent.created_at.asc())
            .limit(limit)
        )
        return list((await self.session.execute(stmt)).scalars().all())


class ResearchResultsRepository:
    """Persistence for discovered competitors, product matches, insights, and evidence refs."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def replace_discovered_competitors(
        self,
        *,
        organization_id: UUID,
        execution_id: UUID,
        items: list[dict[str, Any]],
    ) -> list[DiscoveredCompetitor]:
        await self.session.execute(
            delete(DiscoveredCompetitor).where(
                DiscoveredCompetitor.execution_id == execution_id,
                DiscoveredCompetitor.organization_id == organization_id,
            )
        )
        created: list[DiscoveredCompetitor] = []
        for item in items:
            row = DiscoveredCompetitor(
                organization_id=organization_id,
                execution_id=execution_id,
                **item,
            )
            self.session.add(row)
            created.append(row)
        await self.session.flush()
        return created

    async def list_discovered_competitors(
        self,
        *,
        organization_ids: list[UUID],
        execution_id: UUID | None = None,
        limit: int = 100,
    ) -> list[DiscoveredCompetitor]:
        if not organization_ids:
            return []
        stmt = (
            select(DiscoveredCompetitor)
            .options(selectinload(DiscoveredCompetitor.market))
            .where(DiscoveredCompetitor.organization_id.in_(organization_ids))
        )
        if execution_id is not None:
            stmt = stmt.where(DiscoveredCompetitor.execution_id == execution_id)
        stmt = stmt.order_by(desc(DiscoveredCompetitor.confidence_score)).limit(limit)
        return list((await self.session.execute(stmt)).scalars().all())

    async def replace_product_matches(
        self,
        *,
        organization_id: UUID,
        execution_id: UUID,
        items: list[dict[str, Any]],
    ) -> list[ProductMatchResult]:
        await self.session.execute(
            delete(ProductMatchResult).where(
                ProductMatchResult.execution_id == execution_id,
                ProductMatchResult.organization_id == organization_id,
            )
        )
        created: list[ProductMatchResult] = []
        for item in items:
            row = ProductMatchResult(
                organization_id=organization_id,
                execution_id=execution_id,
                **item,
            )
            self.session.add(row)
            created.append(row)
        await self.session.flush()
        return created

    async def replace_insights(
        self,
        *,
        organization_id: UUID,
        execution_id: UUID,
        items: list[dict[str, Any]],
    ) -> list[MarketInsight]:
        await self.session.execute(
            delete(MarketInsight).where(
                MarketInsight.execution_id == execution_id,
                MarketInsight.organization_id == organization_id,
            )
        )
        created: list[MarketInsight] = []
        for item in items:
            row = MarketInsight(
                organization_id=organization_id,
                execution_id=execution_id,
                **item,
            )
            self.session.add(row)
            created.append(row)
        await self.session.flush()
        return created

    async def list_insights(
        self,
        *,
        organization_ids: list[UUID],
        execution_id: UUID | None = None,
        insight_type: str | None = None,
        qa_status: str | None = None,
        limit: int = 100,
    ) -> list[MarketInsight]:
        if not organization_ids:
            return []
        stmt = select(MarketInsight).where(MarketInsight.organization_id.in_(organization_ids))
        if execution_id is not None:
            stmt = stmt.where(MarketInsight.execution_id == execution_id)
        if insight_type is not None:
            stmt = stmt.where(MarketInsight.insight_type == insight_type)
        if qa_status is not None:
            stmt = stmt.where(MarketInsight.qa_status == qa_status)
        stmt = stmt.order_by(desc(MarketInsight.created_at)).limit(limit)
        return list((await self.session.execute(stmt)).scalars().all())

    async def add_evidence_references(
        self,
        *,
        organization_id: UUID,
        execution_id: UUID,
        items: list[dict[str, Any]],
    ) -> list[ResearchEvidenceReference]:
        existing_stmt = select(ResearchEvidenceReference).where(
            ResearchEvidenceReference.execution_id == execution_id,
            ResearchEvidenceReference.organization_id == organization_id,
        )
        existing_rows = list((await self.session.execute(existing_stmt)).scalars().all())
        seen_keys = {
            (
                row.entity_type,
                str(row.entity_id or ""),
                row.source_url,
                str(row.raw_evidence_id or ""),
                str(row.product_id or ""),
                str(row.price_observation_id or ""),
            )
            for row in existing_rows
        }
        created: list[ResearchEvidenceReference] = []
        for item in items:
            key = (
                str(item.get("entity_type") or ""),
                str(item.get("entity_id") or ""),
                str(item.get("source_url") or ""),
                str(item.get("raw_evidence_id") or ""),
                str(item.get("product_id") or ""),
                str(item.get("price_observation_id") or ""),
            )
            if key in seen_keys:
                continue
            seen_keys.add(key)
            row = ResearchEvidenceReference(
                organization_id=organization_id,
                execution_id=execution_id,
                created_at=datetime.now(UTC),
                **item,
            )
            self.session.add(row)
            created.append(row)
        await self.session.flush()
        return created

    async def list_evidence_references(
        self,
        *,
        organization_id: UUID,
        execution_id: UUID,
        limit: int = 200,
    ) -> list[ResearchEvidenceReference]:
        stmt = (
            select(ResearchEvidenceReference)
            .where(
                ResearchEvidenceReference.organization_id == organization_id,
                ResearchEvidenceReference.execution_id == execution_id,
            )
            .order_by(ResearchEvidenceReference.created_at.asc())
            .limit(limit)
        )
        return list((await self.session.execute(stmt)).scalars().all())


def to_decimal_score(value: float) -> Decimal:
    """Clamp and quantize confidence scores to 3 decimal places."""
    clamped = max(0.0, min(1.0, float(value)))
    return Decimal(f"{clamped:.3f}")
