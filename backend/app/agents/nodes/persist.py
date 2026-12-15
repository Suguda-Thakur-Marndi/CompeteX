"""Final persistence node recording completion status and follow-up schedule."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from app.agents.nodes.base import AgentRuntime, emit_event
from app.agents.state import ResearchState
from app.models.agent_research import QAStatus, ResearchExecutionStatus
from app.repositories.agent_research import ResearchExecutionRepository


async def run_persist_node(state: ResearchState, runtime: AgentRuntime) -> dict[str, Any]:
    """Finalize ResearchExecution metrics, terminal status, and follow-up schedule."""
    ctx = runtime.tool_ctx
    now = datetime.now(UTC)

    verified_competitors = sum(
        1
        for c in (state.get("discovered_competitors") or [])
        if c.get("qa_status") == QAStatus.VERIFIED.value
    )
    verified_products = sum(
        1
        for p in (state.get("product_summaries") or [])
        if p.get("qa_status") in (QAStatus.VERIFIED.value, QAStatus.INCOMPLETE.value)
    )
    verified_prices = len(state.get("pricing_snapshots") or [])
    verified_insights = len((state.get("market_analysis") or {}).get("insights") or [])
    verified_count = verified_competitors + verified_products + verified_prices + verified_insights

    errors = list(state.get("errors") or [])
    if errors and verified_products == 0 and verified_competitors == 0:
        final_status = ResearchExecutionStatus.FAILED.value
        error_summary = "; ".join(str(e.get("message") or "") for e in errors[:3])
    elif errors:
        final_status = ResearchExecutionStatus.PARTIALLY_COMPLETED.value
        error_summary = f"Completed with {len(errors)} source/stage issue(s): " + "; ".join(
            str(e.get("message") or "") for e in errors[:2]
        )
    else:
        final_status = ResearchExecutionStatus.COMPLETED.value
        error_summary = None

    async with ctx.session_factory() as session:
        repo = ResearchExecutionRepository(session)
        execution = await repo.get_by_id(ctx.execution_id)
        if execution is not None:
            execution.status = final_status
            execution.current_node = "completed"
            execution.progress_percent = 100
            execution.collection_tasks_used = int(state.get("collection_tasks_used") or 0)
            execution.verified_observations_count = verified_count
            execution.error_summary = error_summary
            execution.completed_at = now
            if execution.follow_up_interval_hours:
                execution.next_scheduled_at = now + timedelta(
                    hours=execution.follow_up_interval_hours
                )
        await session.commit()

    await emit_event(
        runtime,
        run_id=None,
        agent_name="Research Orchestrator",
        event_type="completed",
        message=(
            f"Research execution finished with status '{final_status}' "
            f"({verified_count} verified observation(s))"
        ),
        details={"final_status": final_status, "verified_observations_count": verified_count},
    )
    if runtime.publish_event is not None:
        await runtime.publish_event(
            ctx.execution_id,
            {
                "type": "completed",
                "data": {
                    "execution_id": str(ctx.execution_id),
                    "status": final_status,
                    "progress_percent": 100,
                    "verified_observations_count": verified_count,
                },
            },
        )

    return {
        "current_node": "completed",
        "progress_percent": 100,
        "final_status": final_status,
        "error_summary": error_summary,
        "verified_observations_count": verified_count,
    }
