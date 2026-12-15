"""Versioned Phase 3 autonomous AI research endpoints and SSE telemetry stream."""

from __future__ import annotations

import asyncio
import contextlib
import json
from collections.abc import AsyncIterator
from uuid import UUID

from fastapi import APIRouter, Query, Request, status
from fastapi.responses import StreamingResponse

from app.agents.nodes.base import RESEARCH_EVENT_CHANNEL_PREFIX
from app.api.deps import CurrentUser, DbSession, ResearchManagerDep
from app.models.agent_research import InsightType, QAStatus, ResearchExecutionStatus
from app.schemas.agent_research import (
    AgentActivityResponse,
    AgentResearchCreate,
    DiscoveredCompetitorRead,
    MarketInsightRead,
    ResearchEvidenceReferenceRead,
    ResearchExecutionDetailRead,
    ResearchExecutionRead,
)
from app.services.agent_research import AgentResearchService

router = APIRouter(prefix="/agent-research", tags=["Agent Research"])


@router.post(
    "",
    response_model=ResearchExecutionRead,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Start autonomous multi-agent market research",
)
async def start_agent_research(
    payload: AgentResearchCreate,
    current_user: CurrentUser,
    session: DbSession,
    research_manager: ResearchManagerDep,
) -> ResearchExecutionRead:
    """Create and enqueue an autonomous research execution returning immediately."""
    return await AgentResearchService(session, research_manager=research_manager).start_research(
        current_user,
        payload,
    )


@router.get(
    "",
    response_model=list[ResearchExecutionRead],
    summary="List autonomous research executions",
)
async def list_agent_research(
    current_user: CurrentUser,
    session: DbSession,
    research_manager: ResearchManagerDep,
    organization_id: UUID | None = Query(default=None),
    project_id: UUID | None = Query(default=None),
    research_status: ResearchExecutionStatus | None = Query(default=None, alias="status"),
) -> list[ResearchExecutionRead]:
    """List autonomous research executions scoped to caller organizations."""
    return await AgentResearchService(session, research_manager=research_manager).list_executions(
        current_user,
        organization_id=organization_id,
        project_id=project_id,
        status=research_status,
    )


@router.get(
    "/competitors",
    response_model=list[DiscoveredCompetitorRead],
    summary="List discovered competitors across organization research runs",
)
async def list_discovered_competitors(
    current_user: CurrentUser,
    session: DbSession,
    research_manager: ResearchManagerDep,
    organization_id: UUID | None = Query(default=None),
    execution_id: UUID | None = Query(default=None),
) -> list[DiscoveredCompetitorRead]:
    """List evidence-backed discovered competitors across the caller's organizations."""
    return await AgentResearchService(
        session, research_manager=research_manager
    ).list_org_competitors(
        current_user,
        organization_id=organization_id,
        execution_id=execution_id,
    )


@router.get(
    "/insights",
    response_model=list[MarketInsightRead],
    summary="List generated market insights across organization research runs",
)
async def list_organization_insights(
    current_user: CurrentUser,
    session: DbSession,
    research_manager: ResearchManagerDep,
    organization_id: UUID | None = Query(default=None),
    insight_type: InsightType | None = Query(default=None),
) -> list[MarketInsightRead]:
    """List generated market insights scoped to caller organizations."""
    return await AgentResearchService(session, research_manager=research_manager).list_org_insights(
        current_user,
        organization_id=organization_id,
        insight_type=insight_type,
    )


@router.get(
    "/{research_id}",
    response_model=ResearchExecutionDetailRead,
    summary="Get autonomous research execution detail",
)
async def get_agent_research(
    research_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    research_manager: ResearchManagerDep,
) -> ResearchExecutionDetailRead:
    """Return full research plan, agent runs, competitors, matches, insights, and evidence."""
    return await AgentResearchService(
        session, research_manager=research_manager
    ).get_execution_detail(current_user, research_id)


@router.post(
    "/{research_id}/cancel",
    response_model=ResearchExecutionRead,
    summary="Cancel autonomous research execution",
)
async def cancel_agent_research(
    research_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    research_manager: ResearchManagerDep,
) -> ResearchExecutionRead:
    """Request cancellation for a pending, queued, or running research workflow."""
    return await AgentResearchService(session, research_manager=research_manager).cancel_execution(
        current_user, research_id
    )


@router.post(
    "/{research_id}/resume",
    response_model=ResearchExecutionRead,
    summary="Resume autonomous research execution from checkpoint",
)
async def resume_agent_research(
    research_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    research_manager: ResearchManagerDep,
) -> ResearchExecutionRead:
    """Resume a failed, cancelled, or partial execution from its persisted LangGraph checkpoint."""
    return await AgentResearchService(session, research_manager=research_manager).resume_execution(
        current_user, research_id
    )


