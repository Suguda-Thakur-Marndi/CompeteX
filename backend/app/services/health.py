"""Health check probes for API, PostgreSQL, and Redis."""

import logging
import time
from datetime import UTC, datetime

from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import ServiceUnavailableError
from app.schemas.health import DependencyHealthResponse, HealthResponse

logger = logging.getLogger(__name__)


def build_api_health(settings: Settings) -> HealthResponse:
    """Return basic liveness status for the FastAPI service."""
    return HealthResponse(
        status="healthy",
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.environment,
        timestamp=datetime.now(UTC),
    )


async def check_database_health(session: AsyncSession) -> DependencyHealthResponse:
    """Verify PostgreSQL connectivity by executing a lightweight query."""
    start = time.perf_counter()
    try:
        result = await session.execute(text("SELECT 1"))
        value = result.scalar_one()
        if value != 1:
            raise ServiceUnavailableError("Unexpected database health query result")
    except (SQLAlchemyError, OSError, TimeoutError) as exc:
        latency_ms = round((time.perf_counter() - start) * 1000, 2)
        logger.error("Database health check failed: %s", exc)
        raise ServiceUnavailableError(
            "Database connection failed",
            details={
                "service": "database",
                "status": "unhealthy",
                "latency_ms": latency_ms,
            },
        ) from exc

    latency_ms = round((time.perf_counter() - start) * 1000, 2)
    return DependencyHealthResponse(
        service="database",
        status="healthy",
        latency_ms=latency_ms,
        timestamp=datetime.now(UTC),
    )


async def check_redis_health(redis_client: Redis) -> DependencyHealthResponse:
    """Verify Redis connectivity by issuing a PING command."""
    start = time.perf_counter()
    try:
        pong = await redis_client.ping()
        if not pong:
            raise ServiceUnavailableError("Redis ping returned a falsy response")
    except (RedisError, OSError, TimeoutError) as exc:
        latency_ms = round((time.perf_counter() - start) * 1000, 2)
        logger.error("Redis health check failed: %s", exc)
        raise ServiceUnavailableError(
            "Redis connection failed",
            details={
                "service": "redis",
                "status": "unhealthy",
                "latency_ms": latency_ms,
            },
        ) from exc

    latency_ms = round((time.perf_counter() - start) * 1000, 2)
    return DependencyHealthResponse(
        service="redis",
        status="healthy",
        latency_ms=latency_ms,
        timestamp=datetime.now(UTC),
    )
