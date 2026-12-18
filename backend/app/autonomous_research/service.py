"""Application orchestration service for Phase 10 autonomous research execution & recovery."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import MemorySaver
from langgraph.errors import GraphBubbleUp
from langgraph.types import Command
from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agents.llm.provider import (
    BaseModelProvider,
    LangChainModelProvider,
    _sanitize_error_message,
)
from app.agents.nodes.base import RESEARCH_CANCEL_KEY_PREFIX
from app.agents.tools.context import AgentToolContext
from app.autonomous_research.agent_registry import PHASE10_WORKFLOW_VERSION
from app.autonomous_research.approvals import (
    EVENT_EXECUTION_CANCELLED,
    EVENT_RESUME_FAILURE,
    RESEARCH_PAUSE_KEY_PREFIX,
    ApprovalGovernanceService,
    record_audit_event,
)
from app.autonomous_research.exceptions import (
    BudgetExceededError,
    ResearchCancelledError,
)
from app.autonomous_research.execution_budget import (
    BudgetTracker,
    ExecutionBudget,
    resolve_autonomous_budget,
)
from app.autonomous_research.graph import build_autonomous_research_graph
from app.autonomous_research.runtime import AutonomousAgentRuntime
from app.autonomous_research.state import AutonomousResearchState
from app.autonomous_research.tool_registry import AgentToolRegistry
from app.core.config import Settings
from app.core.exceptions import ConflictError, NotFoundError
from app.jobs.manager import JobManager
from app.models.agent_research import (
    ResearchDepth,
    ResearchExecution,
    ResearchExecutionStatus,
)
from app.models.autonomous_research import (
    AutonomousResearchProject,
    ResearchObjective,
)
from app.repositories.agent_research import ResearchExecutionRepository

logger = logging.getLogger(__name__)


class AutonomousResearchService:
    """Executes, checkpoints, recovers, and cancels Phase 10 autonomous research runs."""

    def __init__(
        self,
        *,
        settings: Settings,
        session_factory: async_sessionmaker[AsyncSession],
        job_manager: JobManager,
        redis_client: Redis | None = None,
        model_provider: BaseModelProvider | None = None,
        checkpointer: BaseCheckpointSaver | None = None,
        tool_registry: AgentToolRegistry | None = None,
        publish_event: Callable[[UUID, dict[str, Any]], Awaitable[None]] | None = None,
    ) -> None:
        self.settings = settings
        self.session_factory = session_factory
        self.job_manager = job_manager
        self.redis_client = redis_client
        self.model_provider = model_provider or LangChainModelProvider(settings)
        self.checkpointer = checkpointer or MemorySaver()
        self.tool_registry = tool_registry or AgentToolRegistry()
        self.publish_event = publish_event
        self._runtimes: dict[str, AutonomousAgentRuntime] = {}
        self._cancel_events: dict[UUID, asyncio.Event] = {}
        self._pause_events: dict[UUID, asyncio.Event] = {}

    async def create_project_and_objective(
        self,
        session: AsyncSession,
        *,
        organization_id: UUID,
        created_by_id: UUID | None,
        name: str,
        slug: str,
        objective_title: str,
        objective_text: str,
        target_countries: list[str] | None = None,
        competitor_hints: list[str] | None = None,
        product_categories: list[str] | None = None,
        research_depth: ResearchDepth = ResearchDepth.STANDARD,
        budget_overrides: dict[str, Any] | None = None,
    ) -> tuple[AutonomousResearchProject, ResearchObjective]:
        """Persist a new AutonomousResearchProject and initial ResearchObjective cleanly."""
        proj = AutonomousResearchProject(
            organization_id=organization_id,
            created_by_id=created_by_id,
            name=name.strip(),
            slug=slug.strip(),
            target_markets=[c.strip().upper() for c in (target_countries or ["US"])],
            competitor_scope=list(competitor_hints or []),
            product_categories=list(product_categories or []),
            default_budget_json=dict(budget_overrides or {}),
        )
        session.add(proj)
        await session.flush()

        obj = ResearchObjective(
            organization_id=organization_id,
            autonomous_project_id=proj.id,
            created_by_id=created_by_id,
            version=1,
            title=objective_title.strip(),
            objective_text=objective_text.strip(),
            target_countries=[c.strip().upper() for c in (target_countries or ["US"])],
            competitor_hints=list(competitor_hints or []),
            product_categories=list(product_categories or []),
            research_depth=research_depth.value,
            budget_limits_json=dict(budget_overrides or {}),
        )
        session.add(obj)
        await session.commit()
        return proj, obj

    async def create_execution(
        self,
        session: AsyncSession,
        *,
        organization_id: UUID,
        created_by_id: UUID | None,
        objective_text: str,
        autonomous_project_id: UUID | None = None,
        objective_id: UUID | None = None,
        category: str | None = None,
        brand_or_product: str | None = None,
        target_countries: list[str] | None = None,
        target_urls: list[str] | None = None,
        research_depth: ResearchDepth = ResearchDepth.STANDARD,
        budget_overrides: dict[str, Any] | None = None,
        model_provider: str | None = None,
        model_name: str | None = None,
        idempotency_key: str | None = None,
    ) -> ResearchExecution:
        """Create an idempotent Phase 10 ResearchExecution reusing Stage 3 execution tables."""
        exec_repo = ResearchExecutionRepository(session)
        if idempotency_key:
            existing = await exec_repo.get_by_idempotency_key(
                organization_id=organization_id,
                idempotency_key=idempotency_key,
            )
            if existing is not None:
                return existing

        budget = resolve_autonomous_budget(
            depth=research_depth,
            settings=self.settings,
            overrides=budget_overrides,
        )
        exec_id = uuid4()
        row = await exec_repo.create(
            id=exec_id,
            organization_id=organization_id,
            autonomous_project_id=autonomous_project_id,
            objective_id=objective_id,
            created_by_id=created_by_id,
            objective=objective_text.strip(),
            category=category,
            brand_or_product=brand_or_product,
            target_countries=[c.strip().upper() for c in (target_countries or ["US"])],
            research_depth=research_depth.value,
            target_urls=list(target_urls or []),
            status=ResearchExecutionStatus.QUEUED.value,
            current_node="queued",
            progress_percent=0,
            langgraph_thread_id=f"p10-{exec_id}",
            checkpoint_ns="",
            workflow_version=PHASE10_WORKFLOW_VERSION,
            selected_agents=[],
            model_provider=model_provider,
            model_name=model_name,
            max_duration_seconds=budget.max_duration_seconds,
            max_iterations=budget.max_agent_executions,
            max_collection_tasks=budget.max_tool_calls,
            max_retries=budget.max_retries,
            max_tokens=budget.max_tokens,
            max_cost_usd=budget.max_cost_usd,
            idempotency_key=idempotency_key,
        )
        await session.commit()
        return row

    async def execute_run(
        self,
        execution_id: UUID,
        *,
        requested_agents: list[str] | None = None,
        budget_overrides: dict[str, Any] | None = None,
        fallback_on_llm_error: bool = True,
        allow_live_collection: bool = False,
        cancel_event: asyncio.Event | None = None,
        pause_event: asyncio.Event | None = None,
        extra_state: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Run or resume a persisted Phase 10 execution through the conditional LangGraph."""
        eff_cancel = cancel_event or self._cancel_events.setdefault(execution_id, asyncio.Event())
        eff_pause = pause_event or self._pause_events.setdefault(execution_id, asyncio.Event())
        gov = ApprovalGovernanceService(
            settings=self.settings,
            session_factory=self.session_factory,
        )

        async with self.session_factory() as session:
            repo = ResearchExecutionRepository(session)
            execution = await repo.get_by_id(execution_id)
            if execution is None:
                raise NotFoundError(f"Execution {execution_id} not found.")
            if execution.status == ResearchExecutionStatus.CANCELLED.value or eff_cancel.is_set():
                execution.status = ResearchExecutionStatus.CANCELLED.value
                execution.cancelled_at = execution.cancelled_at or datetime.now(UTC)
                await session.commit()
                return {"execution_id": str(execution_id), "status": "cancelled"}
            if execution.status == ResearchExecutionStatus.PAUSED.value or eff_pause.is_set():
                return {"execution_id": str(execution_id), "status": "paused", "interrupted": True}

            prev_status = execution.status
            prev_paused_at = execution.paused_at
            prev_pause_reason = execution.pause_reason
            execution.status = ResearchExecutionStatus.RUNNING.value
            execution.started_at = execution.started_at or datetime.now(UTC)
            await session.commit()

            depth = ResearchDepth(execution.research_depth)
            obj_budget_limits: dict[str, Any] = {}
            proj_defaults: dict[str, Any] = {}
            require_plan_appr = False
            require_action_appr = True
            if execution.autonomous_project_id is not None:
                proj_row = await session.get(
                    AutonomousResearchProject, execution.autonomous_project_id
                )
                if proj_row is not None:
                    require_plan_appr = bool(proj_row.require_plan_approval)
                    require_action_appr = bool(proj_row.require_action_approval)
                    if isinstance(proj_row.default_budget_json, dict):
                        proj_defaults = dict(proj_row.default_budget_json)
            if execution.objective_id is not None:
                obj_row = await session.get(ResearchObjective, execution.objective_id)
                if obj_row is not None and isinstance(obj_row.budget_limits_json, dict):
                    obj_budget_limits = dict(obj_row.budget_limits_json)
            exec_flags = (
                dict(execution.qa_summary_payload)
                if isinstance(execution.qa_summary_payload, dict)
                else {}
            )
            merged_overrides = {
                "max_duration_seconds": execution.max_duration_seconds,
                "max_agent_executions": execution.max_iterations,
                "max_tool_calls": execution.max_collection_tasks,
                "max_retries": execution.max_retries,
                "max_tokens": execution.max_tokens,
                "max_cost_usd": execution.max_cost_usd,
                **proj_defaults,
                **obj_budget_limits,
                **exec_flags,
                **(budget_overrides or {}),
            }
            budget = resolve_autonomous_budget(
                depth=depth, settings=self.settings, overrides=merged_overrides
            )
            tracker = BudgetTracker(budget)
            tool_ctx = AgentToolContext(
                organization_id=execution.organization_id,
                execution_id=execution.id,
                project_id=execution.project_id,
                user_id=execution.created_by_id,
                session_factory=self.session_factory,
                job_manager=self.job_manager,
                settings=self.settings,
                redis_client=self.redis_client,
                cancel_event=eff_cancel,
            )
            runtime = AutonomousAgentRuntime(
                tool_ctx=tool_ctx,
                model_provider=self.model_provider,
                budget_tracker=tracker,
                tool_registry=self.tool_registry,
                publish_event=self.publish_event,
                pause_event=eff_pause,
            )
            self._runtimes[str(execution.id)] = runtime
            gov_flags: dict[str, Any] = {
                "require_plan_approval": bool(
                    merged_overrides.get("require_plan_approval", require_plan_appr)
                ),
                "require_action_approval": bool(
                    merged_overrides.get("require_action_approval", require_action_appr)
                ),
                "require_budget_approval": bool(
                    merged_overrides.get("require_budget_approval", False)
                ),
                "require_scope_change_approval": bool(
                    merged_overrides.get("require_scope_change_approval", False)
                ),
                "require_recommendation_approval": bool(
                    merged_overrides.get("require_recommendation_approval", False)
                ),
                "require_separation_of_duties": bool(
                    merged_overrides.get(
                        "require_separation_of_duties",
                        merged_overrides.get(
                            "separation_of_duties",
                            self.settings.autonomous_approval_require_separation_of_duties,
                        ),
                    )
                ),
                "consequential_actions": list(merged_overrides.get("consequential_actions") or []),
                "proposed_scope_changes": dict(
                    merged_overrides.get("proposed_scope_changes") or {}
                ),
            }
            if extra_state:
                gov_flags.update(extra_state)
            initial_state = _build_initial_state(
                execution=execution,
                budget=budget,
                requested_agents=requested_agents or list(execution.selected_agents or []),
                fallback_on_llm_error=fallback_on_llm_error,
                allow_live_collection=bool(
                    merged_overrides.get("allow_live_collection", allow_live_collection)
                ),
                extra_state=gov_flags,
            )
            thread_id = execution.langgraph_thread_id

        graph = build_autonomous_research_graph(
            lambda eid: self._runtimes[eid],
            checkpointer=self.checkpointer,
        )
        config = {"configurable": {"thread_id": thread_id}}

        try:
            existing_state = await graph.aget_state(config)
            if existing_state and existing_state.values and existing_state.next:
                logger.info(
                    "Resuming Phase 10 execution_id=%s from checkpoint next=%s",
                    execution_id,
                    existing_state.next,
                )
                vals = dict(existing_state.values)
                tracker.total_tokens = int(vals.get("total_tokens") or 0)
                tracker.tool_calls = int(vals.get("tool_calls_used") or 0)
                tracker.retries = int(vals.get("retry_count") or 0)
                tracker.reset_start_clock()

                interrupts = [
                    it
                    for t in (getattr(existing_state, "tasks", None) or ())
                    for it in (getattr(t, "interrupts", None) or ())
                ]
                pending_gate = next(
                    (
                        n
                        for n in (existing_state.next or ())
                        if n in {"plan_approval_gate", "action_approval_gate"}
                    ),
                    None,
                )
                if interrupts or pending_gate is not None:
                    resume_payload: Any
                    if interrupts:
                        resume_map: dict[str, Any] = {}
                        for it in interrupts:
                            it_val = dict(it.value or {}) if isinstance(it.value, dict) else {}
                            gate_name = it_val.get("gate") or pending_gate
                            if gate_name == "manual_pause":
                                resume_map[it.id] = {"decision": "resume"}
                            else:
                                hint = (
                                    UUID(str(it_val["approval_id"]))
                                    if it_val.get("approval_id")
                                    else None
                                )
                                async with self.session_factory() as vsess:
                                    erow = await ResearchExecutionRepository(vsess).get_by_id(
                                        execution_id
                                    )
                                    assert erow is not None
                                    verified = await gov.verify_approval_for_resume(
                                        vsess,
                                        execution=erow,
                                        gate_node=gate_name,
                                        approval_id_hint=hint,
                                        allow_rejected_redirect=True,
                                        consume=False,
                                    )
                                    resume_map[it.id] = {
                                        "approval_id": str(verified.id),
                                        "decision": verified.status,
                                    }
                        resume_payload = (
                            next(iter(resume_map.values())) if len(resume_map) == 1 else resume_map
                        )
                    else:
                        async with self.session_factory() as vsess:
                            erow = await ResearchExecutionRepository(vsess).get_by_id(execution_id)
                            assert erow is not None
                            verified = await gov.verify_approval_for_resume(
                                vsess,
                                execution=erow,
                                gate_node=pending_gate,
                                allow_rejected_redirect=True,
                                consume=False,
                            )
                            resume_payload = (
                                {
                                    "approval_id": str(verified.id),
                                    "decision": verified.status,
                                }
                                if verified
                                else {"decision": "resume"}
                            )

                    cmd_update: dict[str, Any] = {"started_at_epoch": time.monotonic()}
                    if gov_flags:
                        # Allow resuming with newly persisted objective scope changes
                        for k in ("proposed_scope_changes", "consequential_actions"):
                            if gov_flags.get(k):
                                cmd_update[k] = gov_flags[k]
                    final_state = await graph.ainvoke(
                        Command(resume=resume_payload, update=cmd_update),
                        config=config,
                    )
                else:
                    await graph.aupdate_state(
                        config,
                        {"started_at_epoch": time.monotonic()},
                    )
                    final_state = await graph.ainvoke(None, config=config)
            else:
                final_state = await graph.ainvoke(initial_state, config=config)

            if "__interrupt__" in final_state and final_state["__interrupt__"]:
                async with self.session_factory() as rsess:
                    latest_exec = await ResearchExecutionRepository(rsess).get_by_id(execution_id)
                    cur_status = (
                        latest_exec.status
                        if latest_exec is not None
                        else ResearchExecutionStatus.AWAITING_APPROVAL.value
                    )
                return {
                    "execution_id": str(execution_id),
                    "status": cur_status,
                    "interrupted": True,
                    "interrupt_count": len(final_state["__interrupt__"]),
                }
            return dict(final_state)
        except GraphBubbleUp:
            async with self.session_factory() as rsess:
                latest_exec = await ResearchExecutionRepository(rsess).get_by_id(execution_id)
                cur_status = (
                    latest_exec.status
                    if latest_exec is not None
                    else ResearchExecutionStatus.PAUSED.value
                )
            return {"execution_id": str(execution_id), "status": cur_status, "interrupted": True}
        except ConflictError as exc:
            safe_msg = _sanitize_error_message(exc.message)
            async with self.session_factory() as esess:
                erow = await ResearchExecutionRepository(esess).get_by_id(execution_id)
                if erow is not None and erow.status == ResearchExecutionStatus.RUNNING.value:
                    erow.status = prev_status
                    erow.paused_at = prev_paused_at
                    erow.pause_reason = prev_pause_reason
                cur_stat = erow.status if erow is not None else ResearchExecutionStatus.FAILED.value
                await record_audit_event(
                    esess,
                    organization_id=erow.organization_id if erow else execution.organization_id,
                    execution_id=execution_id,
                    event_type=EVENT_RESUME_FAILURE,
                    message=f"Checkpoint resume blocked cleanly: {safe_msg}",
                )
                await esess.commit()
            return {
                "execution_id": str(execution_id),
                "status": cur_stat,
                "error": safe_msg,
            }
        except ResearchCancelledError:
            await self._mark_terminal_error(
                execution_id=execution_id,
                runtime=runtime,
                status=ResearchExecutionStatus.CANCELLED,
                message="Autonomous research execution cancelled",
                event_type="cancelled",
            )
            return {"execution_id": str(execution_id), "status": "cancelled"}
        except BudgetExceededError as exc:
            await self._mark_terminal_error(
                execution_id=execution_id,
                runtime=runtime,
                status=ResearchExecutionStatus.FAILED,
                message=exc.message,
                event_type="error",
            )
            return {"execution_id": str(execution_id), "status": "failed", "error": exc.message}
        except Exception as exc:
            safe_msg = _sanitize_error_message(f"{type(exc).__name__}: {exc}")
            logger.exception("Phase 10 execution failed execution_id=%s", execution_id)
            await self._mark_terminal_error(
                execution_id=execution_id,
                runtime=runtime,
                status=ResearchExecutionStatus.FAILED,
                message=safe_msg,
                event_type="error",
            )
            return {"execution_id": str(execution_id), "status": "failed", "error": safe_msg}
        finally:
            self._cancel_events.pop(execution_id, None)
            self._pause_events.pop(execution_id, None)
            self._runtimes.pop(str(execution_id), None)

    async def cancel_execution(
        self,
        session: AsyncSession,
        execution: ResearchExecution,
    ) -> ResearchExecution:
        """Cancel a pending, queued, running, paused, or awaiting_approval Phase 10 execution."""
        cancellable = {
            ResearchExecutionStatus.PENDING.value,
            ResearchExecutionStatus.QUEUED.value,
            ResearchExecutionStatus.RUNNING.value,
            ResearchExecutionStatus.PAUSED.value,
            ResearchExecutionStatus.AWAITING_APPROVAL.value,
        }
        if execution.status not in cancellable:
            raise ConflictError(
                f"Research execution in status '{execution.status}' cannot be cancelled"
            )
        gov = ApprovalGovernanceService(
            settings=self.settings,
            session_factory=self.session_factory,
        )
        await gov.cancel_pending_approvals_for_execution(
            session,
            execution=execution,
            actor_user_id=None,
            reason="Execution cancelled",
        )
        if self.redis_client is not None:
            with contextlib.suppress(RedisError, OSError):
                await self.redis_client.setex(
                    f"{RESEARCH_CANCEL_KEY_PREFIX}{execution.id}", 3600, "1"
                )
                await self.redis_client.delete(f"{RESEARCH_PAUSE_KEY_PREFIX}{execution.id}")
        ev = self._cancel_events.get(execution.id)
        if ev is not None:
            ev.set()
        pev = self._pause_events.get(execution.id)
        if pev is not None:
            pev.clear()

        execution.status = ResearchExecutionStatus.CANCELLED.value
        execution.cancelled_at = datetime.now(UTC)
        execution.paused_at = None
        execution.pause_reason = None
        await record_audit_event(
            session,
            organization_id=execution.organization_id,
            execution_id=execution.id,
            event_type=EVENT_EXECUTION_CANCELLED,
            message="Execution cancelled cleanly.",
        )
        await session.commit()
        return execution

    async def prepare_resume(
        self,
        session: AsyncSession,
        execution: ResearchExecution,
    ) -> ResearchExecution:
        """Reset error/cancel/pause markers & verify approvals before resuming checkpoint."""
        resumable = {
            ResearchExecutionStatus.FAILED.value,
            ResearchExecutionStatus.CANCELLED.value,
            ResearchExecutionStatus.PARTIALLY_COMPLETED.value,
            ResearchExecutionStatus.PAUSED.value,
            ResearchExecutionStatus.AWAITING_APPROVAL.value,
        }
        if execution.status not in resumable:
            raise ConflictError(
                f"Research execution in status '{execution.status}' cannot be resumed"
            )
        if execution.status == ResearchExecutionStatus.AWAITING_APPROVAL.value:
            gov = ApprovalGovernanceService(
                settings=self.settings,
                session_factory=self.session_factory,
            )
            gate_hint = (
                execution.current_node
                if execution.current_node in {"plan_approval_gate", "action_approval_gate"}
                else None
            )
            await gov.verify_approval_for_resume(
                session,
                execution=execution,
                gate_node=gate_hint,
                allow_rejected_redirect=False,
                consume=False,
            )
        if self.redis_client is not None:
            with contextlib.suppress(RedisError, OSError):
                await self.redis_client.delete(f"{RESEARCH_CANCEL_KEY_PREFIX}{execution.id}")
                await self.redis_client.delete(f"{RESEARCH_PAUSE_KEY_PREFIX}{execution.id}")
        ev = self._cancel_events.get(execution.id)
        if ev is not None:
            ev.clear()
        pev = self._pause_events.get(execution.id)
        if pev is not None:
            pev.clear()
        execution.status = ResearchExecutionStatus.QUEUED.value
        execution.error_summary = None
        execution.cancelled_at = None
        execution.completed_at = None
        execution.paused_at = None
        execution.pause_reason = None
        await session.commit()
        return execution

    async def _mark_terminal_error(
        self,
        *,
        execution_id: UUID,
        runtime: AutonomousAgentRuntime,
        status: ResearchExecutionStatus,
        message: str,
        event_type: str,
    ) -> None:
        now = datetime.now(UTC)
        clean_msg = _sanitize_error_message(message)[:2000]
        async with self.session_factory() as session:
            repo = ResearchExecutionRepository(session)
            row = await repo.get_by_id(execution_id)
            if row is not None:
                row.status = status.value
                row.error_summary = clean_msg
                if status == ResearchExecutionStatus.CANCELLED:
                    row.cancelled_at = row.cancelled_at or now
                else:
                    row.completed_at = now
                await session.commit()
        await runtime.emit_event(
            run_id=None,
            agent_name="Research Orchestrator",
            event_type=event_type,
            message=clean_msg,
        )