@router.get(
    "/{research_id}/agents",
    response_model=AgentActivityResponse,
    summary="List agent runs and execution logs",
)
async def get_agent_activity(
    research_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    research_manager: ResearchManagerDep,
) -> AgentActivityResponse:
    """Return per-agent status, progress, errors, token usage, and event log."""
    return await AgentResearchService(
        session, research_manager=research_manager
    ).get_agent_activity(current_user, research_id)


@router.get(
    "/{research_id}/insights",
    response_model=list[MarketInsightRead],
    summary="List market insights for a research execution",
)
async def list_research_insights(
    research_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    research_manager: ResearchManagerDep,
    insight_type: InsightType | None = Query(default=None),
    qa_status: QAStatus | None = Query(default=None),
) -> list[MarketInsightRead]:
    """List verified market intelligence insights generated during this execution."""
    return await AgentResearchService(session, research_manager=research_manager).list_insights(
        current_user,
        research_id,
        insight_type=insight_type,
        qa_status=qa_status,
    )


@router.get(
    "/{research_id}/evidence",
    response_model=list[ResearchEvidenceReferenceRead],
    summary="List evidence references for a research execution",
)
async def list_research_evidence(
    research_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    research_manager: ResearchManagerDep,
) -> list[ResearchEvidenceReferenceRead]:
    """List traceable source URLs and Phase 2 evidence links for a research run."""
    return await AgentResearchService(session, research_manager=research_manager).list_evidence(
        current_user,
        research_id,
    )


@router.get(
    "/{research_id}/stream",
    summary="Stream real-time agent execution progress via Server-Sent Events",
)
async def stream_agent_research(
    research_id: UUID,
    request: Request,
    current_user: CurrentUser,
    session: DbSession,
    research_manager: ResearchManagerDep,
) -> StreamingResponse:
    """Stream live agent progress events via SSE backed by local subscribers and Redis Pub/Sub."""
    execution = await AgentResearchService(
        session, research_manager=research_manager
    ).verify_stream_access(current_user, research_id)

    terminal_statuses = {
        ResearchExecutionStatus.COMPLETED.value,
        ResearchExecutionStatus.PARTIALLY_COMPLETED.value,
        ResearchExecutionStatus.FAILED.value,
        ResearchExecutionStatus.CANCELLED.value,
    }

    async def _event_stream() -> AsyncIterator[str]:
        initial = {
            "type": "status",
            "data": {
                "execution_id": str(execution.id),
                "status": execution.status,
                "current_node": execution.current_node,
                "progress_percent": execution.progress_percent,
            },
        }
        yield f"data: {json.dumps(initial)}\n\n"
        if execution.status in terminal_statuses:
            return

        local_queue = research_manager.subscribe_local(execution.id)
        pubsub = None
        if research_manager.redis_client is not None:
            try:
                pubsub = research_manager.redis_client.pubsub()
                await pubsub.subscribe(f"{RESEARCH_EVENT_CHANNEL_PREFIX}{execution.id}")
            except Exception:
                pubsub = None

        try:
            while True:
                if await request.is_disconnected():
                    break

                delivered = False
                with contextlib.suppress(asyncio.QueueEmpty):
                    msg = local_queue.get_nowait()
                    delivered = True
                    yield f"data: {json.dumps(msg)}\n\n"
                    if (
                        msg.get("type") in ("completed", "cancelled", "error")
                        and msg.get("data", {}).get("status") in terminal_statuses
                    ):
                        break

                if pubsub is not None and not delivered:
                    try:
                        redis_msg = await pubsub.get_message(
                            ignore_subscribe_messages=True,
                            timeout=0.5,
                        )
                        if redis_msg and redis_msg.get("data"):
                            raw = str(redis_msg["data"])
                            yield f"data: {raw}\n\n"
                            parsed = json.loads(raw)
                            if (
                                parsed.get("type") in ("completed", "cancelled", "error")
                                and parsed.get("data", {}).get("status") in terminal_statuses
                            ):
                                break
                            continue
                    except Exception:
                        pubsub = None

                if not delivered:
                    try:
                        msg = await asyncio.wait_for(local_queue.get(), timeout=1.0)
                        yield f"data: {json.dumps(msg)}\n\n"
                        if (
                            msg.get("type") in ("completed", "cancelled", "error")
                            and msg.get("data", {}).get("status") in terminal_statuses
                        ):
                            break
                    except TimeoutError:
                        yield ": keep-alive\n\n"
        finally:
            research_manager.unsubscribe_local(execution.id, local_queue)
            if pubsub is not None:
                with contextlib.suppress(Exception):
                    await pubsub.unsubscribe(f"{RESEARCH_EVENT_CHANNEL_PREFIX}{execution.id}")
                    await pubsub.aclose()

    return StreamingResponse(
        _event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
