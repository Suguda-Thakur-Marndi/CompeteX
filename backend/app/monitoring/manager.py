"""Redis-backed bounded worker, PostgreSQL lock coordinator, and recovery manager for monitoring."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.analytics.fx_provider import BaseExchangeRateProvider, build_exchange_rate_provider
from app.analytics.materializer import AnalyticsMaterializer
from app.collectors.validation.product_validator import is_valid_http_url
from app.core.config import Settings, get_settings
from app.core.exceptions import ConflictError
from app.jobs.manager import JobManager, get_job_manager
from app.jobs.research_manager import ResearchExecutionManager, get_research_manager
from app.models.collection_job import CollectionJob, CollectionJobStatus
from app.models.monitoring import (
    AlertRule,
    MonitoringConfiguration,
    MonitoringExecution,
    MonitoringExecutionStatus,
    MonitoringFrequency,
)
from app.models.price_observation import PriceObservation  # noqa: F401
from app.models.product import Product
from app.models.research_source import ResearchSource
from app.monitoring.alerts.engine import AlertEngine
from app.monitoring.change_detection.engine import ChangeDetectionEngine
from app.monitoring.config import compute_next_run_at
from app.monitoring.research_triggers import AutomatedResearchTriggerService
from app.notifications.provider import BaseEmailProvider, build_email_provider
from app.notifications.service import NotificationDispatcher

logger = logging.getLogger(__name__)

REDIS_MONITORING_QUEUE_KEY = "competex:monitoring_jobs"
REDIS_MONITORING_CANCEL_PREFIX = "competex:monitoring_cancel:"
REDIS_MONITORING_HB_PREFIX = "competex:monitoring_hb:"


class MonitoringManager:
    """Coordinates distributed DB locking, Redis worker queues, execution, and recovery."""

    def __init__(
        self,
        *,
        settings: Settings,
        session_factory: async_sessionmaker[AsyncSession],
        job_manager: JobManager,
        research_manager: ResearchExecutionManager,
        redis_client: Redis | None = None,
        fx_provider: BaseExchangeRateProvider | None = None,
        email_provider: BaseEmailProvider | None = None,
    ) -> None:
        self.settings = settings
        self.session_factory = session_factory
        self.job_manager = job_manager
        self.research_manager = research_manager
        self.redis_client = redis_client
        self.fx_provider = fx_provider or build_exchange_rate_provider(
            settings,
            redis_client=redis_client,
            session_factory=session_factory,
        )
        self.email_provider = email_provider or build_email_provider(settings)

        self.worker_id = f"mon-worker-{uuid4().hex[:8]}"
        self._semaphore = asyncio.Semaphore(settings.monitoring_max_concurrency)
        self._local_queue: asyncio.Queue[UUID] = asyncio.Queue()
        self._cancel_events: dict[UUID, asyncio.Event] = {}
        self._active_tasks: set[asyncio.Task[None]] = set()
        self._stop_event = asyncio.Event()
        self._worker_task: asyncio.Task[None] | None = None

    async def start_worker(self) -> None:
        """Recover interrupted monitoring runs and start bounded worker consumption."""
        if not self.settings.monitoring_worker_enabled or self._worker_task is not None:
            return
        self._stop_event.clear()
        await self.publish_heartbeat()
        await self.recover_unfinished_executions()
        self._worker_task = asyncio.create_task(
            self._worker_loop(),
            name="competex-monitoring-worker",
        )
        logger.info(
            "Monitoring worker started (max_concurrency=%s, worker_id=%s)",
            self.settings.monitoring_max_concurrency,
            self.worker_id,
        )

    async def stop_worker(self) -> None:
        """Gracefully stop monitoring queue consumption and cancel active tasks cleanly."""
        self._stop_event.set()
        if self._worker_task is not None:
            self._worker_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._worker_task
            self._worker_task = None

        for task in list(self._active_tasks):
            task.cancel()
        if self._active_tasks:
            await asyncio.gather(*self._active_tasks, return_exceptions=True)
        await self._clear_heartbeat()

    async def publish_heartbeat(self) -> None:
        """Advertise live worker liveness in Redis so peers do not steal active leases."""
        if self.redis_client is not None:
            with contextlib.suppress(RedisError, OSError):
                await self.redis_client.setex(
                    f"{REDIS_MONITORING_HB_PREFIX}{self.worker_id}",
                    60,
                    "alive",
                )

    async def _clear_heartbeat(self) -> None:
        if self.redis_client is not None:
            with contextlib.suppress(RedisError, OSError):
                await self.redis_client.delete(f"{REDIS_MONITORING_HB_PREFIX}{self.worker_id}")

    async def _is_peer_alive(self, worker_id: str) -> bool:
        if self.redis_client is None:
            return False
        try:
            return bool(await self.redis_client.exists(f"{REDIS_MONITORING_HB_PREFIX}{worker_id}"))
        except (RedisError, OSError):
            return True

    async def recover_unfinished_executions(self) -> int:
        """Re-queue interrupted monitoring runs without stealing unexpired peer leases."""
        now = datetime.now(UTC)
        recovered = 0
        queued_in_redis: set[str] = set()
        if self.redis_client is not None:
            with contextlib.suppress(RedisError, OSError):
                raw_items = await self.redis_client.lrange(REDIS_MONITORING_QUEUE_KEY, 0, -1)
                queued_in_redis = {str(item) for item in raw_items}

        async with self.session_factory() as session:
            stmt = select(MonitoringExecution).where(
                MonitoringExecution.status.in_(
                    [
                        MonitoringExecutionStatus.QUEUED.value,
                        MonitoringExecutionStatus.RUNNING.value,
                    ]
                )
            )
            rows = list((await session.execute(stmt)).scalars().all())
            for exec_row in rows:
                cfg = await session.get(MonitoringConfiguration, exec_row.monitoring_config_id)
                lease_active = (
                    cfg is not None
                    and cfg.lock_owner is not None
                    and not cfg.lock_owner.startswith("queued:")
                    and cfg.lock_owner != self.worker_id
                    and cfg.lock_expires_at is not None
                    and cfg.lock_expires_at > now
                    and await self._is_peer_alive(cfg.lock_owner)
                )
                if exec_row.status == MonitoringExecutionStatus.RUNNING.value and lease_active:
                    # Active lease still held by another live API instance; do not preempt it.
                    continue

                if (
                    exec_row.status == MonitoringExecutionStatus.QUEUED.value
                    and str(exec_row.id) in queued_in_redis
                    and (cfg is None or cfg.lock_expires_at is None or cfg.lock_expires_at > now)
                ):
                    continue

                if exec_row.attempts < exec_row.max_attempts:
                    exec_row.status = MonitoringExecutionStatus.QUEUED.value
                    exec_row.trigger_mode = "recovery"
                    if cfg is not None:
                        cfg.lock_owner = None
                        cfg.locked_at = None
                        cfg.lock_expires_at = None
                    await self._push_to_queues(exec_row.id)
                    recovered += 1
                else:
                    exec_row.status = MonitoringExecutionStatus.FAILED.value
                    exec_row.error_summary = "Monitoring execution interrupted after max attempts"
                    exec_row.completed_at = now
                    if cfg is not None:
                        cfg.lock_owner = None
                        cfg.locked_at = None
                        cfg.lock_expires_at = None
            await session.commit()
        if recovered:
            logger.info("Recovered %s interrupted monitoring execution(s)", recovered)
        return recovered

    async def run_scheduler_tick(self) -> dict[str, int]:
        """Unified scheduler tick hook executed inside ResearchExecutionManager._scheduler_loop."""
        due_runs = await self.trigger_due_monitors()
        async with self.session_factory() as session:
            dispatcher = NotificationDispatcher(
                email_provider=self.email_provider,
                max_attempts=self.settings.notification_max_retries,
            )
            retried = await dispatcher.retry_failed_deliveries(session)
            digests = await dispatcher.send_due_digests(session)
            await session.commit()
        return {"monitors_queued": due_runs, "emails_retried": retried, "digests_sent": digests}

    async def trigger_due_monitors(self, *, now: datetime | None = None) -> int:
        """Atomically claim due enabled monitors with DB row locking and enqueue runs."""
        ref_now = now or datetime.now(UTC)
        queued_count = 0
        lock_exp = ref_now + timedelta(seconds=self.settings.monitoring_lock_ttl_seconds)

        async with self.session_factory() as session:
            # Row-level SKIP LOCKED prevents multiple schedulers/workers picking the same config
            due_stmt = (
                select(MonitoringConfiguration)
                .where(
                    MonitoringConfiguration.enabled.is_(True),
                    MonitoringConfiguration.status == "active",
                    MonitoringConfiguration.frequency != MonitoringFrequency.MANUAL.value,
                    MonitoringConfiguration.next_run_at.is_not(None),
                    MonitoringConfiguration.next_run_at <= ref_now,
                    (
                        MonitoringConfiguration.lock_owner.is_(None)
                        | (MonitoringConfiguration.lock_expires_at < ref_now)
                    ),
                )
                .with_for_update(skip_locked=True)
                .limit(20)
            )
            due_configs = list((await session.execute(due_stmt)).scalars().all())
            for cfg in due_configs:
                if await self._org_daily_runs_exceeded(session, cfg.organization_id, ref_now):
                    cfg.next_run_at = ref_now + timedelta(hours=1)
                    continue
                if await self._has_active_execution(session, cfg.id):
                    continue

                exec_row = MonitoringExecution(
                    id=uuid4(),
                    organization_id=cfg.organization_id,
                    monitoring_config_id=cfg.id,
                    status=MonitoringExecutionStatus.QUEUED.value,
                    trigger_mode="scheduled",
                    max_attempts=cfg.max_retries,
                )
                session.add(exec_row)
                await session.flush()
                # Tag lock with execution UUID so any live worker popping Redis can claim it cleanly
                cfg.lock_owner = f"queued:{exec_row.id}"
                cfg.locked_at = ref_now
                cfg.lock_expires_at = lock_exp
                cfg.next_run_at = compute_next_run_at(
                    cfg.frequency,
                    now=ref_now,
                    min_interval_minutes=self.settings.monitoring_min_interval_minutes,
                )
                await self._push_to_queues(exec_row.id)
                queued_count += 1
            await session.commit()

        return queued_count

    async def enqueue_manual_run(
        self,
        session: AsyncSession,
        config: MonitoringConfiguration,
    ) -> MonitoringExecution:
        """Queue an explicit user-triggered monitoring run respecting concurrency & quota limits."""
        now = datetime.now(UTC)
        if await self._org_daily_runs_exceeded(session, config.organization_id, now):
            raise ConflictError("Organization daily monitoring run quota exceeded")
        if await self._has_active_execution(session, config.id):
            raise ConflictError("Monitoring configuration already has an active/queued execution")
        if config.lock_owner and config.lock_expires_at and config.lock_expires_at > now:
            raise ConflictError("Monitoring configuration is currently locked by an active worker")

        exec_row = MonitoringExecution(
            id=uuid4(),
            organization_id=config.organization_id,
            monitoring_config_id=config.id,
            status=MonitoringExecutionStatus.QUEUED.value,
            trigger_mode="manual",
            max_attempts=config.max_retries,
        )
        session.add(exec_row)
        await session.commit()
        await self._push_to_queues(exec_row.id)
        reloaded = await session.get(MonitoringExecution, exec_row.id)
        return reloaded or exec_row

    async def cancel_execution(self, execution_id: UUID) -> None:
        if self.redis_client is not None:
            with contextlib.suppress(RedisError, OSError):
                await self.redis_client.setex(
                    f"{REDIS_MONITORING_CANCEL_PREFIX}{execution_id}", 3600, "1"
                )
        ev = self._cancel_events.get(execution_id)
        if ev is not None:
            ev.set()

    async def run_execution_now(self, execution_id: UUID) -> MonitoringExecution | None:
        """Execute a single monitoring run cleanly under DB lock, semaphore, and timeout."""
        cancel_ev = self._cancel_events.setdefault(execution_id, asyncio.Event())
        try:
            async with self._semaphore:
                return await self._execute_locked(execution_id, cancel_event=cancel_ev)
        finally:
            self._cancel_events.pop(execution_id, None)

    async def _execute_locked(
        self,
        execution_id: UUID,
        *,
        cancel_event: asyncio.Event,
    ) -> MonitoringExecution | None:
        now = datetime.now(UTC)
        config_id: UUID | None = None
        lock_acquired = False

        async with self.session_factory() as session:
            exec_row = await session.get(MonitoringExecution, execution_id)
            if exec_row is None:
                return None
            if exec_row.status != MonitoringExecutionStatus.QUEUED.value:
                return exec_row

            cfg = await session.get(MonitoringConfiguration, exec_row.monitoring_config_id)
            if cfg is None:
                exec_row.status = MonitoringExecutionStatus.FAILED.value
                exec_row.error_summary = "Monitoring configuration deleted"
                exec_row.completed_at = now
                await session.commit()
                return exec_row

            config_id = cfg.id
            lock_exp = now + timedelta(seconds=self.settings.monitoring_lock_ttl_seconds)
            # Atomic compare-and-swap DB lock so two workers never run the same monitor together
            claim_stmt = (
                update(MonitoringConfiguration)
                .where(
                    MonitoringConfiguration.id == cfg.id,
                    (
                        MonitoringConfiguration.lock_owner.is_(None)
                        | (MonitoringConfiguration.lock_owner == self.worker_id)
                        | (MonitoringConfiguration.lock_owner == f"queued:{execution_id}")
                        | (MonitoringConfiguration.lock_expires_at < now)
                    ),
                )
                .values(lock_owner=self.worker_id, locked_at=now, lock_expires_at=lock_exp)
                .returning(MonitoringConfiguration.id)
            )
            claimed = (await session.execute(claim_stmt)).scalar_one_or_none()
            if claimed is None:
                logger.info(
                    "Skipping duplicate execution_id=%s for already locked monitor_id=%s",
                    execution_id,
                    cfg.id,
                )
                return exec_row

            lock_acquired = True
            exec_row.status = MonitoringExecutionStatus.RUNNING.value
            exec_row.attempts += 1
            exec_row.started_at = now
            await session.commit()
            timeout_sec = max(15, int(cfg.timeout_seconds))

        try:
            await asyncio.wait_for(
                self._perform_monitoring_cycle(execution_id, cancel_event=cancel_event),
                timeout=float(timeout_sec),
            )
        except TimeoutError:
            async with self.session_factory() as session:
                exec_row = await session.get(MonitoringExecution, execution_id)
                if exec_row is not None:
                    exec_row.status = MonitoringExecutionStatus.FAILED.value
                    exec_row.error_summary = f"Monitoring execution timed out after {timeout_sec}s"
                    exec_row.completed_at = datetime.now(UTC)
                    cfg = await session.get(MonitoringConfiguration, exec_row.monitoring_config_id)
                    if cfg is not None:
                        cfg.last_run_at = datetime.now(UTC)
                        cfg.last_error_summary = exec_row.error_summary
                    await session.commit()
        except Exception as exc:
            logger.exception("Monitoring execution failed execution_id=%s", execution_id)
            async with self.session_factory() as session:
                exec_row = await session.get(MonitoringExecution, execution_id)
                if exec_row is not None:
                    exec_row.status = MonitoringExecutionStatus.FAILED.value
                    exec_row.error_summary = f"{type(exc).__name__}: {str(exc)[:400]}"
                    exec_row.completed_at = datetime.now(UTC)
                    cfg = await session.get(MonitoringConfiguration, exec_row.monitoring_config_id)
                    if cfg is not None:
                        cfg.last_run_at = datetime.now(UTC)
                        cfg.last_error_summary = exec_row.error_summary
                    await session.commit()
        finally:
            if lock_acquired and config_id is not None:
                async with self.session_factory() as session:
                    await session.execute(
                        update(MonitoringConfiguration)
                        .where(
                            MonitoringConfiguration.id == config_id,
                            MonitoringConfiguration.lock_owner == self.worker_id,
                        )
                        .values(lock_owner=None, locked_at=None, lock_expires_at=None)
                    )
                    await session.commit()

        async with self.session_factory() as session:
            return await session.get(MonitoringExecution, execution_id)

    async def _perform_monitoring_cycle(
        self,
        execution_id: UUID,
        *,
        cancel_event: asyncio.Event,
    ) -> None:
        now = datetime.now(UTC)
        async with self.session_factory() as session:
            exec_row = await session.get(MonitoringExecution, execution_id)
            cfg = (
                await session.get(MonitoringConfiguration, exec_row.monitoring_config_id)
                if exec_row
                else None
            )
            if exec_row is None or cfg is None:
                return

            # 1. Execute permitted collection jobs when URL/source targets are configured
            job_ids: list[str] = []
            source_failures: dict[str, str] = {}
            source_health: dict[str, str] = {}
            collection_attempted = False

            raw_targets = [str(t).strip() for t in (cfg.target_identifiers or []) if str(t).strip()]
            url_targets = [t for t in raw_targets if is_valid_http_url(t)]
            query_targets = [t for t in raw_targets if not is_valid_http_url(t)]
            if cfg.selected_sources and raw_targets:
                sources_rows = list(
                    (
                        await session.execute(
                            select(ResearchSource).where(
                                ResearchSource.source_key.in_(cfg.selected_sources),
                                ResearchSource.is_active.is_(True),
                            )
                        )
                    )
                    .scalars()
                    .all()
                )
                for src in sources_rows:
                    targets_for_source: list[tuple[str | None, str | None]] = []
                    if src.source_type == "api":
                        if url_targets:
                            targets_for_source.extend((u, None) for u in url_targets[:5])
                        for q in query_targets[:5]:
                            resolved_query = q
                            try:
                                prod_obj = await session.get(Product, UUID(q))
                                if prod_obj is not None:
                                    resolved_query = (
                                        prod_obj.gtin or prod_obj.external_id or prod_obj.title
                                    )
                            except ValueError:
                                pass
                            targets_for_source.append((None, resolved_query))
                    else:
                        targets_for_source.extend((u, None) for u in url_targets[:5])

                    for target_url, query_text in targets_for_source:
                        collection_attempted = True
                        method = "api" if src.source_type == "api" else "http"
                        job = CollectionJob(
                            organization_id=cfg.organization_id,
                            market_id=cfg.market_id,
                            source_id=src.id,
                            created_by_id=cfg.created_by_id,
                            target_url=target_url,
                            query=query_text,
                            collection_method=method,
                            use_proxy=False,
                            max_items=25,
                            status=CollectionJobStatus.QUEUED.value,
                        )
                        session.add(job)
                        await session.flush()
                        job_ids.append(str(job.id))
                        await session.commit()
                        await self.job_manager.run_job_now(job.id)
                        reloaded_job = await session.get(CollectionJob, job.id)
                        if reloaded_job is not None and reloaded_job.status in (
                            CollectionJobStatus.FAILED.value,
                            CollectionJobStatus.CANCELLED.value,
                        ):
                            err_msg = reloaded_job.error_summary or reloaded_job.status
                            source_failures[src.source_key] = err_msg
                            source_health[src.source_key] = "failed"
                        else:
                            source_health[src.source_key] = "ok"

            if cancel_event.is_set():
                exec_row.status = MonitoringExecutionStatus.CANCELLED.value
                exec_row.cancelled_at = datetime.now(UTC)
                await session.commit()
                return

            # 2. Refresh Phase 4 analytics benchmarks smoothly when any collection completed
            if job_ids and not source_failures:
                await AnalyticsMaterializer(
                    fx_provider=self.fx_provider,
                    stale_days=self.settings.analytics_stale_days,
                ).refresh_for_organization(session, organization_id=cfg.organization_id)

            # 3. Run deterministic ChangeDetectionEngine
            detector = ChangeDetectionEngine(
                fx_provider=self.fx_provider,
                stale_days=self.settings.analytics_stale_days,
                significant_price_pct=Decimal(str(self.settings.monitoring_significant_price_pct)),
            )
            scoped_products = await detector.load_scoped_products(session, config=cfg)
            source_succeeded = (not collection_attempted) or (
                len(source_failures) < max(1, len(cfg.selected_sources))
            )
            detected_changes = await detector.detect_and_persist(
                session,
                config=cfg,
                execution_id=exec_row.id,
                products=scoped_products,
                source_succeeded=source_succeeded,
                source_failures=source_failures,
                source_url=url_targets[0] if url_targets else None,
                detected_at=now,
            )

            # 4. Run deterministic AlertEngine & NotificationDispatcher
            alert_engine = AlertEngine()
            alerts = await alert_engine.evaluate_changes(session, changes=detected_changes, now=now)

            dispatcher = NotificationDispatcher(
                email_provider=self.email_provider,
                max_attempts=self.settings.notification_max_retries,
            )
            await dispatcher.dispatch_alerts(session, alerts=alerts, now=now)

            # 5. Automated Research Triggers (strictly bounded, loop-free)
            auto_rule_stmt = select(AlertRule.id).where(
                AlertRule.organization_id == cfg.organization_id,
                AlertRule.enabled.is_(True),
                AlertRule.auto_trigger_research.is_(True),
            )
            auto_rule_ids = set((await session.execute(auto_rule_stmt)).scalars().all())
            changes_by_id = {c.id: c for c in detected_changes}
            triggered_runs = await AutomatedResearchTriggerService(
                research_manager=self.research_manager,
                settings=self.settings,
            ).trigger_for_alerts(
                session,
                config=cfg,
                alerts=alerts,
                changes_by_id=changes_by_id,
                auto_rule_ids=auto_rule_ids,
                now=now,
            )

            # 6. Finalize execution & configuration timestamps
            exec_row.collection_job_ids = job_ids
            exec_row.changes_detected_count = len(detected_changes)
            exec_row.alerts_generated_count = len(alerts)
            exec_row.research_triggered_count = len(triggered_runs)
            exec_row.source_health = source_health or {"database_snapshot": "ok"}
            exec_row.completed_at = datetime.now(UTC)

            cfg.last_run_at = exec_row.completed_at
            if source_failures and source_succeeded:
                exec_row.status = MonitoringExecutionStatus.PARTIALLY_COMPLETED.value
                exec_row.error_summary = "; ".join(
                    f"{k}: {v}" for k, v in sorted(source_failures.items())
                )
                cfg.last_error_summary = exec_row.error_summary
            elif source_failures and not source_succeeded:
                exec_row.status = MonitoringExecutionStatus.FAILED.value
                exec_row.error_summary = "; ".join(
                    f"{k}: {v}" for k, v in sorted(source_failures.items())
                )
                cfg.last_error_summary = exec_row.error_summary
            else:
                exec_row.status = MonitoringExecutionStatus.COMPLETED.value
                exec_row.error_summary = None
                cfg.last_success_at = exec_row.completed_at
                cfg.last_error_summary = None

            if cfg.frequency != MonitoringFrequency.MANUAL.value and cfg.enabled:
                cfg.next_run_at = compute_next_run_at(
                    cfg.frequency,
                    now=exec_row.completed_at,
                    min_interval_minutes=self.settings.monitoring_min_interval_minutes,
                )

            await session.commit()

    async def _org_daily_runs_exceeded(
        self,
        session: AsyncSession,
        organization_id: UUID,
        now: datetime,
    ) -> bool:
        cutoff = now - timedelta(hours=24)
        stmt = (
            select(func.count())
            .select_from(MonitoringExecution)
            .where(
                MonitoringExecution.organization_id == organization_id,
                MonitoringExecution.created_at >= cutoff,
            )
        )
        used = int((await session.execute(stmt)).scalar_one() or 0)
        return used >= max(1, int(self.settings.monitoring_max_runs_per_day_per_org))

    @staticmethod
    async def _has_active_execution(session: AsyncSession, config_id: UUID) -> bool:
        stmt = select(MonitoringExecution.id).where(
            MonitoringExecution.monitoring_config_id == config_id,
            MonitoringExecution.status.in_(
                [
                    MonitoringExecutionStatus.QUEUED.value,
                    MonitoringExecutionStatus.RUNNING.value,
                ]
            ),
        )
        return (await session.execute(stmt)).scalar_one_or_none() is not None

    async def _push_to_queues(self, execution_id: UUID) -> None:
        pushed = False
        if self.redis_client is not None:
            try:
                await self.redis_client.rpush(REDIS_MONITORING_QUEUE_KEY, str(execution_id))
                pushed = True
            except (RedisError, OSError) as exc:
                logger.warning("Redis monitoring queue unavailable (%s); local fallback used", exc)
        if not pushed:
            await self._local_queue.put(execution_id)

    async def _worker_loop(self) -> None:
        redis_retry_after = 0.0
        last_hb = time.monotonic()
        while not self._stop_event.is_set():
            execution_id: UUID | None = None
            now = time.monotonic()
            if now - last_hb >= 15.0:
                await self.publish_heartbeat()
                last_hb = now
            if self.redis_client is not None and now >= redis_retry_after:
                try:
                    popped = await self.redis_client.blpop(REDIS_MONITORING_QUEUE_KEY, timeout=1)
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


_monitoring_manager: MonitoringManager | None = None


def get_monitoring_manager() -> MonitoringManager:
    """Return singleton MonitoringManager wired to shared DB, Redis, Job & Research managers."""
    global _monitoring_manager
    if _monitoring_manager is None:
        from app.database.session import get_redis_client, get_session_factory

        _monitoring_manager = MonitoringManager(
            settings=get_settings(),
            session_factory=get_session_factory(),
            job_manager=get_job_manager(),
            research_manager=get_research_manager(),
            redis_client=get_redis_client(),
        )
    return _monitoring_manager


def reset_monitoring_manager() -> None:
    """Reset singleton MonitoringManager on shutdown or test teardown."""
    global _monitoring_manager
    _monitoring_manager = None
