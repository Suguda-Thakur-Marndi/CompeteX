"""Redis-backed collection job queue, embedded worker loop, and restart recovery."""

import asyncio
import contextlib
import logging
import time
from datetime import UTC, datetime
from uuid import UUID

from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.collectors.browser.playwright_client import PlaywrightCollectionClient
from app.collectors.http.client import AsyncHttpCollectionClient
from app.collectors.manager import CollectionManager
from app.collectors.registry import SourceRegistry, build_default_registry
from app.collectors.storage.evidence_storage import EvidenceStorage
from app.core.config import Settings, get_settings
from app.core.exceptions import ConflictError
from app.jobs.reliability import (
    COLLECTION_DLQ_KEY,
    COLLECTION_LEASE_PREFIX,
    COLLECTION_RETRY_ZSET_KEY,
    DeadLetterQueue,
    DelayedRetryQueue,
    DistributedLease,
)
from app.jobs.status import can_cancel_job
from app.jobs.tasks import CANCEL_KEY_PREFIX, execute_collection_job
from app.models.collection_job import CollectionJob, CollectionJobStatus
from app.proxy.manager import ProxyManager
from app.repositories.collection import CollectionJobRepository

logger = logging.getLogger(__name__)

REDIS_JOB_QUEUE_KEY = "competex:collection_jobs"


