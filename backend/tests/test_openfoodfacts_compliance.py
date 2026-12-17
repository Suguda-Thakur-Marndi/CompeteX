"""Compliance, rate-limiting, provenance, and integration tests for Open Food Facts API v3.6."""

from __future__ import annotations

import time
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import httpx
import pytest
from app.analytics.fx_provider import DisabledExchangeRateProvider
from app.analytics.pricing import PricingAnalyticsService
from app.collectors.base import CollectionMethod, CollectionRequest
from app.collectors.http.client import AsyncHttpCollectionClient, HttpCollectionError
from app.collectors.http.rate_limiter import (
    CircuitBreaker,
    CircuitState,
    SlidingWindowRateLimiter,
    compute_exponential_backoff_with_jitter,
)
from app.collectors.registry import build_default_registry
from app.collectors.sources.base_source import SourceConfigurationError
from app.collectors.sources.open_food_facts import (
    OpenFoodFactsRatePolicy,
    OpenFoodFactsSource,
)
from app.collectors.validation.price_validator import PriceValidator
from app.collectors.validation.product_validator import ProductValidator
from app.core.config import Settings
from app.database.session import get_session_factory
from app.jobs.manager import JobManager
from app.main import create_app
from app.models.collection_job import CollectionJobStatus
from app.models.price_observation import PriceObservation
from app.models.product import DataQualityStatus, Product
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


@pytest.mark.asyncio
async def test_off_v3_valid_barcode_lookup_user_agent_staging_prod_and_provenance() -> None:
    seen_requests: list[tuple[str, str, str | None]] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        seen_requests.append(
            (
                str(request.url),
                request.headers.get("user-agent", ""),
                request.headers.get("authorization"),
            )
        )
        if "/api/v3/product/3017620422003" in str(request.url):
            return httpx.Response(
                200,
                json={
                    "code": "3017620422003",
                    "status": "success_with_warnings",
                    "result": {"id": "product_found", "name": "Product found"},
                    "warnings": [{"message": {"id": "minor_field_note"}}],
                    "errors": [],
                    "product": {
                        "code": "3017620422003",
                        "product_name": "Nutella",
                        "brands": "Ferrero",
                        "categories_tags": ["en:breakfasts", "en:hazelnut-spreads"],
                        "image_url": "https://images.openfoodfacts.org/nutella.jpg",
                        "quantity": "400 g",
                        "nutriscore_grade": "e",
                        "completeness": 0.875,
                    },
                },
            )
        if "/api/v1/prices" in str(request.url):
            return httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "id": 4242,
                            "product_code": "3017620422003",
                            "price": 3.49,
                            "currency": "EUR",
                            "created": "2026-12-15T09:00:00Z",
                            "location": {"osm_name": "Edeka", "osm_address_country_code": "DE"},
                        }
                    ]
                },
            )
        return httpx.Response(404)

    http_client = AsyncHttpCollectionClient(
        user_agent="FallbackShouldBeOverridden/0.1",
        min_request_interval_seconds=0.0,
        transport=httpx.MockTransport(handler),
    )

    # Staging config sends requests to world.openfoodfacts.net with Basic Auth & CompeteXAI UA
    staging_source = OpenFoodFactsSource(
        environment="staging",
        contact_email="compliance@competex.ai",
        staging_username="off",
        staging_password="off",
        require_contact_email=True,
        rate_policy=OpenFoodFactsRatePolicy(window_seconds=1.0),
    )
    req = CollectionRequest(
        organization_id=uuid4(),
        job_id=uuid4(),
        country_code="DE",
        currency_code="EUR",
        collection_method=CollectionMethod.API,
        query="3017620422003",
    )
    res_staging = await staging_source.collect(req, http_client=http_client)
    assert len(res_staging.products) == 1
    assert res_staging.errors == []
    assert seen_requests[0][0].startswith(
        "https://world.openfoodfacts.net/api/v3/product/3017620422003"
    )
    assert seen_requests[0][1] == "CompeteXAI/1.0 (compliance@competex.ai)"
    assert seen_requests[0][2] and seen_requests[0][2].startswith("Basic ")

    prod = res_staging.products[0]
    prov = prod.raw_attributes["_competex_provenance"]
    assert prov["source_identifier"] == "open_food_facts"
    assert prov["api_version"] == "3.6"
    assert prov["api_environment"] == "staging"
    assert prov["barcode"] == "3017620422003"
    assert prov["verified_market_price"] is False
    assert "ODbL-1.0" in prov["licenses"]["database"]
    assert "DbCL-1.0" in prov["licenses"]["contents"]
    assert "CC-BY-SA" in prov["licenses"]["images"]

    # Community-contributed price must never be marked verified or fabricated as in_stock
    assert len(prod.prices) == 1
    price_candidate = prod.prices[0]
    assert price_candidate.availability is None
    assert price_candidate.is_verified_market_price is False
    price_report, normalized_price = PriceValidator().validate_and_normalize(
        price_candidate, expected_country="DE"
    )
    assert price_report.is_valid is True
    assert price_report.status == DataQualityStatus.PARTIAL
    assert normalized_price is not None and normalized_price.price_amount == Decimal("3.4900")

    # Production config targets world.openfoodfacts.org with no staging auth
    prod_source = OpenFoodFactsSource(
        environment="production",
        contact_email="compliance@competex.ai",
        require_contact_email=True,
        rate_policy=OpenFoodFactsRatePolicy(window_seconds=1.0),
    )
    await prod_source.collect(req, http_client=http_client)
    assert seen_requests[2][0].startswith(
        "https://world.openfoodfacts.org/api/v3/product/3017620422003"
    )
    assert seen_requests[2][1] == "CompeteXAI/1.0 (compliance@competex.ai)"
    assert seen_requests[2][2] is None


