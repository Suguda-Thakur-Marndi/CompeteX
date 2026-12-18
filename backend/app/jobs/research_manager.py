"""Redis-backed autonomous research execution manager with LangGraph PostgreSQL checkpointing."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import MemorySaver
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool, ConnectionPool
from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agents.checkpoint import ThreadBridgedPostgresSaver
from app.agents.config import resolve_execution_budget
from app.agents.graph import build_research_graph
from app.agents.llm.provider import BaseModelProvider, LangChainModelProvider
from app.agents.nodes.base import (
    RESEARCH_CANCEL_KEY_PREFIX,
    RESEARCH_EVENT_CHANNEL_PREFIX,
    AgentRuntime,
    BudgetExceededError,
    ResearchCancelledError,
    emit_event,
)
from app.agents.state import ResearchState
from app.agents.tools.context import AgentToolContext
from app.analytics.fx_provider import build_exchange_rate_provider
from app.analytics.materializer import AnalyticsMaterializer
from app.autonomous_research.agent_registry import PHASE10_WORKFLOW_VERSION
from app.autonomous_research.approvals import (
    RESEARCH_PAUSE_KEY_PREFIX,
    ApprovalGovernanceService,
    run_approval_expiration_tick,
)
from app.autonomous_research.service import AutonomousResearchService
from app.core.config import Settings, get_settings
from app.core.exceptions import ConflictError
from app.jobs.manager import JobManager, get_job_manager
from app.jobs.reliability import (
    RESEARCH_DLQ_KEY,
    RESEARCH_LEASE_PREFIX,
    DeadLetterQueue,
    DistributedLease,
)
from app.models.agent_research import (
    ResearchDepth,
    ResearchExecution,
    ResearchExecutionStatus,
)
from app.repositories.agent_research import ResearchExecutionRepository

logger = logging.getLogger(__name__)

REDIS_RESEARCH_QUEUE_KEY = "competex:agent_research_jobs"


class ResearchExecutionManager:
    """Orchestrates Redis queueing, checkpoints, cancellation, SSE pub/sub, and recovery."""

    def __init__(
        self,
        *,
        settings: Settings,
        session_factory: async_sessionmaker[AsyncSession],
        job_manager: JobManager,
        redis_client: Redis | None = None,
        model_provider: BaseModelProvider | None = None,
        checkpointer: BaseCheckpointSaver | None = None,
    ) -> None:
        self.settings = settings
        self.session_factory = session_factory
        self.job_manager = job_manager
        self.redis_client = redis_client
        self.model_provider = model_provider or LangChainModelProvider(settings)
        self._injected_checkpointer = checkpointer

        self._pool: AsyncConnectionPool | None = None
        self._sync_pool: ConnectionPool | None = None
        self._checkpointer: BaseCheckpointSaver | None = checkpointer
        self._runtimes: dict[str, AgentRuntime] = {}
        self._local_subscribers: dict[UUID, set[asyncio.Queue[dict[str, Any]]]] = {}
        self._cancel_events: dict[UUID, asyncio.Event] = {}
        self._pause_events: dict[UUID, asyncio.Event] = {}
        self._semaphore = asyncio.Semaphore(settings.agent_max_concurrency)
        self._local_queue: asyncio.Queue[UUID] = asyncio.Queue()
        self._stop_event = asyncio.Event()
        self._worker_task: asyncio.Task[None] | None = None
        self._scheduler_task: asyncio.Task[None] | None = None
        self._active_tasks: set[asyncio.Task[None]] = set()
        self._checkpointer_lock = asyncio.Lock()
        self._scheduler_hooks: list[Callable[[], Awaitable[Any]]] = []
        self._lease = DistributedLease(
            key_prefix=RESEARCH_LEASE_PREFIX,
            redis_client=redis_client,
        )
        self._dlq = DeadLetterQueue(
            key=RESEARCH_DLQ_KEY,
            redis_client=redis_client,
            max_entries=settings.dlq_max_entries,
        )

    def add_scheduler_hook(self, callback: Callable[[], Awaitable[Any]]) -> None:
        """Register an additional async tick task inside the single existing scheduler loop."""
        if callback not in self._scheduler_hooks:
            self._scheduler_hooks.append(callback)

    async def ensure_checkpointer(self) -> BaseCheckpointSaver:
        """Lazily initialize and set up the LangGraph PostgreSQL (or memory) checkpointer."""
        async with self._checkpointer_lock:
            if self._checkpointer is not None:
                return self._checkpointer

            if not self.settings.agent_checkpoint_enabled:
                self._checkpointer = MemorySaver()
                return self._checkpointer

            try:
                loop = asyncio.get_running_loop()
                proactor_cls = getattr(asyncio, "ProactorEventLoop", None)
                if proactor_cls is not None and isinstance(loop, proactor_cls):
                    sync_pool = ConnectionPool(
                        conninfo=self.settings.postgres_sync_dsn,
                        min_size=1,
                        max_size=5,
                        open=False,
                        timeout=5.0,
                        kwargs={"autocommit": True, "row_factory": dict_row},
                    )
                    await asyncio.to_thread(sync_pool.open, True, 5.0)
                    bridged = ThreadBridgedPostgresSaver(sync_pool)
                    await asyncio.to_thread(bridged.setup)
                    self._sync_pool = sync_pool
                    self._checkpointer = bridged
                    logger.info(
                        "Initialized thread-bridged PostgreSQL checkpoint store for Proactor loop"
                    )
                    return self._checkpointer

                pool = AsyncConnectionPool(
                    conninfo=self.settings.postgres_sync_dsn,
                    min_size=1,
                    max_size=5,
                    open=False,
                    timeout=5.0,
                    kwargs={"autocommit": True, "row_factory": dict_row},
                )
                await pool.open(wait=True, timeout=5.0)
                saver = AsyncPostgresSaver(pool)
                await saver.setup()
                self._pool = pool
                self._checkpointer = saver
                logger.info("Initialized LangGraph AsyncPostgresSaver checkpoint store")
                return self._checkpointer
            except Exception as exc:
                logger.warning(
                    "Unable to initialize AsyncPostgresSaver (%s); using MemorySaver fallback",
                    exc,
                )
                self._checkpointer = MemorySaver()
                return self._checkpointer

    async def start_worker(self) -> None:
        """Initialize checkpointer, expire/reconcile approvals, recover runs, and start loops."""
        if not self.settings.agent_worker_enabled or self._worker_task is not None:
            return
        await self.ensure_checkpointer()
        self._stop_event.clear()
        await self.expire_and_recover_approvals()
        await self.recover_unfinished_executions()
        self._worker_task = asyncio.create_task(
            self._worker_loop(),
            name="competex-agent-research-worker",
        )
        self._scheduler_task = asyncio.create_task(
            self._scheduler_loop(),
            name="competex-agent-research-scheduler",
        )
        logger.info(
            "Agent research worker started (max_concurrency=%s)",
            self.settings.agent_max_concurrency,
        )

    async def expire_and_recover_approvals(self) -> dict[str, Any]:
        """Idempotently expire overdue HITL approvals and unstick interrupted awaiting runs."""
        return await run_approval_expiration_tick(
            settings=self.settings,
            session_factory=self.session_factory,
            research_manager=self,
        )

    async def signal_pause(self, execution_id: UUID) -> None:
        """Signal an active Phase 10 workflow to pause cleanly at the next node boundary."""
        ev = self._pause_events.setdefault(execution_id, asyncio.Event())
        ev.set()
        if self.redis_client is not None:
            with contextlib.suppress(RedisError, OSError):
                await self.redis_client.setex(
                    f"{RESEARCH_PAUSE_KEY_PREFIX}{execution_id}", 86400, "1"
                )

    async def clear_pause(self, execution_id: UUID) -> None:
        """Clear pause signals prior to checkpoint resumption."""
        ev = self._pause_events.get(execution_id)
        if ev is not None:
            ev.clear()
        if self.redis_client is not None:
            with contextlib.suppress(RedisError, OSError):
                await self.redis_client.delete(f"{RESEARCH_PAUSE_KEY_PREFIX}{execution_id}")

    async def stop_worker(self) -> None:
        """Gracefully stop background loops, active graph runs, and checkpoint pool."""
        self._stop_event.set()
        for loop_task in (self._worker_task, self._scheduler_task):
            if loop_task is not None:
                loop_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await loop_task
        self._worker_task = None
        self._scheduler_task = None

        for task in list(self._active_tasks):
            task.cancel()
        if self._active_tasks:
            await asyncio.gather(*self._active_tasks, return_exceptions=True)

        if self._pool is not None:
            await self._pool.close()
            self._pool = None
        if self._sync_pool is not None:
            await asyncio.to_thread(self._sync_pool.close)
            self._sync_pool = None
        if self._injected_checkpointer is None:
            self._checkpointer = None

    async def recover_unfinished_executions(self) -> int:
        """Re-queue PostgreSQL research executions interrupted across restarts."""
        async with self.session_factory() as session:
            repo = ResearchExecutionRepository(session)
            executions = await repo.list_recoverable_executions()
            recovered = 0
            for execution in executions:
                execution.status = ResearchExecutionStatus.QUEUED.value
                await self._push_to_queues(execution.id)
                recovered += 1
            await session.commit()
            if recovered:
                logger.info("Recovered %s interrupted agent research execution(s)", recovered)
            return recovered

    async def enqueue_execution(
        self,
        session: AsyncSession,
        execution: ResearchExecution,
    ) -> ResearchExecution:
        """Mark execution queued in PostgreSQL and dispatch ID to Redis/worker queue."""
        execution.status = ResearchExecutionStatus.QUEUED.value
        await session.commit()
        await self._push_to_queues(execution.id)
        reloaded = await ResearchExecutionRepository(session).get_by_id(execution.id)
        return reloaded if reloaded is not None else execution

    async def cancel_execution(
        self,
        session: AsyncSession,
        execution: ResearchExecution,
    ) -> ResearchExecution:
        """Cancel a pending, queued, running, paused, or awaiting_approval execution cleanly."""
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

        if execution.workflow_version == PHASE10_WORKFLOW_VERSION:
            await ApprovalGovernanceService(
                settings=self.settings,
                session_factory=self.session_factory,
                research_manager=self,
            ).cancel_pending_approvals_for_execution(
                session,
                execution=execution,
                actor_user_id=None,
                reason="Execution cancelled",
            )

        if self.redis_client is not None:
            try:
                await self.redis_client.setex(
                    f"{RESEARCH_CANCEL_KEY_PREFIX}{execution.id}",
                    3600,
                    "1",
                )
                await self.redis_client.delete(f"{RESEARCH_PAUSE_KEY_PREFIX}{execution.id}")
            except (RedisError, OSError) as exc:
                logger.warning(
                    "Unable to write Redis cancel key for execution_id=%s: %s",
                    execution.id,
                    exc,
                )

        ev = self._cancel_events.get(execution.id)
        if ev is not None:
            ev.set()
        pev = self._pause_events.get(execution.id)
        if pev is not None:
            pev.clear()

        if execution.status in (
            ResearchExecutionStatus.PENDING.value,
            ResearchExecutionStatus.QUEUED.value,
            ResearchExecutionStatus.PAUSED.value,
            ResearchExecutionStatus.AWAITING_APPROVAL.value,
        ):
            execution.status = ResearchExecutionStatus.CANCELLED.value
            execution.cancelled_at = datetime.now(UTC)
            execution.paused_at = None
            execution.pause_reason = None
            await session.commit()
            await self.publish_event(
                execution.id,
                {
                    "type": "cancelled",
                    "data": {"execution_id": str(execution.id), "status": "cancelled"},
                },
            )
            reloaded = await ResearchExecutionRepository(session).get_by_id(execution.id)
            if reloaded is not None:
                return reloaded
        return execution

    async def resume_execution(
        self,
        session: AsyncSession,
        execution: ResearchExecution,
    ) -> ResearchExecution:
        """Resume a failed, cancelled, paused, or verified awaiting_approval execution."""
        if execution.workflow_version == PHASE10_WORKFLOW_VERSION:
            p10_svc = AutonomousResearchService(
                settings=self.settings,
                session_factory=self.session_factory,
                job_manager=self.job_manager,
                redis_client=self.redis_client,
                model_provider=self.model_provider,
                checkpointer=self._checkpointer,
                publish_event=self.publish_event,
            )
            prepared = await p10_svc.prepare_resume(session, execution)
            await self._push_to_queues(prepared.id)
            reloaded = await ResearchExecutionRepository(session).get_by_id(prepared.id)
            return reloaded if reloaded is not None else prepared

        resumable = {
            ResearchExecutionStatus.FAILED.value,
            ResearchExecutionStatus.CANCELLED.value,
            ResearchExecutionStatus.PARTIALLY_COMPLETED.value,
        }
        if execution.status not in resumable:
            raise ConflictError(
                f"Research execution in status '{execution.status}' cannot be resumed"
            )

        if self.redis_client is not None:
            with contextlib.suppress(RedisError, OSError):
                await self.redis_client.delete(f"{RESEARCH_CANCEL_KEY_PREFIX}{execution.id}")

        ev = self._cancel_events.get(execution.id)
        if ev is not None:
            ev.clear()

        execution.status = ResearchExecutionStatus.QUEUED.value
        execution.error_summary = None
        execution.cancelled_at = None
        execution.completed_at = None
        await session.commit()
        await self._push_to_queues(execution.id)
        reloaded = await ResearchExecutionRepository(session).get_by_id(execution.id)
        return reloaded if reloaded is not None else execution

    async def run_execution_now(self, execution_id: UUID) -> None:
        """Execute or resume a research workflow inline with distributed duplicate exclusion."""
        lease_token = await self._lease.acquire(
            execution_id,
            ttl_seconds=self.settings.research_lease_ttl_seconds,
        )
        if lease_token is None:
            logger.info(
                "Skipping duplicate concurrent execution for execution_id=%s",
                execution_id,
            )
            return
        cancel_event = self._cancel_events.setdefault(execution_id, asyncio.Event())
        pause_event = self._pause_events.setdefault(execution_id, asyncio.Event())
        try:
            async with self._semaphore:
                await self._execute_graph(
                    execution_id, cancel_event=cancel_event, pause_event=pause_event
                )
        finally:
            self._cancel_events.pop(execution_id, None)
            self._pause_events.pop(execution_id, None)
            self._runtimes.pop(str(execution_id), None)
            await self._lease.release(execution_id, lease_token)

    async def get_queue_stats(self) -> dict[str, int | bool]:
        """Return live worker and DLQ telemetry for research executions."""
        return {
            "worker_running": bool(self._worker_task is not None and not self._worker_task.done()),
            "active_tasks": len(self._active_tasks),
            "dlq_depth": await self._dlq.length(),
        }

    async def _execute_graph(
        self,
        execution_id: UUID,
        *,
        cancel_event: asyncio.Event,
        pause_event: asyncio.Event | None = None,
    ) -> None:
        async with self.session_factory() as session:
            repo = ResearchExecutionRepository(session)
            execution = await repo.get_by_id(execution_id)
            if execution is None:
                logger.warning("Skipping missing research execution id=%s", execution_id)
                return

            if execution.status == ResearchExecutionStatus.CANCELLED.value or cancel_event.is_set():
                execution.status = ResearchExecutionStatus.CANCELLED.value
                execution.cancelled_at = execution.cancelled_at or datetime.now(UTC)
                await session.commit()
                return

            if execution.workflow_version == PHASE10_WORKFLOW_VERSION:
                checkpointer = await self.ensure_checkpointer()
                await session.commit()
                await AutonomousResearchService(
                    settings=self.settings,
                    session_factory=self.session_factory,
                    job_manager=self.job_manager,
                    redis_client=self.redis_client,
                    model_provider=self.model_provider,
                    checkpointer=checkpointer,
                    publish_event=self.publish_event,
                ).execute_run(
                    execution_id,
                    cancel_event=cancel_event,
                    pause_event=pause_event,
                )
                return

            execution.status = ResearchExecutionStatus.RUNNING.value
            execution.started_at = execution.started_at or datetime.now(UTC)
            await session.commit()

            tool_ctx = AgentToolContext(
                organization_id=execution.organization_id,
                execution_id=execution.id,
                project_id=execution.project_id,
                user_id=execution.created_by_id,
                session_factory=self.session_factory,
                job_manager=self.job_manager,
                settings=self.settings,
                redis_client=self.redis_client,
                cancel_event=cancel_event,
            )
            runtime = AgentRuntime(
                tool_ctx=tool_ctx,
                model_provider=self.model_provider,
                publish_event=self.publish_event,
            )
            self._runtimes[str(execution.id)] = runtime
            initial_state = self._build_initial_state(execution)
            thread_id = execution.langgraph_thread_id

        checkpointer = await self.ensure_checkpointer()
        graph = build_research_graph(
            lambda eid: self._runtimes[eid],
            checkpointer=checkpointer,
        )
        config = {"configurable": {"thread_id": thread_id}}

        try:
            existing_state = await graph.aget_state(config)
            if existing_state and existing_state.values and existing_state.next:
                logger.info(
                    "Resuming execution_id=%s from checkpoint next=%s",
                    execution_id,
                    existing_state.next,
                )
                await graph.aupdate_state(
                    config,
                    {"started_at_epoch": time.monotonic()},
                )
                await graph.ainvoke(None, config=config)
            else:
                await graph.ainvoke(initial_state, config=config)

            if self._worker_task is not None:
                refresh_task = asyncio.create_task(
                    self._refresh_analytics_safe(runtime.tool_ctx.organization_id, execution_id)
                )
                self._active_tasks.add(refresh_task)
                refresh_task.add_done_callback(self._active_tasks.discard)
        except ResearchCancelledError:
            await self._mark_terminal_error(
                execution_id=execution_id,
                runtime=runtime,
                status=ResearchExecutionStatus.CANCELLED,
                message="Research execution cancelled",
                event_type="cancelled",
            )
        except BudgetExceededError as exc:
            await self._mark_terminal_error(
                execution_id=execution_id,
                runtime=runtime,
                status=ResearchExecutionStatus.FAILED,
                message=exc.message,
                event_type="error",
            )
        except Exception as exc:
            logger.exception("Research execution failed execution_id=%s", execution_id)
            await self._mark_terminal_error(
                execution_id=execution_id,
                runtime=runtime,
                status=ResearchExecutionStatus.FAILED,
                message=f"{type(exc).__name__}: {exc}",
                event_type="error",
            )

    async def _refresh_analytics_safe(self, organization_id: UUID, execution_id: UUID) -> None:
        try:
            fx_provider = build_exchange_rate_provider(
                self.settings, redis_client=self.redis_client
            )
            materializer = AnalyticsMaterializer(
                fx_provider=fx_provider,
                stale_days=self.settings.analytics_stale_days,
            )
            async with self.session_factory() as session:
                await materializer.refresh_for_organization(
                    session,
                    organization_id=organization_id,
                    execution_id=execution_id,
                )
        except Exception:
            logger.exception(
                "Background analytics materialization failed for execution_id=%s", execution_id
            )

    async def _mark_terminal_error(
        self,
        *,
        execution_id: UUID,
        runtime: AgentRuntime,
        status: ResearchExecutionStatus,
        message: str,
        event_type: str,
    ) -> None:
        now = datetime.now(UTC)
        async with self.session_factory() as session:
            repo = ResearchExecutionRepository(session)
            execution = await repo.get_by_id(execution_id)
            if execution is not None:
                execution.status = status.value
                execution.error_summary = message[:2000]
                if status == ResearchExecutionStatus.CANCELLED:
                    execution.cancelled_at = execution.cancelled_at or now
                else:
                    execution.completed_at = now
                await session.commit()

        if status == ResearchExecutionStatus.FAILED:
            await self._dlq.push(
                item_id=execution_id,
                reason=message,
                attempts=1,
                error_code="RESEARCH_EXECUTION_FAILED",
                metadata={"organization_id": str(runtime.tool_ctx.organization_id)},
            )

        await emit_event(
            runtime,
            run_id=None,
            agent_name="Research Orchestrator",
            event_type=event_type,
            message=message,
        )
        await self.publish_event(
            execution_id,
            {
                "type": event_type,
                "data": {
                    "execution_id": str(execution_id),
                    "status": status.value,
                    "message": message,
                },
            },
        )

    def _build_initial_state(self, execution: ResearchExecution) -> ResearchState:
        depth = ResearchDepth(execution.research_depth)
        budget = resolve_execution_budget(
            depth=depth,
            settings=self.settings,
            max_duration_seconds=execution.max_duration_seconds,
            max_iterations=execution.max_iterations,
            max_collection_tasks=execution.max_collection_tasks,
            max_retries=execution.max_retries,
            max_tokens=execution.max_tokens,
            max_cost_usd=execution.max_cost_usd,
        )
        return ResearchState(
            execution_id=str(execution.id),
            organization_id=str(execution.organization_id),
            project_id=str(execution.project_id) if execution.project_id else None,
            objective=execution.objective,
            category=execution.category,
            brand_or_product=execution.brand_or_product,
            target_countries=list(execution.target_countries or ["US"]),
            research_depth=execution.research_depth,
            target_urls=list(execution.target_urls or []),
            model_provider=execution.model_provider,
            model_name=execution.model_name,
            started_at_epoch=time.monotonic(),
            max_duration_seconds=budget.max_duration_seconds,
            max_iterations=budget.max_iterations,
            max_collection_tasks=budget.max_collection_tasks,
            max_retries=budget.max_retries,
            max_tokens=budget.max_tokens,
            max_cost_usd=str(budget.max_cost_usd) if budget.max_cost_usd is not None else None,
            items_per_task=budget.items_per_task,
            stale_observation_days=budget.stale_observation_days,
            iterations_used=0,
            collection_tasks_used=0,
            prompt_tokens=0,
            completion_tokens=0,
            total_tokens=0,
            cost_records=[],
            collection_job_ids=[],
            product_ids=[],
            evidence_refs=[],
            agent_events=[],
            errors=[],
            node_statuses={},
            retry_count=0,
            retry_tasks=[],
            current_node="queued",
            progress_percent=0,
        )

    async def publish_event(self, execution_id: UUID, event: dict[str, Any]) -> None:
        """Broadcast live execution updates to local SSE queues and Redis Pub/Sub."""
        for queue in list(self._local_subscribers.get(execution_id, ())):
            with contextlib.suppress(asyncio.QueueFull):
                queue.put_nowait(event)

        if self.redis_client is not None:
            with contextlib.suppress(RedisError, OSError):
                await self.redis_client.publish(
                    f"{RESEARCH_EVENT_CHANNEL_PREFIX}{execution_id}",
                    json.dumps(event, ensure_ascii=False),
                )

    def subscribe_local(self, execution_id: UUID) -> asyncio.Queue[dict[str, Any]]:
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=200)
        self._local_subscribers.setdefault(execution_id, set()).add(queue)
        return queue

    def unsubscribe_local(self, execution_id: UUID, queue: asyncio.Queue[dict[str, Any]]) -> None:
        subs = self._local_subscribers.get(execution_id)
        if subs:
            subs.discard(queue)
            if not subs:
                self._local_subscribers.pop(execution_id, None)

    async def _push_to_queues(self, execution_id: UUID) -> None:
        pushed = False
        if self.redis_client is not None:
            try:
                await self.redis_client.rpush(REDIS_RESEARCH_QUEUE_KEY, str(execution_id))
                pushed = True
            except (RedisError, OSError) as exc:
                logger.warning(
                    "Redis research queue unavailable for execution_id=%s (%s); "
                    "using local fallback",
                    execution_id,
                    exc,
                )
        if not pushed:
            await self._local_queue.put(execution_id)

    async def _worker_loop(self) -> None:
        redis_retry_after = 0.0
        while not self._stop_event.is_set():
            execution_id: UUID | None = None
            now = time.monotonic()
            if self.redis_client is not None and now >= redis_retry_after:
                try:
                    popped = await self.redis_client.blpop(REDIS_RESEARCH_QUEUE_KEY, timeout=1)
                    if popped:
                        _, raw_id = popped
                        execution_id = UUID(str(raw_id))
                except (RedisError, OSError, ValueError):
                    redis_retry_after = time.monotonic() + 15.0
                    execution_id = None

            if execution_id is None:
                try:
                    execution_id = await asyncio.wait_for(self._local_queue.get(), timeout=0.5)
                except TimeoutError:
                    continue

            task = asyncio.create_task(self.run_execution_now(execution_id))
            self._active_tasks.add(task)
            task.add_done_callback(self._active_tasks.discard)

    async def _scheduler_loop(self) -> None:
        """Enqueue due scheduled follow-up research runs."""
        poll_interval = max(5.0, float(self.settings.agent_scheduler_poll_seconds))
        while not self._stop_event.is_set():
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=poll_interval)
                return
            except TimeoutError:
                pass
            try:
                await self.trigger_due_followups()
                await self.expire_and_recover_approvals()
                for hook in list(self._scheduler_hooks):
                    await hook()
            except Exception:
                logger.exception("Error while checking scheduled research and monitoring tasks")

    async def trigger_due_followups(self) -> int:
        """Spawn scheduled follow-up research executions whose next_scheduled_at is due."""
        now = datetime.now(UTC)
        spawned = 0
        async with self.session_factory() as session:
            repo = ResearchExecutionRepository(session)
            due = await repo.list_due_scheduled_executions(now)
            for parent in due:
                interval = parent.follow_up_interval_hours
                parent.next_scheduled_at = None
                if interval is None:
                    continue
                new_id = uuid4()
                child = await repo.create(
                    id=new_id,
                    organization_id=parent.organization_id,
                    project_id=parent.project_id,
                    created_by_id=parent.created_by_id,
                    objective=parent.objective,
                    category=parent.category,
                    brand_or_product=parent.brand_or_product,
                    target_countries=list(parent.target_countries),
                    research_depth=parent.research_depth,
                    target_urls=list(parent.target_urls),
                    status=ResearchExecutionStatus.QUEUED.value,
                    current_node="queued",
                    progress_percent=0,
                    langgraph_thread_id=str(new_id),
                    checkpoint_ns="",
                    model_provider=parent.model_provider,
                    model_name=parent.model_name,
                    max_duration_seconds=parent.max_duration_seconds,
                    max_iterations=parent.max_iterations,
                    max_collection_tasks=parent.max_collection_tasks,
                    max_retries=parent.max_retries,
                    max_tokens=parent.max_tokens,
                    max_cost_usd=parent.max_cost_usd,
                    follow_up_interval_hours=interval,
                    next_scheduled_at=now + timedelta(hours=interval),
                )
                await self._push_to_queues(child.id)
                spawned += 1
            await session.commit()
        return spawned


_research_manager: ResearchExecutionManager | None = None


def get_research_manager() -> ResearchExecutionManager:
    """Return the singleton ResearchExecutionManager bound to app session factory and Redis."""
    global _research_manager
    if _research_manager is None:
        from app.database.session import get_redis_client, get_session_factory

        _research_manager = ResearchExecutionManager(
            settings=get_settings(),
            session_factory=get_session_factory(),
            job_manager=get_job_manager(),
            redis_client=get_redis_client(),
        )
    return _research_manager


def reset_research_manager() -> None:
    """Reset the singleton ResearchExecutionManager during shutdown or test teardown."""
    global _research_manager
    _research_manager = None