class JobManager:
    """Manages Redis queueing, durability recovery, concurrency limits, and cancellation."""

    def __init__(
        self,
        *,
        settings: Settings,
        session_factory: async_sessionmaker[AsyncSession],
        redis_client: Redis | None = None,
        registry: SourceRegistry | None = None,
        proxy_manager: ProxyManager | None = None,
        http_client: AsyncHttpCollectionClient | None = None,
        browser_client: PlaywrightCollectionClient | None = None,
    ) -> None:
        self.settings = settings
        self.session_factory = session_factory
        self.redis_client = redis_client
        self.registry = registry or build_default_registry(settings)
        self.proxy_manager = proxy_manager or ProxyManager(settings)
        self.http_client = http_client or AsyncHttpCollectionClient(
            user_agent=settings.collection_user_agent,
            timeout_seconds=settings.collection_http_timeout_seconds,
            max_concurrency=settings.collection_max_concurrency,
            max_retries=settings.collection_max_retries,
            min_request_interval_seconds=settings.collection_rate_limit_seconds,
        )
        self.browser_client = browser_client or (
            PlaywrightCollectionClient(
                headless=settings.playwright_headless,
                timeout_ms=settings.playwright_timeout_ms,
                user_agent=settings.collection_user_agent,
            )
            if settings.playwright_enabled
            else None
        )
        self.evidence_storage = EvidenceStorage(settings.evidence_storage_dir)
        self.collection_manager = CollectionManager(
            registry=self.registry,
            proxy_manager=self.proxy_manager,
            http_client=self.http_client,
            browser_client=self.browser_client,
            evidence_storage=self.evidence_storage,
        )

        self._semaphore = asyncio.Semaphore(settings.job_max_concurrency)
        self._local_queue: asyncio.Queue[UUID] = asyncio.Queue()
        self._cancel_events: dict[UUID, asyncio.Event] = {}
        self._worker_task: asyncio.Task[None] | None = None
        self._stop_event = asyncio.Event()
        self._active_tasks: set[asyncio.Task[None]] = set()
        self._lease = DistributedLease(
            key_prefix=COLLECTION_LEASE_PREFIX,
            redis_client=redis_client,
        )
        self._retry_queue = DelayedRetryQueue(
            key=COLLECTION_RETRY_ZSET_KEY,
            redis_client=redis_client,
        )
        self._dlq = DeadLetterQueue(
            key=COLLECTION_DLQ_KEY,
            redis_client=redis_client,
            max_entries=settings.dlq_max_entries,
        )

    async def start_worker(self) -> None:
        """Recover unfinished jobs from PostgreSQL and start the async worker loop."""
        if not self.settings.job_worker_enabled or self._worker_task is not None:
            return
        self._stop_event.clear()
        await self.recover_unfinished_jobs()
        self._worker_task = asyncio.create_task(self._worker_loop(), name="competex-job-worker")
        logger.info(
            "Collection job worker started (max_concurrency=%s)", self.settings.job_max_concurrency
        )

    async def stop_worker(self) -> None:
        """Gracefully stop background job consumption and clean up Playwright resources."""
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

        if self.browser_client is not None:
            await self.browser_client.close()

    async def recover_unfinished_jobs(self) -> int:
        """Re-queue durable PostgreSQL jobs interrupted by an earlier worker shutdown."""
        async with self.session_factory() as session:
            repo = CollectionJobRepository(session)
            jobs = await repo.list_recoverable_jobs()
            recovered = 0
            for job in jobs:
                if job.status == CollectionJobStatus.RUNNING.value:
                    if job.attempts < job.max_attempts:
                        job.status = CollectionJobStatus.QUEUED.value
                        await self._push_to_queues(job.id)
                        recovered += 1
                    else:
                        job.status = CollectionJobStatus.FAILED.value
                        job.error_summary = "Job interrupted after reaching max attempts"
                        job.completed_at = datetime.now(UTC)
                elif job.status in (
                    CollectionJobStatus.PENDING.value,
                    CollectionJobStatus.QUEUED.value,
                ):
                    job.status = CollectionJobStatus.QUEUED.value
                    await self._push_to_queues(job.id)
                    recovered += 1
            await session.commit()
            if recovered:
                logger.info("Recovered %s interrupted collection job(s) from PostgreSQL", recovered)
            return recovered

    async def enqueue_job(self, session: AsyncSession, job: CollectionJob) -> CollectionJob:
        """Persist queued status in PostgreSQL and dispatch job ID to Redis/worker queue."""
        job.status = CollectionJobStatus.QUEUED.value
        await session.commit()
        reloaded = await CollectionJobRepository(session).get_by_id(job.id)
        await self._push_to_queues(job.id)
        return reloaded if reloaded is not None else job

    async def cancel_job(self, session: AsyncSession, job: CollectionJob) -> CollectionJob:
        """Request cancellation via Redis, in-memory signal, and PostgreSQL state."""
        current = CollectionJobStatus(job.status)
        if not can_cancel_job(current):
            raise ConflictError(f"Job in status '{job.status}' cannot be cancelled")

        if self.redis_client is not None:
            try:
                await self.redis_client.setex(f"{CANCEL_KEY_PREFIX}{job.id}", 3600, "1")
            except (RedisError, OSError) as exc:
                logger.warning("Unable to publish Redis cancellation flag for %s: %s", job.id, exc)

        event = self._cancel_events.get(job.id)
        if event is not None:
            event.set()

        if current in (CollectionJobStatus.PENDING, CollectionJobStatus.QUEUED):
            job.status = CollectionJobStatus.CANCELLED.value
            job.cancelled_at = datetime.now(UTC)
            await session.commit()
            reloaded = await CollectionJobRepository(session).get_by_id(job.id)
            return reloaded if reloaded is not None else job

        return job

    async def run_job_now(self, job_id: UUID) -> None:
        """Execute a single job inline with distributed lease preventing duplicate runs."""
        lease_token = await self._lease.acquire(
            job_id,
            ttl_seconds=self.settings.job_lease_ttl_seconds,
        )
        if lease_token is None:
            logger.info("Skipping duplicate concurrent execution for job_id=%s", job_id)
            return
        cancel_event = self._cancel_events.setdefault(job_id, asyncio.Event())
        try:
            async with self._semaphore:
                await execute_collection_job(
                    job_id,
                    session_factory=self.session_factory,
                    collection_manager=self.collection_manager,
                    redis_client=self.redis_client,
                    cancel_event=cancel_event,
                    retry_queue=self._retry_queue,
                    dlq=self._dlq,
                    retry_base_seconds=self.settings.job_retry_base_seconds,
                    retry_max_seconds=self.settings.job_retry_max_seconds,
                )
        finally:
            self._cancel_events.pop(job_id, None)
            await self._lease.release(job_id, lease_token)

    async def get_queue_stats(self) -> dict[str, int | bool]:
        """Return live worker, delayed retry, and DLQ telemetry."""
        return {
            "worker_running": bool(self._worker_task is not None and not self._worker_task.done()),
            "active_tasks": len(self._active_tasks),
            "retry_queue_depth": await self._retry_queue.count(),
            "dlq_depth": await self._dlq.length(),
        }

    async def _push_to_queues(self, job_id: UUID) -> None:
        pushed_redis = False
        if self.redis_client is not None:
            try:
                await self.redis_client.rpush(REDIS_JOB_QUEUE_KEY, str(job_id))
                pushed_redis = True
            except (RedisError, OSError) as exc:
                logger.warning(
                    "Redis queue unavailable for job_id=%s (%s); queuing in local worker fallback",
                    job_id,
                    exc,
                )
        if not pushed_redis:
            # Queue locally when Redis is unavailable so jobs remain runnable.
            await self._local_queue.put(job_id)

    async def _worker_loop(self) -> None:
        redis_retry_after = 0.0
        while not self._stop_event.is_set():
            due_ids = await self._retry_queue.pop_due(limit=20)
            for raw_due in due_ids:
                try:
                    await self._push_to_queues(UUID(raw_due))
                except ValueError:
                    logger.warning("Ignoring invalid delayed retry job_id=%s", raw_due)

            job_id: UUID | None = None
            now = time.monotonic()
            if self.redis_client is not None and now >= redis_retry_after:
                try:
                    popped = await self.redis_client.blpop(REDIS_JOB_QUEUE_KEY, timeout=1)
                    if popped:
                        _, raw_id = popped
                        job_id = UUID(str(raw_id))
                except (RedisError, OSError, ValueError):
                    redis_retry_after = time.monotonic() + 15.0
                    job_id = None

            if job_id is None:
                try:
                    job_id = await asyncio.wait_for(self._local_queue.get(), timeout=0.5)
                except TimeoutError:
                    continue

            task = asyncio.create_task(self.run_job_now(job_id))
            self._active_tasks.add(task)
            task.add_done_callback(self._active_tasks.discard)


_job_manager: JobManager | None = None


def get_job_manager() -> JobManager:
    """Return the singleton JobManager bound to app session factory and Redis client."""
    global _job_manager
    if _job_manager is None:
        from app.database.session import get_redis_client, get_session_factory

        _job_manager = JobManager(
            settings=get_settings(),
            session_factory=get_session_factory(),
            redis_client=get_redis_client(),
        )
    return _job_manager


def reset_job_manager() -> None:
    """Reset the singleton JobManager (used during shutdown or test teardown)."""
    global _job_manager
    _job_manager = None
