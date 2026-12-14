"""Tests for CollectionManager DB persistence, historical prices, jobs, and API routes."""

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import httpx
import pytest
from app.api.deps import get_job_manager
from app.core.config import Settings
from app.database.session import get_session_factory
from app.jobs.manager import JobManager
from app.main import create_app
from app.models.collection_job import CollectionJobStatus, RawEvidenceMetadata
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


async def _register(client: AsyncClient, email: str, org_name: str) -> tuple[str, str]:
    resp = await client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "full_name": "Research Lead",
            "password": "StrongPassword!123",
            "organization_name": org_name,
        },
    )
    assert resp.status_code == 201
    data = resp.json()
    return data["access_token"], data["organizations"][0]["id"]


def _test_settings(evidence_dir: Path, **overrides) -> Settings:
    values = {
        "jwt_secret_key": "competex-pytest-jwt-secret-key-minimum-32-chars",
        "database_url": "postgresql+asyncpg://competex_user:local-test-password@127.0.0.1:5432/competex_test",
        "redis_url": "redis://127.0.0.1:6379/0",
        "environment": "test",
        "evidence_storage_dir": str(evidence_dir),
        "playwright_enabled": False,
        "job_worker_enabled": False,
        "collection_rate_limit_seconds": 0.0,
    }
    values.update(overrides)
    return Settings(**values)


@pytest.mark.asyncio
async def test_collection_pipeline_persists_evidence_and_preserves_price_history(
    client: AsyncClient,
    db_session: AsyncSession,
    tmp_path: Path,
) -> None:
    token, org_id = await _register(client, "collector@competex.ai", "Collector Org")
    headers = {"Authorization": f"Bearer {token}"}

    # Create GB market
    market_resp = await client.post(
        "/api/v1/markets",
        headers=headers,
        json={
            "code": "GB",
            "name": "United Kingdom",
            "country_code": "GB",
            "currency_code": "GBP",
            "region": "Europe",
        },
    )
    assert market_resp.status_code == 201
    market_id = market_resp.json()["id"]

    # Sync sources
    sources_resp = await client.get("/api/v1/sources", headers=headers)
    assert sources_resp.status_code == 200
    sources = sources_resp.json()
    assert any(src["source_key"] == "open_food_facts" for src in sources)

    observed_t1 = datetime(2026, 12, 10, 10, 0, tzinfo=UTC)
    observed_t2 = observed_t1 + timedelta(days=2)
    current_price = {"value": 1.40, "observed": observed_t1.isoformat()}

    async def mock_off_handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "/api/v1/products" in url:
            return httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "code": "00805476",
                            "product_name": "Sweet & Salty Popcorn",
                            "brands": "M&S",
                            "categories_tags": ["en:snacks"],
                            "quantity": "80g",
                        }
                    ]
                },
            )
        if "/api/v1/prices" in url:
            return httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "id": 373897,
                            "product_code": "00805476",
                            "price": current_price["value"],
                            "price_is_discounted": False,
                            "currency": "GBP",
                            "created": current_price["observed"],
                            "location": {
                                "osm_brand": "Marks & Spencer",
                                "osm_name": "M&S Simply Food",
                                "osm_address_country_code": "GB",
                            },
                        }
                    ]
                },
            )
        return httpx.Response(404)

    settings = _test_settings(tmp_path / "evidence")
    from app.collectors.http.client import AsyncHttpCollectionClient

    mock_http = AsyncHttpCollectionClient(
        user_agent="CompeteX-Test/1.0",
        min_request_interval_seconds=0.0,
        transport=httpx.MockTransport(mock_off_handler),
    )
    job_manager = JobManager(
        settings=settings,
        session_factory=get_session_factory(),
        redis_client=None,
        http_client=mock_http,
    )

    app = create_app(settings)
    app.dependency_overrides[get_job_manager] = lambda: job_manager
    transport = httpx.ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://testserver") as api_client:
        create_job_1 = await api_client.post(
            "/api/v1/collections",
            headers=headers,
            json={
                "organization_id": org_id,
                "market_id": market_id,
                "source_key": "open_food_facts",
                "query": "Popcorn",
                "collection_method": "api",
                "idempotency_key": "run-1-key",
            },
        )
        assert create_job_1.status_code == 202
        job_1_id = create_job_1.json()["id"]

        # Duplicate idempotency key returns same job
        dup_job = await api_client.post(
            "/api/v1/collections",
            headers=headers,
            json={
                "organization_id": org_id,
                "market_id": market_id,
                "source_key": "open_food_facts",
                "query": "Popcorn",
                "collection_method": "api",
                "idempotency_key": "run-1-key",
            },
        )
        assert dup_job.status_code == 202
        assert dup_job.json()["id"] == job_1_id

        await job_manager.run_job_now(UUID(job_1_id))

        # Second run with updated price -> must preserve historical observation!
        current_price["value"] = 1.65
        current_price["observed"] = observed_t2.isoformat()

        create_job_2 = await api_client.post(
            "/api/v1/collections",
            headers=headers,
            json={
                "organization_id": org_id,
                "market_id": market_id,
                "source_key": "open_food_facts",
                "query": "Popcorn",
                "collection_method": "api",
                "idempotency_key": "run-2-key",
            },
        )
        assert create_job_2.status_code == 202
        job_2_id = create_job_2.json()["id"]
        await job_manager.run_job_now(UUID(job_2_id))

        products_resp = await api_client.get("/api/v1/products", headers=headers)
        assert products_resp.status_code == 200
        products = products_resp.json()
        assert len(products) == 1
        product_id = products[0]["id"]
        assert Decimal(products[0]["latest_price"]["price_amount"]) == Decimal("1.6500")

        prices_resp = await api_client.get(f"/api/v1/products/{product_id}/prices", headers=headers)
        assert prices_resp.status_code == 200
        history = prices_resp.json()
        assert len(history) == 2
        assert [Decimal(item["price_amount"]) for item in history] == [
            Decimal("1.6500"),
            Decimal("1.4000"),
        ]

        # Verify raw evidence files exist on disk and metadata is in DB
        ev_rows = (await db_session.execute(select(RawEvidenceMetadata))).scalars().all()
        assert len(ev_rows) >= 2
        for ev in ev_rows:
            assert (tmp_path / "evidence" / ev.storage_uri).exists()