def _build_initial_state(
    *,
    execution: ResearchExecution,
    budget: ExecutionBudget,
    requested_agents: list[str],
    fallback_on_llm_error: bool,
    allow_live_collection: bool,
    extra_state: dict[str, Any] | None = None,
) -> AutonomousResearchState:
    state = AutonomousResearchState(
        execution_id=str(execution.id),
        organization_id=str(execution.organization_id),
        project_id=str(execution.project_id) if execution.project_id else None,
        autonomous_project_id=(
            str(execution.autonomous_project_id) if execution.autonomous_project_id else None
        ),
        objective_id=str(execution.objective_id) if execution.objective_id else None,
        execution_plan_id=(
            str(execution.execution_plan_id) if execution.execution_plan_id else None
        ),
        created_by_id=str(execution.created_by_id) if execution.created_by_id else None,
        objective_title=execution.objective[:200],
        objective_text=execution.objective,
        category=execution.category,
        brand_or_product=execution.brand_or_product,
        target_countries=list(execution.target_countries or ["US"]),
        competitor_hints=[],
        product_categories=[execution.category] if execution.category else [],
        research_depth=execution.research_depth,
        target_urls=list(execution.target_urls or []),
        requested_agents=requested_agents,
        model_provider=execution.model_provider,
        model_name=execution.model_name,
        fallback_on_llm_error=fallback_on_llm_error,
        allow_live_collection=allow_live_collection,
        started_at_epoch=time.monotonic(),
        budget_limits=budget.to_dict(),
        max_duration_seconds=budget.max_duration_seconds,
        max_retries=budget.max_retries,
        per_agent_timeout_seconds=budget.per_agent_timeout_seconds,
        stale_observation_days=budget.stale_observation_days,
        iterations_used=0,
        tool_calls_used=0,
        prompt_tokens=0,
        completion_tokens=0,
        total_tokens=0,
        cost_records=[],
        evidence_count=0,
        findings=[],
        evidence_links=[],
        agent_events=[],
        errors=[],
        warnings=[],
        completed_agents=[],
        node_statuses={},
        node_timestamps={},
        retry_count=0,
        retry_targets=[],
        qa_pass_count=0,
        recommendations=[],
        gate_decisions={},
    )
    if extra_state:
        for k, v in extra_state.items():
            state[k] = v  # type: ignore[literal-required]
    return state