@pytest.mark.asyncio
async def test_off_v3_missing_product_invalid_barcode_and_missing_optional_fields() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "/api/v3/product/9999999999999" in url:
            return httpx.Response(
                404,
                json={
                    "code": "9999999999999",
                    "status": "failure",
                    "result": {"id": "product_not_found", "name": "Product not found"},
                    "errors": [{"message": {"id": "product_not_found"}}],
                },
            )
        if "/api/v3/product/12345678" in url:
            # Minimal community record missing brands, categories, images, specs, prices
            return httpx.Response(
                200,
                json={
                    "code": "12345678",
                    "status": "success",
                    "product": {
                        "code": "12345678",
                        "product_name": "Minimal Oat Bar",
                    },
                },
            )
        if "/api/v1/prices" in url:
            return httpx.Response(200, json={"items": []})
        return httpx.Response(404)

    http_client = AsyncHttpCollectionClient(
        user_agent="CompeteXAI/1.0",
        min_request_interval_seconds=0.0,
        transport=httpx.MockTransport(handler),
    )
    source = OpenFoodFactsSource(
        environment="staging",
        contact_email="compliance@competex.ai",
        rate_policy=OpenFoodFactsRatePolicy(window_seconds=1.0),
    )

    # 1. Invalid barcodes rejected deterministically before hitting network
    for bad_q in ("1234", "barcode:abc123", "999999999999999"):
        bad_req = CollectionRequest(
            organization_id=uuid4(),
            job_id=uuid4(),
            country_code="US",
            currency_code="USD",
            collection_method=CollectionMethod.API,
            query=bad_q,
        )
        with pytest.raises(SourceConfigurationError):
            source.validate_configuration(bad_req)

    # 2. Missing product (v3 HTTP 404 product_not_found) returns empty + evidence + error
    missing_req = CollectionRequest(
        organization_id=uuid4(),
        job_id=uuid4(),
        country_code="US",
        currency_code="USD",
        collection_method=CollectionMethod.API,
        query="9999999999999",
    )
    missing_res = await source.collect(missing_req, http_client=http_client)
    assert missing_res.products == []
    assert len(missing_res.evidence) == 1
    assert missing_res.evidence[0].http_status == 404
    assert missing_res.errors[0].error_code == "OFF_PRODUCT_NOT_FOUND"

    # 3. Missing optional fields remain None/omitted (never inferred absent) and status PARTIAL
    sparse_req = CollectionRequest(
        organization_id=uuid4(),
        job_id=uuid4(),
        country_code="US",
        currency_code="USD",
        collection_method=CollectionMethod.API,
        query="12345678",
    )
    sparse_res = await source.collect(sparse_req, http_client=http_client)
    assert len(sparse_res.products) == 1
    item = sparse_res.products[0]
    assert item.brand is None
    assert item.category is None
    assert item.image_urls == []
    assert item.specifications == {}
    assert (
        "brands"
        in item.raw_attributes["_competex_provenance"]["missing_optional_fields_not_assumed_absent"]
    )
    vreport = ProductValidator().validate(item)
    assert vreport.is_valid is True
    assert vreport.status == DataQualityStatus.PARTIAL


