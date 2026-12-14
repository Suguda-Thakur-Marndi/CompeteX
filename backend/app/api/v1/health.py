"""Health check endpoints for liveness and backing infrastructure readiness."""

from fastapi import APIRouter

from app.api.deps import DbSession, RedisClient
from app.core.config import get_settings
from app.schemas.health import DependencyHealthResponse, HealthResponse
from app.services.health import build_api_health, check_database_health, check_redis_health

router = APIRouter(prefix="/health", tags=["Health"])


@router.get("", response_model=HealthResponse, summary="API liveness check")
async def get_api_health() -> HealthResponse:
    """Return service status and metadata."""
    return build_api_health(get_settings())


@router.get(
    "/database",
    response_model=DependencyHealthResponse,
    summary="PostgreSQL readiness check",
)
async def get_database_health(session: DbSession) -> DependencyHealthResponse:
    """Execute a live database query to verify PostgreSQL connectivity."""
    return await check_database_health(session)


@router.get(
    "/redis",
    response_model=DependencyHealthResponse,
    summary="Redis readiness check",
)
async def get_redis_health(redis_client: RedisClient) -> DependencyHealthResponse:
    """Issue a Redis PING to verify connectivity."""
    return await check_redis_health(redis_client)
