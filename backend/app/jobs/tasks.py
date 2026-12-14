"""Async collection job execution task with retry and cancellation handling."""

import asyncio
import logging
from datetime import UTC, datetime
from uuid import UUID

from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.collectors.http.client import CollectionCancelledError
from app.collectors.manager import CollectionManager
from app.models.collection_job import CollectionJobStatus
from app.repositories.collection import CollectionJobRepository

logger = logging.getLogger(__name__)

CANCEL_KEY_PREFIX = "competex:job_cancel:"


async def is_job_cancelled(
    session: AsyncSession,
    redis_client: Redis | None,
    job_id: UUID,
    cancel_event: asyncio.Event | None = None,
) -> bool:
    """Check in-memory event, Redis cancellation flag, and PostgreSQL state."""
    if cancel_event is not None and cancel_event.is_set():
        return True
    if redis_client is not None:
        try:
            flagged = await redis_client.get(f"{CANCEL_KEY_PREFIX}{job_id}")
            if flagged:
                return True
        except (RedisError, OSError) as exc:
            logger.warning("Unable to read Redis cancellation key for job_id=%s: %s", job_id, exc)
    job = await CollectionJobRepository(session).get_by_id(job_id)
    return job is not None and job.status == CollectionJobStatus.CANCELLED.value


async def execute_collection_job(
    job_id: UUID,
    *,
    session_factory: async_sessionmaker[AsyncSession],
    collection_manager: CollectionManager,
    redis_client: Redis | None = None,
    cancel_event: asyncio.Event | None = None,
) -> None:
    """Execute a CollectionJob with durable PostgreSQL status tracking and bounded retries."""
    async with session_factory() as session:
        repo = CollectionJobRepository(session)
        job = await repo.get_by_id(job_id)
        if job is None:
            logger.warning("Skipping missing collection job id=%s", job_id)
            return

        if await is_job_cancelled(session, redis_client, job_id, cancel_event):
            job.status = CollectionJobStatus.CANCELLED.value
            job.cancelled_at = job.cancelled_at or datetime.now(UTC)
            await session.commit()
            logger.info("Collection job cancelled before execution job_id=%s", job_id)
            return

        job.status = CollectionJobStatus.RUNNING.value
        job.started_at = job.started_at or datetime.now(UTC)
        job.attempts += 1
        await session.commit()

        try:
            summary = await collection_manager.execute_job(
                session,
                job,
                cancel_event=cancel_event,
            )
            if await is_job_cancelled(session, redis_client, job_id, cancel_event):
                job.status = CollectionJobStatus.CANCELLED.value
                job.cancelled_at = datetime.now(UTC)
            else:
                job.status = summary.status.value
                job.items_discovered = summary.items_discovered
                job.items_extracted = summary.items_extracted
                job.prices_recorded = summary.prices_recorded
                job.errors_count = summary.errors_count
                job.error_summary = summary.error_summary
                job.completed_at = datetime.now(UTC)
            await session.commit()
            logger.info(
                "Collection job finished job_id=%s status=%s discovered=%s "
                "extracted=%s prices=%s errors=%s",
                job_id,
                job.status,
                job.items_discovered,
                job.items_extracted,
                job.prices_recorded,
                job.errors_count,
            )
        except CollectionCancelledError:
            await session.rollback()
            refreshed = await repo.get_by_id(job_id)
            if refreshed is not None:
                refreshed.status = CollectionJobStatus.CANCELLED.value
                refreshed.cancelled_at = datetime.now(UTC)
                await session.commit()
            logger.info("Collection job cancelled mid-flight job_id=%s", job_id)
        except Exception as exc:
            await session.rollback()
            logger.exception("Unexpected failure executing collection job id=%s", job_id)
            refreshed = await repo.get_by_id(job_id)
            if refreshed is not None:
                refreshed.errors_count += 1
                refreshed.error_summary = f"{type(exc).__name__}: {exc}"
                await repo.add_error(
                    organization_id=refreshed.organization_id,
                    job_id=refreshed.id,
                    source_id=refreshed.source_id,
                    stage="worker",
                    error_code="WORKER_EXECUTION_ERROR",
                    message=str(exc),
                    retryable=refreshed.attempts < refreshed.max_attempts,
                )
                if refreshed.attempts < refreshed.max_attempts:
                    refreshed.status = CollectionJobStatus.QUEUED.value
                    await session.commit()
                    if redis_client is not None:
                        try:
                            await redis_client.rpush("competex:collection_jobs", str(job_id))
                        except (RedisError, OSError) as redis_exc:
                            logger.warning(
                                "Failed to re-queue retryable job_id=%s in Redis: %s",
                                job_id,
                                redis_exc,
                            )
                    return
                refreshed.status = CollectionJobStatus.FAILED.value
                refreshed.completed_at = datetime.now(UTC)
                await session.commit()