@pytest.mark.asyncio
async def test_off_rate_limiter_429_503_timeout_circuit_breaker_and_config_guards(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Speed up retry sleeps without bypassing backoff or rate-limiter calculations
    limiter = SlidingWindowRateLimiter(max_requests=2, window_seconds=0.12)
    t0 = time.monotonic()
    await limiter.acquire("read")
    await limiter.acquire("read")
    waited = await limiter.acquire("read")
    assert waited >= 0.08
    assert time.monotonic() - t0 >= 0.1

    sleep_calls: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        sleep_calls.append(seconds)

    monkeypatch.setattr("app.collectors.http.client.asyncio.sleep", fake_sleep)

    # 1. User-Agent must not hardcode fabricated email when unconfigured
    unconfigured = OpenFoodFactsSource(environment="production", contact_email=None)
    assert unconfigured.build_user_agent() is None
    prod_req = CollectionRequest(
        organization_id=uuid4(),
        job_id=uuid4(),
        country_code="US",
        currency_code="USD",
        collection_method=CollectionMethod.API,
        query="3017620422003",
    )
    with pytest.raises(SourceConfigurationError):
        unconfigured.validate_configuration(
            CollectionRequest(
                organization_id=uuid4(),
                job_id=uuid4(),
                country_code="US",
                currency_code="USD",
                collection_method=CollectionMethod.API,
                query="a",  # Search-as-you-type prohibited
            )
        )

    strict_source = OpenFoodFactsSource(
        environment="production", contact_email=None, require_contact_email=True
    )
    with pytest.raises(SourceConfigurationError):
        strict_source.validate_configuration(prod_req)

    # Bulk requests (>100) rejected in favor of JSONL/CSV bulk exports
    bulk_req = CollectionRequest(
        organization_id=uuid4(),
        job_id=uuid4(),
        country_code="US",
        currency_code="USD",
        collection_method=CollectionMethod.API,
        query="Chocolate",
        max_items=250,
    )
    with pytest.raises(SourceConfigurationError):
        OpenFoodFactsSource(contact_email="ops@competex.ai").validate_configuration(bulk_req)

    # Settings enforce <= 15 read RPM and <= 10 search RPM
    with pytest.raises(ValueError):
        Settings(
            jwt_secret_key="competex-pytest-jwt-secret-key-minimum-32-chars",
            database_url="postgresql+asyncpg://u:p@127.0.0.1/d",
            redis_url="redis://127.0.0.1:6379/0",
            openfoodfacts_product_read_rpm=16,
        )
    with pytest.raises(ValueError):
        Settings(
            jwt_secret_key="competex-pytest-jwt-secret-key-minimum-32-chars",
            database_url="postgresql+asyncpg://u:p@127.0.0.1/d",
            redis_url="redis://127.0.0.1:6379/0",
            openfoodfacts_search_rpm=11,
        )

    # 3. Exponential backoff with jitter honors Retry-After and adds jitter within [0.5*cap, cap]
    assert compute_exponential_backoff_with_jitter(0, retry_after_header="3.5") == 3.5
    jittered = [compute_exponential_backoff_with_jitter(1, base_seconds=1.0) for _ in range(10)]
    assert all(1.0 <= d <= 2.0 for d in jittered)

    # 4. HTTP 429 & 503 retries + circuit breaker open + timeout handling
    status_seq = [429, 503, 503, 503, 503]
    seq_idx = 0

    async def throttle_handler(request: httpx.Request) -> httpx.Response:
        nonlocal seq_idx
        if "timeout" in str(request.url):
            raise httpx.ReadTimeout("timed out")
        code = status_seq[min(seq_idx, len(status_seq) - 1)]
        seq_idx += 1
        return httpx.Response(code, headers={"Retry-After": "1"} if code == 429 else {})

    breaker = CircuitBreaker(failure_threshold=3, recovery_timeout_seconds=60.0)
    http_client = AsyncHttpCollectionClient(
        user_agent="CompeteXAI/1.0 (ops@competex.ai)",
        max_retries=2,
        min_request_interval_seconds=0.0,
        transport=httpx.MockTransport(throttle_handler),
    )

    with pytest.raises(HttpCollectionError) as exc_429_503:
        await http_client.get(
            "https://world.openfoodfacts.net/api/v3/product/3017620422003",
            circuit_breaker=breaker,
            circuit_breaker_key="world.openfoodfacts.net",
        )
    assert exc_429_503.value.code == "SOURCE_HTTP_503"
    assert breaker.state("world.openfoodfacts.net") == CircuitState.OPEN
    assert sleep_calls and sleep_calls[0] == 1.0

    # Open circuit rejects immediately without issuing HTTP call
    with pytest.raises(HttpCollectionError) as circuit_exc:
        await http_client.get(
            "https://world.openfoodfacts.net/api/v3/product/3017620422003",
            circuit_breaker=breaker,
            circuit_breaker_key="world.openfoodfacts.net",
        )
    assert circuit_exc.value.code == "CIRCUIT_OPEN"

    # Timeout raises HTTP_TIMEOUT
    with pytest.raises(HttpCollectionError) as timeout_exc:
        await http_client.get("https://world.openfoodfacts.net/timeout", max_retries_override=1)
    assert timeout_exc.value.code == "HTTP_TIMEOUT"
    assert timeout_exc.value.retryable is True


@pytest.mark.asyncio
async def test_off_v3_pipeline_persists_provenance_and_unverified_partial_prices(
    client: AsyncClient,
    db_session: AsyncSession,
    tmp_path: Path,
) -> None:
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "off_pipeline@competex.ai",
            "full_name": "OFF Compliance Auditor",
            "password": "StrongPassword!123",
            "organization_name": "OFF Compliance Org",
        },
    )
    assert reg.status_code == 201
    token = reg.json()["access_token"]
    org_id = reg.json()["organizations"][0]["id"]
    headers = {"Authorization": f"Bearer {token}"}

    market_resp = await client.post(
        "/api/v1/markets",
        headers=headers,
        json={
            "code": "DE",
            "name": "Germany",
            "country_code": "DE",
            "currency_code": "EUR",
            "region": "Europe",
        },
    )
    assert market_resp.status_code == 201
    market_id = market_resp.json()["id"]

    seen_ua: list[str] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        seen_ua.append(request.headers.get("user-agent", ""))
        url = str(request.url)
        if "/api/v3/product/3017620422003" in url:
            return httpx.Response(
                200,
                json={
                    "code": "3017620422003",
                    "status": "success",
                    "product": {
                        "code": "3017620422003",
                        "product_name": "Nutella 400g",
                        "brands": "Ferrero",
                        "quantity": "400 g",
                    },
                },
            )
        if "/api/v1/prices" in url:
            return httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "id": 9102,
                            "product_code": "3017620422003",
                            "price": 3.79,
                            "currency": "EUR",
                            "created": datetime.now(UTC).isoformat(),
                            "location": {"osm_name": "REWE", "osm_address_country_code": "DE"},
                        }
                    ]
                },
            )
        return httpx.Response(404)

    settings = Settings(
        jwt_secret_key="competex-pytest-jwt-secret-key-minimum-32-chars",
        database_url="postgresql+asyncpg://competex_user:local-dev-password@127.0.0.1:5432/competex_test",
        redis_url="redis://127.0.0.1:6379/0",
        environment="test",
        evidence_storage_dir=str(tmp_path / "evidence"),
        playwright_enabled=False,
        job_worker_enabled=False,
        collection_rate_limit_seconds=0.0,
        openfoodfacts_environment="staging",
        openfoodfacts_contact_email="auditor@competex.ai",
    )
    http_client = AsyncHttpCollectionClient(
        user_agent="Fallback/0.1",
        min_request_interval_seconds=0.0,
        transport=httpx.MockTransport(handler),
    )
    registry = build_default_registry(settings)
    job_manager = JobManager(
        settings=settings,
        session_factory=get_session_factory(),
        redis_client=None,
        registry=registry,
        http_client=http_client,
    )

    app = create_app(settings)
    from app.api.deps import get_job_manager

    app.dependency_overrides[get_job_manager] = lambda: job_manager

    async with AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as api:
        job_resp = await api.post(
            "/api/v1/collections",
            headers=headers,
            json={
                "organization_id": org_id,
                "market_id": market_id,
                "source_key": "open_food_facts",
                "query": "3017620422003",
                "collection_method": "api",
            },
        )
        assert job_resp.status_code == 202
        job_id = UUID(job_resp.json()["id"])
        await job_manager.run_job_now(job_id)
        detail = await api.get(f"/api/v1/collections/{job_id}", headers=headers)
        assert detail.status_code == 200
        assert detail.json()["status"] == CollectionJobStatus.COMPLETED.value

    assert seen_ua and all(ua == "CompeteXAI/1.0 (auditor@competex.ai)" for ua in seen_ua)

    db_prod = (
        await db_session.execute(select(Product).where(Product.external_id == "3017620422003"))
    ).scalar_one()
    assert db_prod.raw_attributes["_competex_provenance"]["api_version"] == "3.6"

    db_price = (
        await db_session.execute(
            select(PriceObservation).where(PriceObservation.product_id == db_prod.id)
        )
    ).scalar_one()
    assert db_price.data_quality_status == DataQualityStatus.PARTIAL.value
    assert db_price.availability is None

    analytics = await PricingAnalyticsService(
        fx_provider=DisabledExchangeRateProvider()
    ).compute_pricing_analytics(db_session, organization_id=db_prod.organization_id)
    assert analytics["unverified_price_observations_count"] == 1
    assert analytics["summaries"][0]["is_verified_market_price"] is False
    assert analytics["summaries"][0]["data_quality_status"] == DataQualityStatus.PARTIAL.value
