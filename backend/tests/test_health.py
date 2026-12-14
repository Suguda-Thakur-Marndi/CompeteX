"""API health endpoint tests."""

from unittest.mock import AsyncMock

import pytest
from app.api.deps import get_db_session, get_redis
from app.core.config import get_settings
from app.main import create_app
from httpx import AsyncClient
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy.exc import OperationalError


@pytest.mark.asyncio
async def test_api_health_returns_healthy(client: AsyncClient) -> None:
    response = await client.get("/api/v1/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "healthy"
    assert payload["service"] == "CompeteX AI"
    assert "timestamp" in payload
    assert "X-Request-ID" in response.headers


@pytest.mark.asyncio
async def test_database_health_returns_healthy(client: AsyncClient) -> None:
    response = await client.get("/api/v1/health/database")
    assert response.status_code == 200
    payload = response.json()
    assert payload["service"] == "database"
    assert payload["status"] == "healthy"
    assert payload["latency_ms"] >= 0


@pytest.mark.asyncio
async def test_redis_health_returns_healthy_when_ping_succeeds() -> None:
    from httpx import ASGITransport

    app = create_app(get_settings())
    healthy_redis = AsyncMock()
    healthy_redis.ping.return_value = True

    app.dependency_overrides[get_redis] = lambda: healthy_redis
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as test_client:
        response = await test_client.get("/api/v1/health/redis")

    assert response.status_code == 200
    payload = response.json()
    assert payload["service"] == "redis"
    assert payload["status"] == "healthy"


@pytest.mark.asyncio
async def test_redis_health_returns_healthy_live(client: AsyncClient) -> None:
    response = await client.get("/api/v1/health/redis")
    assert response.status_code == 200
    payload = response.json()
    assert payload["service"] == "redis"
    assert payload["status"] == "healthy"
    assert payload["latency_ms"] >= 0


@pytest.mark.asyncio
async def test_database_health_returns_503_when_unreachable() -> None:
    from httpx import ASGITransport

    app = create_app(get_settings())
    failing_session = AsyncMock()
    failing_session.execute.side_effect = OperationalError("SELECT 1", {}, Exception("down"))

    async def override_db():
        yield failing_session

    app.dependency_overrides[get_db_session] = override_db
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as test_client:
        response = await test_client.get("/api/v1/health/database")

    assert response.status_code == 503
    payload = response.json()
    assert payload["error"]["code"] == "SERVICE_UNAVAILABLE"
    assert payload["error"]["details"]["status"] == "unhealthy"


@pytest.mark.asyncio
async def test_redis_health_returns_503_when_unreachable() -> None:
    from httpx import ASGITransport

    app = create_app(get_settings())
    failing_redis = AsyncMock()
    failing_redis.ping.side_effect = RedisConnectionError("redis down")

    app.dependency_overrides[get_redis] = lambda: failing_redis
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as test_client:
        response = await test_client.get("/api/v1/health/redis")

    assert response.status_code == 503
    payload = response.json()
    assert payload["error"]["code"] == "SERVICE_UNAVAILABLE"
    assert payload["error"]["details"]["status"] == "unhealthy"
