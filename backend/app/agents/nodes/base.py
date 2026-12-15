"""Shared runtime context, budget guards, and telemetry helpers for agent nodes."""

from __future__ import annotations

import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, TypeVar
from uuid import UUID

from pydantic import BaseModel
from redis.exceptions import RedisError

from app.agents.llm.provider import BaseModelProvider, ModelCallUsage, ModelProviderError
from app.agents.state import ResearchState
from app.agents.tools.context import AgentToolContext
from app.core.exceptions import AppError
from app.models.agent_research import AgentRunStatus, ResearchExecutionStatus
from app.repositories.agent_research import ResearchExecutionRepository

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

RESEARCH_CANCEL_KEY_PREFIX = "competex:research_cancel:"
RESEARCH_EVENT_CHANNEL_PREFIX = "competex:research_events:"


class ResearchCancelledError(AppError):
    """Raised when a research execution is cancelled mid-flight."""

    def __init__(self, execution_id: str) -> None:
        super().__init__(
            f"Research execution {execution_id} was cancelled",
            code="RESEARCH_CANCELLED",
            status_code=499,
        )


class BudgetExceededError(AppError):
    """Raised when a research execution hits duration, iteration, token, or cost limits."""

    def __init__(self, budget_name: str, detail: str) -> None:
        super().__init__(
            f"Research budget '{budget_name}' exceeded: {detail}",
            code="RESEARCH_BUDGET_EXCEEDED",
            status_code=400,
            details={"budget": budget_name, "detail": detail},
        )
        self.budget_name = budget_name


@dataclass(slots=True)
class AgentRuntime:
    """Non-serializable runtime dependencies injected into graph nodes."""

    tool_ctx: AgentToolContext
    model_provider: BaseModelProvider
    publish_event: Callable[[UUID, dict[str, Any]], Awaitable[None]] | None = None


async def is_research_cancelled(runtime: AgentRuntime) -> bool:
    """Check in-memory event, Redis cancel key, and PostgreSQL execution status."""
    ctx = runtime.tool_ctx
    if ctx.cancel_event is not None and ctx.cancel_event.is_set():
        return True
    if ctx.redis_client is not None:
        try:
            flagged = await ctx.redis_client.get(f"{RESEARCH_CANCEL_KEY_PREFIX}{ctx.execution_id}")
            if flagged:
                return True
        except (RedisError, OSError) as exc:
            logger.warning(
                "Unable to check Redis cancel flag for execution_id=%s: %s",
                ctx.execution_id,
                exc,
            )
    async with ctx.session_factory() as session:
        execution = await ResearchExecutionRepository(session).get_by_id(ctx.execution_id)
        return execution is not None and execution.status == ResearchExecutionStatus.CANCELLED.value


async def enforce_execution_guards(
    runtime: AgentRuntime,
    state: ResearchState,
    *,
    require_model_budget: bool = False,
) -> None:
    """Enforce cancellation and bounded duration, iteration, token, and cost limits."""
    if await is_research_cancelled(runtime):
        raise ResearchCancelledError(str(runtime.tool_ctx.execution_id))

    started = float(state.get("started_at_epoch") or time.monotonic())
    max_duration = int(state.get("max_duration_seconds") or 300)
    elapsed = time.monotonic() - started
    if elapsed > max_duration:
        raise BudgetExceededError(
            "max_duration_seconds",
            f"Elapsed {elapsed:.1f}s exceeded limit {max_duration}s",
        )

    iterations = int(state.get("iterations_used") or 0)
    max_iterations = int(state.get("max_iterations") or 12)
    if iterations >= max_iterations:
        raise BudgetExceededError(
            "max_iterations",
            f"Iterations {iterations} reached limit {max_iterations}",
        )

    if require_model_budget:
        tokens = int(state.get("total_tokens") or 0)
        max_tokens = int(state.get("max_tokens") or 120000)
        if tokens >= max_tokens:
            raise BudgetExceededError(
                "max_tokens",
                f"Tokens {tokens} reached limit {max_tokens}",
            )
        raw_max_cost = state.get("max_cost_usd")
        if raw_max_cost is not None:
            total_cost = sum_cost_records(state.get("cost_records") or [])
            if total_cost >= Decimal(str(raw_max_cost)):
                raise BudgetExceededError(
                    "max_cost_usd",
                    f"Estimated cost ${total_cost} reached limit ${raw_max_cost}",
                )