@pytest.mark.asyncio
async def test_collection_api_authorization_cancellation_and_proxy_redaction(
    client: AsyncClient,
    tmp_path: Path,
) -> None:
    token_a, org_a_id = await _register(client, "org-a@competex.ai", "Org A")
    token_b, _ = await _register(client, "org-b@competex.ai", "Org B")
    headers_a = {"Authorization": f"Bearer {token_a}"}
    headers_b = {"Authorization": f"Bearer {token_b}"}

    settings = _test_settings(
        tmp_path / "evidence",
        dataimpulse_enabled=True,
        dataimpulse_username="secret_proxy_user",
        dataimpulse_password="top-secret-proxy-password",
    )
    job_manager = JobManager(
        settings=settings,
        session_factory=get_session_factory(),
        redis_client=None,
    )
    app = create_app(settings)
    app.dependency_overrides[get_job_manager] = lambda: job_manager
    transport = httpx.ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://testserver") as api_client:
        # Unauthenticated requests rejected
        assert (await api_client.get("/api/v1/sources")).status_code == 401
        assert (await api_client.get("/api/v1/products")).status_code == 401
        assert (await api_client.get("/api/v1/proxies/health")).status_code == 401

        # Proxy health exposes status without credentials
        proxy_resp = await api_client.get("/api/v1/proxies/health", headers=headers_a)
        assert proxy_resp.status_code == 200
        raw_proxy_json = json.dumps(proxy_resp.json())
        assert "top-secret-proxy-password" not in raw_proxy_json
        assert "secret_proxy_user" not in raw_proxy_json
        assert proxy_resp.json()["configured"] is True

        # Create US market in test DB
        us_market_resp = await api_client.post(
            "/api/v1/markets",
            headers=headers_a,
            json={
                "code": "US",
                "name": "United States",
                "country_code": "US",
                "currency_code": "USD",
                "region": "North America",
            },
        )
        assert us_market_resp.status_code == 201

        # Create job in Org A, then cancel it while queued
        job_resp = await api_client.post(
            "/api/v1/collections",
            headers=headers_a,
            json={
                "organization_id": org_a_id,
                "country_code": "US",
                "source_key": "open_food_facts",
                "query": "Coffee",
                "collection_method": "api",
            },
        )
        assert job_resp.status_code == 202
        job_id = job_resp.json()["id"]

        # Org B user cannot read or cancel Org A job
        assert (
            await api_client.get(f"/api/v1/collections/{job_id}", headers=headers_b)
        ).status_code == 403
        assert (
            await api_client.post(f"/api/v1/collections/{job_id}/cancel", headers=headers_b)
        ).status_code == 403

        cancel_resp = await api_client.post(
            f"/api/v1/collections/{job_id}/cancel",
            headers=headers_a,
        )
        assert cancel_resp.status_code == 200
        assert cancel_resp.json()["status"] == CollectionJobStatus.CANCELLED.value


@pytest.mark.asyncio
async def test_job_manager_recovers_interrupted_jobs_and_records_failures(
    client: AsyncClient,
    db_session: AsyncSession,
    tmp_path: Path,
) -> None:
    token, org_id = await _register(client, "recover@competex.ai", "Recovery Org")
    headers = {"Authorization": f"Bearer {token}"}

    async def failing_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="upstream error")

    settings = _test_settings(tmp_path / "evidence")
    from app.collectors.http.client import AsyncHttpCollectionClient

    job_manager = JobManager(
        settings=settings,
        session_factory=get_session_factory(),
        redis_client=None,
        http_client=AsyncHttpCollectionClient(
            user_agent="CompeteX-Test/1.0",
            max_retries=0,
            min_request_interval_seconds=0.0,
            transport=httpx.MockTransport(failing_handler),
        ),
    )

    app = create_app(settings)
    app.dependency_overrides[get_job_manager] = lambda: job_manager
    transport = httpx.ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://testserver") as api_client:
        job_resp = await api_client.post(
            "/api/v1/collections",
            headers=headers,
            json={
                "organization_id": org_id,
                "source_key": "open_food_facts",
                "query": "Tea",
                "collection_method": "api",
            },
        )
        job_id = UUID(job_resp.json()["id"])

        # Simulate worker interruption while running
        from app.repositories.collection import CollectionJobRepository

        job = await CollectionJobRepository(db_session).get_by_id(job_id)
        assert job is not None
        job.status = CollectionJobStatus.RUNNING.value
        await db_session.commit()

        recovered_count = await job_manager.recover_unfinished_jobs()
        assert recovered_count == 1

        await job_manager.run_job_now(job_id)

        detail_resp = await api_client.get(f"/api/v1/collections/{job_id}", headers=headers)
        assert detail_resp.status_code == 200
        detail = detail_resp.json()
        assert detail["status"] == CollectionJobStatus.FAILED.value
        assert detail["errors_count"] >= 1
        assert len(detail["errors"]) >= 1
        assert detail["errors"][0]["error_code"] == "SOURCE_HTTP_500"
