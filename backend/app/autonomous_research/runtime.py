"""Runtime context, tracked execution wrapper, cancellation checks, and bounded LLM invocation."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, TypeVar
from uuid import UUID

from langgraph.errors import GraphBubbleUp
from pydantic import BaseModel
from redis.exceptions import RedisError

from app.agents.llm.provider import (
    BaseModelProvider,
    ModelCallUsage,
    ModelProviderError,
    _sanitize_error_message,
)
from app.agents.nodes.base import RESEARCH_CANCEL_KEY_PREFIX
from app.agents.tools.context import AgentToolContext
from app.autonomous_research.agent_registry import AGENT_REGISTRY
from app.autonomous_research.approvals import EVENT_EXECUTION_PAUSED, RESEARCH_PAUSE_KEY_PREFIX
from app.autonomous_research.exceptions import (
    AgentTimeoutError,
    AgentToolPermissionError,
    BudgetExceededError,
    ResearchCancelledError,
)
from app.autonomous_research.execution_budget import BudgetTracker
from app.models.agent_research import AgentRunStatus, ResearchExecutionStatus
from app.repositories.agent_research import ResearchExecutionRepository

logger = logging.getLogger(__name__)
M = TypeVar("M", bound=BaseModel)


_INJECTION_TAG_RE = re.compile(
    r"(</?\s*untrusted_external_data[^>]*>|"
    r"</?\s*system\s*>|</?\s*instruction\s*>|<\|im_(?:start|end)\|>|\[/?INST\])",
    re.IGNORECASE,
)


def sanitize_untrusted_text(text: str | None, *, max_length: int = 800) -> str:
    """Strip control characters and prompt delimiter tags from untrusted external inputs."""
    if not text:
        return ""
    cleaned = "".join(ch if ch.isprintable() or ch in "\n\t " else " " for ch in str(text))
    cleaned = _INJECTION_TAG_RE.sub(" ", cleaned)
    return " ".join(cleaned.split())[:max_length]


def wrap_untrusted_block(label: str, text: str | None, *, max_length: int = 800) -> str:
    """Encapsulate external titles or reviews strictly inside untrusted data tags."""
    safe = sanitize_untrusted_text(text, max_length=max_length)
    return f'<untrusted_external_data label="{label}">{safe}</untrusted_external_data>'


def make_finding_fingerprint(
    *,
    execution_id: str,
    classification: str,
    category: str,
    canonical_key: str,
) -> str:
    """Produce deterministic SHA-256 deduplication fingerprint scoped to an execution."""
    raw = f"{execution_id}|{classification}|{category}|{canonical_key.strip().lower()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def build_finding_dict(
    *,
    execution_id: str,
    finding_ref: str,
    agent_name: str,
    finding_category: str,
    classification: str,
    title: str,
    claim_text: str,
    structured_payload: dict[str, Any] | None = None,
    market_code: str | None = None,
    currency_code: str | None = None,
    confidence_score: float = 0.5,
    confidence_breakdown: dict[str, Any] | None = None,
    freshness_status: str = "unknown",
    qa_status: str = "needs_review",
    qa_notes: str | None = None,
    canonical_key: str | None = None,
) -> dict[str, Any]:
    """Create canonical serializable finding dictionary matching Stage 3 ORM constraints."""
    bounded_conf = max(0.0, min(1.0, float(confidence_score)))
    fp = make_finding_fingerprint(
        execution_id=execution_id,
        classification=classification,
        category=finding_category,
        canonical_key=canonical_key or finding_ref,
    )
    return {
        "finding_ref": finding_ref,
        "agent_name": agent_name[:80],
        "finding_category": finding_category,
        "classification": classification,
        "title": title[:300],
        "claim_text": claim_text,
        "structured_payload": dict(structured_payload or {}),
        "market_code": market_code[:8].upper() if market_code else None,
        "currency_code": currency_code[:8].upper() if currency_code else None,
        "confidence_score": f"{bounded_conf:.3f}",
        "confidence_breakdown": dict(confidence_breakdown or {}),
        "freshness_status": freshness_status[:32],
        "qa_status": qa_status,
        "qa_notes": qa_notes,
        "contradicts_finding_ref": None,
        "dedup_fingerprint": fp,
    }


def build_evidence_link_dict(
    *,
    source_type: str,
    finding_ref: str | None = None,
    recommendation_ref: str | None = None,
    source_id: str | None = None,
    connector_key: str | None = None,
    source_url: str | None = None,
    collection_job_id: str | None = None,
    raw_evidence_id: str | None = None,
    product_id: str | None = None,
    competitor_id: str | None = None,
    price_observation_id: str | None = None,
    review_observation_id: str | None = None,
    forecast_run_id: str | None = None,
    simulation_run_id: str | None = None,
    market_code: str | None = None,
    currency_code: str | None = None,
    evidence_excerpt: str | None = None,
    collected_at: str | None = None,
    observed_at: str | None = None,
    lineage_metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build normalized ResearchEvidenceLink payload respecting DB check constraints."""
    return {
        "finding_ref": finding_ref,
        "recommendation_ref": recommendation_ref,
        "source_id": source_id,
        "connector_key": connector_key[:64] if connector_key else None,
        "source_type": source_type[:48],
        "source_url": source_url[:1000] if source_url else None,
        "collection_job_id": collection_job_id,
        "raw_evidence_id": raw_evidence_id,
        "product_id": product_id,
        "competitor_id": competitor_id,
        "price_observation_id": price_observation_id,
        "review_observation_id": review_observation_id,
        "forecast_run_id": forecast_run_id,
        "simulation_run_id": simulation_run_id,
        "market_code": market_code[:8].upper() if market_code else None,
        "currency_code": currency_code[:8].upper() if currency_code else None,
        "evidence_excerpt": sanitize_untrusted_text(evidence_excerpt, max_length=600)
        if evidence_excerpt
        else None,
        "collected_at": collected_at or datetime.now(UTC).isoformat(),
        "observed_at": observed_at,
        "lineage_metadata": dict(lineage_metadata or {}),
    }