def sum_cost_records(records: list[str]) -> Decimal:
    """Sum serialized Decimal cost strings cleanly."""
    total = Decimal("0")
    for raw in records:
        if raw:
            total += Decimal(str(raw))
    return total


async def emit_event(
    runtime: AgentRuntime,
    *,
    run_id: UUID | None,
    agent_name: str,
    event_type: str,
    message: str,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Persist an AgentExecutionEvent row and publish it to live stream subscribers."""
    ctx = runtime.tool_ctx
    now = datetime.now(UTC)
    async with ctx.session_factory() as session:
        repo = ResearchExecutionRepository(session)
        row = await repo.add_event(
            organization_id=ctx.organization_id,
            execution_id=ctx.execution_id,
            agent_run_id=run_id,
            agent_name=agent_name,
            event_type=event_type,
            message=message[:2000],
            details=details,
            created_at=now,
        )
        await session.commit()
        payload = {
            "event_id": str(row.id),
            "execution_id": str(ctx.execution_id),
            "agent_run_id": str(run_id) if run_id else None,
            "agent_name": agent_name,
            "event_type": event_type,
            "message": message,
            "details": details,
            "created_at": now.isoformat(),
        }

    if runtime.publish_event is not None:
        await runtime.publish_event(ctx.execution_id, {"type": "agent_event", "data": payload})
    return payload


async def begin_agent_run(
    runtime: AgentRuntime,
    *,
    agent_name: str,
    node_name: str,
    attempt_number: int,
    current_task: str,
    progress_percent: int,
    input_summary: dict[str, Any] | None = None,
    update_execution_node: bool = True,
) -> tuple[UUID, float]:
    """Create an AgentRun record in PostgreSQL and notify live subscribers."""
    ctx = runtime.tool_ctx
    now = datetime.now(UTC)
    started_mono = time.perf_counter()

    async with ctx.session_factory() as session:
        repo = ResearchExecutionRepository(session)
        run = await repo.create_agent_run(
            organization_id=ctx.organization_id,
            execution_id=ctx.execution_id,
            agent_name=agent_name,
            node_name=node_name,
            attempt_number=attempt_number,
            status=AgentRunStatus.RUNNING.value,
            current_task=current_task[:500],
            progress_percent=progress_percent,
            input_summary=input_summary or {},
            output_summary={},
            started_at=now,
        )
        execution = await repo.get_by_id(ctx.execution_id)
        if execution is not None:
            if update_execution_node:
                execution.current_node = node_name
            execution.progress_percent = max(execution.progress_percent, progress_percent)
            execution.iterations_used += 1
        await session.commit()
        run_id = run.id

    await emit_event(
        runtime,
        run_id=run_id,
        agent_name=agent_name,
        event_type="started",
        message=current_task,
        details={"node_name": node_name, "attempt": attempt_number},
    )
    if runtime.publish_event is not None:
        await runtime.publish_event(
            ctx.execution_id,
            {
                "type": "status",
                "data": {
                    "execution_id": str(ctx.execution_id),
                    "current_node": node_name,
                    "progress_percent": progress_percent,
                    "agent_name": agent_name,
                    "agent_status": AgentRunStatus.RUNNING.value,
                },
            },
        )
    return run_id, started_mono


async def finish_agent_run(
    runtime: AgentRuntime,
    *,
    run_id: UUID,
    started_mono: float,
    agent_name: str,
    node_name: str,
    status: AgentRunStatus,
    progress_percent: int,
    output_summary: dict[str, Any] | None = None,
    usages: list[ModelCallUsage] | None = None,
    error_message: str | None = None,
    current_task: str | None = None,
) -> None:
    """Finalize AgentRun metrics, accumulate tokens/costs on ResearchExecution, and emit events."""
    ctx = runtime.tool_ctx
    now = datetime.now(UTC)
    duration_ms = max(0, round((time.perf_counter() - started_mono) * 1000))
    usage_list = usages or []
    prompt_tokens = sum(u.prompt_tokens for u in usage_list)
    completion_tokens = sum(u.completion_tokens for u in usage_list)
    total_tokens = sum(u.total_tokens for u in usage_list)
    costs = [u.estimated_cost_usd for u in usage_list if u.estimated_cost_usd is not None]
    total_cost = sum(costs, Decimal("0")) if costs else None
    provider = usage_list[-1].provider if usage_list else None
    model_name = usage_list[-1].model_name if usage_list else None

    async with ctx.session_factory() as session:
        repo = ResearchExecutionRepository(session)
        runs = await repo.list_agent_runs(ctx.execution_id)
        run = next((r for r in runs if r.id == run_id), None)
        if run is not None:
            run.status = status.value
            run.progress_percent = 100 if status == AgentRunStatus.COMPLETED else progress_percent
            run.duration_ms = duration_ms
            run.model_provider = provider
            run.model_name = model_name
            run.prompt_tokens = prompt_tokens
            run.completion_tokens = completion_tokens
            run.total_tokens = total_tokens
            run.estimated_cost_usd = total_cost
            run.output_summary = output_summary or {}
            run.error_message = error_message
            if current_task:
                run.current_task = current_task[:500]
            run.completed_at = now

        execution = await repo.get_by_id(ctx.execution_id)
        if execution is not None:
            execution.prompt_tokens += prompt_tokens
            execution.completion_tokens += completion_tokens
            execution.total_tokens += total_tokens
            if total_cost is not None:
                prev_cost = execution.estimated_cost_usd or Decimal("0")
                execution.estimated_cost_usd = prev_cost + total_cost
            execution.progress_percent = max(execution.progress_percent, progress_percent)
        await session.commit()

    event_type = "error" if status == AgentRunStatus.FAILED else "completed"
    message = (
        error_message
        if error_message
        else f"{agent_name} finished with status '{status.value}' in {duration_ms} ms"
    )
    await emit_event(
        runtime,
        run_id=run_id,
        agent_name=agent_name,
        event_type=event_type,
        message=message,
        details={
            "node_name": node_name,
            "status": status.value,
            "duration_ms": duration_ms,
            "total_tokens": total_tokens,
        },
    )


async def invoke_structured_model[M: BaseModel](
    runtime: AgentRuntime,
    state: ResearchState,
    *,
    schema: type[M],
    system_prompt: str,
    user_prompt: str,
    node_name: str,
    agent_name: str,
    run_id: UUID,
) -> tuple[M, ModelCallUsage]:
    """Run a budget-checked, logged, structured LLM call."""
    await enforce_execution_guards(runtime, state, require_model_budget=True)
    provider_override = state.get("model_provider")
    model_override = state.get("model_name")

    await emit_event(
        runtime,
        run_id=run_id,
        agent_name=agent_name,
        event_type="model_call",
        message=f"Invoking model for structured {schema.__name__}",
        details={"node_name": node_name},
    )
    try:
        response = await runtime.model_provider.generate_structured(
            schema=schema,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            node_name=node_name,
            provider_override=provider_override,
            model_override=model_override,
        )
        return response.parsed, response.usage
    except ModelProviderError as exc:
        await emit_event(
            runtime,
            run_id=run_id,
            agent_name=agent_name,
            event_type="error",
            message=exc.message,
            details={"code": exc.code, "provider": exc.provider, "model": exc.model_name},
        )
        raise