@dataclass(slots=True)
class AutonomousAgentRuntime:
    """Non-serializable runtime dependencies bound to one autonomous research execution."""

    tool_ctx: AgentToolContext
    model_provider: BaseModelProvider
    budget_tracker: BudgetTracker
    tool_registry: Any
    publish_event: Callable[[UUID, dict[str, Any]], Awaitable[None]] | None = None
    pause_event: asyncio.Event | None = None
    concurrency_semaphore: asyncio.Semaphore = field(init=False)

    def __post_init__(self) -> None:
        self.concurrency_semaphore = asyncio.Semaphore(
            max(1, self.budget_tracker.budget.max_concurrent_agents)
        )

    async def is_paused(self) -> bool:
        """Check in-memory, Redis pause flag, and PostgreSQL PAUSED status cleanly."""
        ctx = self.tool_ctx
        if self.pause_event is not None and self.pause_event.is_set():
            return True
        if ctx.redis_client is not None:
            try:
                flagged = await ctx.redis_client.get(
                    f"{RESEARCH_PAUSE_KEY_PREFIX}{ctx.execution_id}"
                )
                if flagged:
                    return True
            except (RedisError, OSError) as exc:
                logger.warning(
                    "Unable to check Redis pause flag execution_id=%s: %s",
                    ctx.execution_id,
                    _sanitize_error_message(str(exc)),
                )
        async with ctx.session_factory() as session:
            row = await ResearchExecutionRepository(session).get_by_id(ctx.execution_id)
            return row is not None and row.status == ResearchExecutionStatus.PAUSED.value

    async def mark_execution_paused(
        self, *, node_name: str, reason: str = "Paused at execution checkpoint"
    ) -> None:
        """Persist durable PAUSED execution metadata prior to raising LangGraph interrupt()."""
        ctx = self.tool_ctx
        now = datetime.now(UTC)
        clean_reason = _sanitize_error_message(reason)[:200]
        async with ctx.session_factory() as session:
            row = await ResearchExecutionRepository(session).get_by_id(ctx.execution_id)
            if row is not None:
                row.status = ResearchExecutionStatus.PAUSED.value
                row.current_node = node_name[:64]
                row.paused_at = row.paused_at or now
                row.pause_reason = row.pause_reason or clean_reason
                await session.commit()
        await self.emit_event(
            run_id=None,
            agent_name="Research Orchestrator",
            event_type=EVENT_EXECUTION_PAUSED,
            message=f"Execution paused at node '{node_name}': {clean_reason}",
            details={"node_name": node_name},
        )

    async def is_cancelled(self) -> bool:
        """Check in-memory cancel signal, Redis flag, and PostgreSQL execution status."""
        ctx = self.tool_ctx
        if ctx.cancel_event is not None and ctx.cancel_event.is_set():
            return True
        if ctx.redis_client is not None:
            try:
                flagged = await ctx.redis_client.get(
                    f"{RESEARCH_CANCEL_KEY_PREFIX}{ctx.execution_id}"
                )
                if flagged:
                    return True
            except (RedisError, OSError) as exc:
                logger.warning(
                    "Unable to check Redis cancel flag execution_id=%s: %s",
                    ctx.execution_id,
                    _sanitize_error_message(str(exc)),
                )
        async with ctx.session_factory() as session:
            row = await ResearchExecutionRepository(session).get_by_id(ctx.execution_id)
            return row is not None and row.status == ResearchExecutionStatus.CANCELLED.value

    async def ensure_active(self) -> None:
        """Raise ResearchCancelledError or BudgetExceededError cleanly before node work."""
        if await self.is_cancelled():
            raise ResearchCancelledError(str(self.tool_ctx.execution_id))
        self.budget_tracker.check_duration()

    async def emit_event(
        self,
        *,
        run_id: UUID | None,
        agent_name: str,
        event_type: str,
        message: str,
        details: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Persist AgentExecutionEvent row and publish to live subscribers."""
        ctx = self.tool_ctx
        now = datetime.now(UTC)
        clean_msg = _sanitize_error_message(message)[:2000]
        async with ctx.session_factory() as session:
            repo = ResearchExecutionRepository(session)
            row = await repo.add_event(
                organization_id=ctx.organization_id,
                execution_id=ctx.execution_id,
                agent_run_id=run_id,
                agent_name=agent_name[:64],
                event_type=event_type[:64],
                message=clean_msg,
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
                "message": clean_msg,
                "details": details,
                "created_at": now.isoformat(),
            }
        if self.publish_event is not None:
            await self.publish_event(ctx.execution_id, {"type": "agent_event", "data": payload})
        return payload

    async def invoke_tool(self, agent_key: str, tool_name: str, **kwargs: Any) -> Any:
        """Execute an allowlisted tool after checking cancellation and tool-call budget."""
        await self.ensure_active()
        return await self.tool_registry.invoke(agent_key, tool_name, self, **kwargs)

    async def invoke_structured_llm(
        self,
        *,
        agent_key: str,
        run_id: UUID | None,
        schema: type[M],
        system_prompt: str,
        user_prompt: str,
        state: dict[str, Any],
        timeout_seconds: float | None = None,
    ) -> tuple[M | None, ModelCallUsage | None, str | None]:
        """Execute bounded LLM structured call with retries, timeout, and safe fallback."""
        await self.ensure_active()
        await self.budget_tracker.check_model_budget()

        spec = AGENT_REGISTRY[agent_key]
        eff_timeout = min(
            float(timeout_seconds or self.tool_ctx.settings.llm_timeout_seconds),
            max(1.0, self.budget_tracker.remaining_duration_seconds()),
        )
        max_attempts = 1 + min(1, int(self.budget_tracker.budget.max_retries))
        last_err: str | None = None

        for attempt in range(max_attempts):
            await self.ensure_active()
            try:
                await self.emit_event(
                    run_id=run_id,
                    agent_name=spec.display_name,
                    event_type="model_call",
                    message=f"Invoking structured {schema.__name__} (attempt {attempt + 1})",
                    details={"agent_key": agent_key, "attempt": attempt + 1},
                )
                resp = await asyncio.wait_for(
                    self.model_provider.generate_structured(
                        schema=schema,
                        system_prompt=system_prompt,
                        user_prompt=user_prompt,
                        node_name=spec.node_name,
                        provider_override=state.get("model_provider"),
                        model_override=state.get("model_name"),
                    ),
                    timeout=eff_timeout,
                )
                await self.budget_tracker.record_model_usage(
                    prompt_tokens=resp.usage.prompt_tokens,
                    completion_tokens=resp.usage.completion_tokens,
                    total_tokens=resp.usage.total_tokens,
                    estimated_cost_usd=resp.usage.estimated_cost_usd,
                )
                return resp.parsed, resp.usage, None
            except (GraphBubbleUp, BudgetExceededError, ResearchCancelledError):
                raise
            except TimeoutError:
                last_err = f"Model call timed out after {eff_timeout:.1f}s"
            except ModelProviderError as exc:
                last_err = _sanitize_error_message(exc.message)
                if not exc.retryable:
                    break
            except Exception as exc:
                last_err = _sanitize_error_message(f"{type(exc).__name__}: {exc}")

            if attempt + 1 < max_attempts:
                await self.budget_tracker.consume_retry()

        fallback_allowed = bool(state.get("fallback_on_llm_error", True))
        await self.emit_event(
            run_id=run_id,
            agent_name=spec.display_name,
            event_type="model_fallback" if fallback_allowed else "error",
            message=last_err or "Model invocation unavailable",
            details={"agent_key": agent_key, "fallback_applied": fallback_allowed},
        )
        if not fallback_allowed:
            raise ModelProviderError(
                last_err or "Structured LLM invocation failed.",
                code="MODEL_INVOCATION_FAILED",
                status_code=502,
                retryable=False,
            )
        return None, None, last_err


async def run_tracked_agent(
    runtime: AutonomousAgentRuntime,
    state: dict[str, Any],
    *,
    agent_key: str,
    node_name: str | None = None,
    current_task: str,
    attempt_number: int = 1,
    input_summary: dict[str, Any] | None = None,
    allow_partial_failure: bool = True,
    coro_fn: Callable[[UUID], Awaitable[dict[str, Any]]],
) -> dict[str, Any]:
    """Run one logical agent node under concurrency, budget, timeout, and PostgreSQL telemetry."""
    spec = AGENT_REGISTRY[agent_key]
    eff_node = node_name or spec.node_name
    ctx = runtime.tool_ctx

    await runtime.ensure_active()
    await runtime.budget_tracker.reserve_agent_execution(agent_key)

    async with runtime.concurrency_semaphore:
        await runtime.ensure_active()
        started_utc = datetime.now(UTC)
        started_mono = time.perf_counter()

        async with ctx.session_factory() as session:
            repo = ResearchExecutionRepository(session)
            run = await repo.create_agent_run(
                organization_id=ctx.organization_id,
                execution_id=ctx.execution_id,
                agent_name=spec.display_name[:64],
                node_name=eff_node[:64],
                attempt_number=attempt_number,
                status=AgentRunStatus.RUNNING.value,
                current_task=current_task[:500],
                progress_percent=10 if eff_node == "planner" else 50,
                input_summary=input_summary or {},
                output_summary={},
                started_at=started_utc,
            )
            execution = await repo.get_by_id(ctx.execution_id)
            if execution is not None:
                execution.iterations_used += 1
                if not spec.is_parallel_branch:
                    execution.current_node = eff_node[:64]
            await session.commit()
            run_id = run.id

        start_ev = await runtime.emit_event(
            run_id=run_id,
            agent_name=spec.display_name,
            event_type="started",
            message=current_task,
            details={"agent_key": agent_key, "node_name": eff_node, "attempt": attempt_number},
        )

        budget_snapshot_before = runtime.budget_tracker.snapshot()
        eff_timeout = min(
            runtime.budget_tracker.budget.per_agent_timeout_seconds,
            max(0.5, runtime.budget_tracker.remaining_duration_seconds()),
        )

        try:
            delta = await asyncio.wait_for(coro_fn(run_id), timeout=eff_timeout)
        except TimeoutError as exc:
            err_obj = AgentTimeoutError(agent_key, eff_timeout)
            await _finalize_agent_run_row(
                runtime,
                run_id=run_id,
                started_mono=started_mono,
                spec_display=spec.display_name,
                node_name=eff_node,
                status=AgentRunStatus.FAILED,
                output_summary={"timeout_seconds": eff_timeout},
                error_message=err_obj.message,
                budget_before=budget_snapshot_before,
            )
            if not allow_partial_failure:
                raise err_obj from exc
            return {
                "iterations_used": 1,
                "node_statuses": {eff_node: AgentRunStatus.FAILED.value},
                "node_timestamps": {
                    eff_node: {
                        "started_at": started_utc.isoformat(),
                        "completed_at": datetime.now(UTC).isoformat(),
                    }
                },
                "agent_events": [start_ev],
                "errors": [
                    {
                        "agent_key": agent_key,
                        "node_name": eff_node,
                        "code": err_obj.code,
                        "message": err_obj.message,
                    }
                ],
                "warnings": [err_obj.message],
            }
        except GraphBubbleUp:
            raise
        except (ResearchCancelledError, BudgetExceededError, AgentToolPermissionError):
            await _finalize_agent_run_row(
                runtime,
                run_id=run_id,
                started_mono=started_mono,
                spec_display=spec.display_name,
                node_name=eff_node,
                status=AgentRunStatus.FAILED,
                output_summary={},
                error_message=f"Aborted during {agent_key}",
                budget_before=budget_snapshot_before,
            )
            raise
        except Exception as exc:
            safe_msg = _sanitize_error_message(f"{type(exc).__name__}: {exc}")
            await _finalize_agent_run_row(
                runtime,
                run_id=run_id,
                started_mono=started_mono,
                spec_display=spec.display_name,
                node_name=eff_node,
                status=AgentRunStatus.FAILED,
                output_summary={},
                error_message=safe_msg[:1500],
                budget_before=budget_snapshot_before,
            )
            if not allow_partial_failure:
                raise
            return {
                "iterations_used": 1,
                "node_statuses": {eff_node: AgentRunStatus.FAILED.value},
                "node_timestamps": {
                    eff_node: {
                        "started_at": started_utc.isoformat(),
                        "completed_at": datetime.now(UTC).isoformat(),
                    }
                },
                "agent_events": [start_ev],
                "errors": [
                    {
                        "agent_key": agent_key,
                        "node_name": eff_node,
                        "code": "AGENT_NODE_FAILED",
                        "message": safe_msg,
                    }
                ],
                "warnings": [f"{spec.display_name} encountered error: {safe_msg}"],
            }

        end_ts = datetime.now(UTC)
        node_status_val = (delta.get("node_statuses") or {}).get(
            eff_node, AgentRunStatus.COMPLETED.value
        )
        usage: ModelCallUsage | None = delta.pop("_model_usage", None)
        out_summary = delta.pop("_output_summary", None) or {}
        end_ev = await _finalize_agent_run_row(
            runtime,
            run_id=run_id,
            started_mono=started_mono,
            spec_display=spec.display_name,
            node_name=eff_node,
            status=AgentRunStatus(node_status_val),
            output_summary=out_summary,
            usage=usage,
            budget_before=budget_snapshot_before,
        )

        budget_after = runtime.budget_tracker.snapshot()
        tool_delta = max(0, budget_after["tool_calls"] - budget_snapshot_before["tool_calls"])
        ev_delta = max(
            0, budget_after["evidence_records"] - budget_snapshot_before["evidence_records"]
        )

        delta.setdefault("iterations_used", 1)
        delta.setdefault("tool_calls_used", tool_delta)
        delta.setdefault("evidence_count", ev_delta)
        delta.setdefault("completed_agents", [agent_key])
        delta.setdefault("node_statuses", {eff_node: node_status_val})
        delta["node_timestamps"] = {
            eff_node: {
                "started_at": started_utc.isoformat(),
                "completed_at": end_ts.isoformat(),
            }
        }
        delta["agent_events"] = [start_ev, end_ev, *(delta.get("agent_events") or [])]
        if usage is not None:
            delta["prompt_tokens"] = usage.prompt_tokens
            delta["completion_tokens"] = usage.completion_tokens
            delta["total_tokens"] = usage.total_tokens
            if usage.estimated_cost_usd is not None:
                delta["cost_records"] = [str(usage.estimated_cost_usd)]
        return delta


async def _finalize_agent_run_row(
    runtime: AutonomousAgentRuntime,
    *,
    run_id: UUID,
    started_mono: float,
    spec_display: str,
    node_name: str,
    status: AgentRunStatus,
    output_summary: dict[str, Any],
    usage: ModelCallUsage | None = None,
    error_message: str | None = None,
    budget_before: dict[str, Any] | None = None,
) -> dict[str, Any]:
    _ = budget_before
    ctx = runtime.tool_ctx
    now = datetime.now(UTC)
    duration_ms = max(0, round((time.perf_counter() - started_mono) * 1000))
    prompt_tok = usage.prompt_tokens if usage else 0
    comp_tok = usage.completion_tokens if usage else 0
    tot_tok = usage.total_tokens if usage else 0
    cost_dec = usage.estimated_cost_usd if usage else None

    async with ctx.session_factory() as session:
        repo = ResearchExecutionRepository(session)
        runs = await repo.list_agent_runs(ctx.execution_id)
        run = next((r for r in runs if r.id == run_id), None)
        if run is not None:
            run.status = status.value
            run.progress_percent = 100 if status == AgentRunStatus.COMPLETED else 80
            run.duration_ms = duration_ms
            run.model_provider = usage.provider if usage else None
            run.model_name = usage.model_name if usage else None
            run.prompt_tokens = prompt_tok
            run.completion_tokens = comp_tok
            run.total_tokens = tot_tok
            run.estimated_cost_usd = cost_dec
            run.output_summary = output_summary
            run.error_message = error_message
            run.completed_at = now

        execution = await repo.get_by_id(ctx.execution_id)
        if execution is not None:
            execution.prompt_tokens += prompt_tok
            execution.completion_tokens += comp_tok
            execution.total_tokens += tot_tok
            if cost_dec is not None:
                execution.estimated_cost_usd = (
                    execution.estimated_cost_usd or Decimal("0")
                ) + cost_dec
        await session.commit()

    ev_type = "error" if status == AgentRunStatus.FAILED else "completed"
    msg = (
        error_message
        if error_message
        else f"{spec_display} finished ({status.value}) in {duration_ms} ms"
    )
    return await runtime.emit_event(
        run_id=run_id,
        agent_name=spec_display,
        event_type=ev_type,
        message=msg,
        details={"node_name": node_name, "status": status.value, "duration_ms": duration_ms},
    )
