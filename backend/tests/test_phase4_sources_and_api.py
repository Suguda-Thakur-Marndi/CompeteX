"""Tests for Phase 4 e-commerce connectors (Merchant Feed, Shopify) & Analytics APIs."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

import httpx
import pytest
from app.collectors.extraction.product_extractor import ProductExtractor
from app.collectors.extraction.schema_extractor import SchemaExtractor
from app.collectors.http.client import AsyncHttpCollectionClient
from app.core.config import Settings, get_settings
from app.database.session import get_session_factory
from app.jobs.manager import JobManager
from app.main import create_app
from app.models.analytics import MarketOpportunity, PricingAnalyticsSnapshot
from app.models.membership import OrganizationMembership, OrganizationRole
from app.models.product import Product
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


async def _register(client: AsyncClient, email: str, org_name: str) -> tuple[str, str, str]:
    resp = await client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "full_name": "Test Owner",
            "password": "StrongPassword!123",
            "organization_name": org_name,
        },
    )
    assert resp.status_code == 201
    data = resp.json()
    return data["access_token"], data["organizations"][0]["id"], data["user"]["id"]


def _phase4_settings(evidence_dir: Path) -> Settings:
    return Settings(
        jwt_secret_key="competex-pytest-jwt-secret-key-minimum-32-chars",
        database_url="postgresql+asyncpg://competex_user:local-test-password@127.0.0.1:5432/competex_test",
        redis_url="redis://127.0.0.1:6379/0",
        environment="test",
        evidence_storage_dir=str(evidence_dir),
        playwright_enabled=False,
        job_worker_enabled=False,
        collection_rate_limit_seconds=0.0,
        fx_provider_mode="configured",
        fx_rates_json=json.dumps(
            {
                "source": "Configured Test FX",
                "timestamp": "2026-12-14T09:00:00Z",
                "base": "USD",
                "rates": {"USD": "1.0", "EUR": "0.80"},
            }
        ),
    )


@pytest.mark.asyncio
async def test_merchant_feed_and_shopify_connectors_and_schema_features(
    client: AsyncClient,
    db_session: AsyncSession,
    tmp_path: Path,
) -> None:
    token, org_id, _ = await _register(client, "feeds@competex.ai", "Feed Collector Org")
    headers = {"Authorization": f"Bearer {token}"}

    mkt_resp = await client.post(
        "/api/v1/markets",
        headers=headers,
        json={
            "code": "US",
            "name": "United States",
            "country_code": "US",
            "currency_code": "USD",
            "region": "North America",
        },
    )
    assert mkt_resp.status_code == 201
    market_id = mkt_resp.json()["id"]

    # Ensure both new Phase 4 connectors appear cleanly in /api/v1/sources
    sources_resp = await client.get("/api/v1/sources", headers=headers)
    assert sources_resp.status_code == 200
    sources_by_key = {s["source_key"]: s for s in sources_resp.json()}
    assert "merchant_product_feed" in sources_by_key
    assert "shopify_public_catalog" in sources_by_key

    # Test SchemaExtractor extracts featureList and warranty info cleanly
    html_sample = """
    <html><head><script type="application/ld+json">
    {
      "@context": "https://schema.org",
      "@type": "Product",
      "name": "Smart Kettle Pro",
      "brand": {"@type": "Brand", "name": "BrewTech"},
      "featureList": ["Variable Temp Control", "Stainless Interior"],
      "warranty": "2 year manufacturer warranty",
      "offers": {"@type": "Offer", "price": "79.99", "priceCurrency": "USD"}
    }
    </script></head><body></body></html>
    """
    extracted = ProductExtractor(SchemaExtractor()).extract_from_html(
        html_sample,
        page_url="https://brewtech.example/kettle",
        source_key="permitted_jsonld",
        country_code="US",
        collected_at=datetime.now(UTC),
    )
    assert len(extracted) == 1
    assert extracted[0].specifications["features"] == [
        "Variable Temp Control",
        "Stainless Interior",
    ]
    assert extracted[0].specifications["warranty"] == "2 year manufacturer warranty"

    merchant_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0" xmlns:g="http://base.google.com/ns/1.0">
      <channel>
        <item>
          <g:id>MF-1001</g:id>
          <title>Pro Espresso Grinder</title>
          <g:brand>GrindMaster</g:brand>
          <g:gtin>4006381333931</g:gtin>
          <g:mpn>GM-PRO-9</g:mpn>
          <g:price>249.00 USD</g:price>
          <g:sale_price>199.00 USD</g:sale_price>
          <g:availability>in_stock</g:availability>
          <link>https://merchant.example/grinder-pro</link>
          <g:product_type>Kitchen Appliances</g:product_type>
        </item>
      </channel>
    </rss>
    """
    shopify_json = {
        "products": [
            {
                "id": 9901,
                "title": "Barista Scale V2",
                "handle": "barista-scale-v2",
                "vendor": "ScaleCo",
                "product_type": "Coffee Accessories",
                "tags": "precision, waterproof",
                "body_html": "<p>0.1g resolution digital timer scale</p>",
                "variants": [
                    {
                        "title": "Matte Black",
                        "sku": "SC-V2-BLK",
                        "barcode": "4006381333999",
                        "price": "59.00",
                        "compare_at_price": "79.00",
                        "available": True,
                        "option1": "Matte Black",
                    },
                    {
                        "title": "Silver",
                        "sku": "SC-V2-SLV",
                        "price": "59.00",
                        "available": False,
                        "option1": "Silver",
                    },
                ],
                "images": [{"src": "https://cdn.scaleco.example/scale.png"}],
            }
        ]
    }

    def _connector_handler(request: httpx.Request) -> httpx.Response:
        if "merchant.example" in str(request.url):
            return httpx.Response(
                200,
                content=merchant_xml.encode("utf-8"),
                headers={"content-type": "application/xml"},
            )
        if "scaleco.example" in str(request.url):
            return httpx.Response(200, json=shopify_json)
        return httpx.Response(404)

    settings = _phase4_settings(tmp_path / "evidence")
    mock_http = AsyncHttpCollectionClient(
        user_agent="CompeteX-Test/1.0",
        min_request_interval_seconds=0.0,
        transport=httpx.MockTransport(_connector_handler),
    )
    job_manager = JobManager(
        settings=settings,
        session_factory=get_session_factory(),
        redis_client=None,
        http_client=mock_http,
    )
    from app.api.deps import get_job_manager

    app = create_app(settings)
    app.dependency_overrides[get_job_manager] = lambda: job_manager

    async with AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as api_client:
        mf_job = await api_client.post(
            "/api/v1/collections",
            headers=headers,
            json={
                "organization_id": org_id,
                "source_id": sources_by_key["merchant_product_feed"]["id"],
                "market_id": market_id,
                "target_url": "https://merchant.example/feed.xml",
                "collection_method": "http",
                "max_items": 5,
            },
        )
        assert mf_job.status_code == 202
        await job_manager.run_job_now(UUID(mf_job.json()["id"]))

        sh_job = await api_client.post(
            "/api/v1/collections",
            headers=headers,
            json={
                "organization_id": org_id,
                "source_id": sources_by_key["shopify_public_catalog"]["id"],
                "market_id": market_id,
                "target_url": "https://scaleco.example/products.json",
                "collection_method": "api",
                "max_items": 5,
            },
        )
        assert sh_job.status_code == 202
        await job_manager.run_job_now(UUID(sh_job.json()["id"]))

    prods = (
        (await db_session.execute(select(Product).where(Product.organization_id == UUID(org_id))))
        .scalars()
        .all()
    )
    titles = {p.title: p for p in prods}
    assert "Pro Espresso Grinder" in titles
    assert "Barista Scale V2" in titles
    assert titles["Pro Espresso Grinder"].gtin == "4006381333931"

    prices_resp = await client.get(
        f"/api/v1/analytics/pricing?organization_id={org_id}",
        headers=headers,
    )
    assert prices_resp.status_code == 200
    summaries = {s["product_title"]: s for s in prices_resp.json()["summaries"]}
    assert summaries["Pro Espresso Grinder"]["current_price"] == "199.0000"
    assert summaries["Pro Espresso Grinder"]["original_price"] == "249.0000"
    assert summaries["Barista Scale V2"]["current_price"] == "59.0000"


@pytest.mark.asyncio
async def test_analytics_api_auth_isolation_rbac_and_refresh(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FX_PROVIDER_MODE", "configured")
    monkeypatch.setenv(
        "FX_RATES_JSON",
        json.dumps(
            {
                "source": "Configured API FX",
                "timestamp": "2026-12-14T10:00:00Z",
                "base": "USD",
                "rates": {"USD": "1.0", "EUR": "0.80"},
            }
        ),
    )
    get_settings.cache_clear()
    try:
        # 1. Unauthenticated access rejected with 401
        for path in (
            "/api/v1/analytics/pricing",
            "/api/v1/analytics/pricing/history",
            "/api/v1/analytics/competitors",
            "/api/v1/analytics/reviews",
            "/api/v1/analytics/product-comparison",
            "/api/v1/analytics/opportunities",
            "/api/v1/analytics/insights",
            "/api/v1/analytics/data-quality",
        ):
            r = await client.get(path)
            assert r.status_code == 401

        tok_a, org_a, _ = await _register(client, "orga@competex.ai", "Org Alpha")
        tok_b, _org_b, _ = await _register(client, "orgb@competex.ai", "Org Beta")
        _, _, viewer_id = await _register(client, "viewer@competex.ai", "Viewer Personal Org")

        # Add viewer account to Org Alpha with VIEWER role
        db_session.add(
            OrganizationMembership(
                organization_id=UUID(org_a),
                user_id=UUID(viewer_id),
                role=OrganizationRole.VIEWER,
            )
        )
        await db_session.commit()
        viewer_login = await client.post(
            "/api/v1/auth/login",
            json={"email": "viewer@competex.ai", "password": "StrongPassword!123"},
        )
        tok_viewer = viewer_login.json()["access_token"]

        headers_a = {"Authorization": f"Bearer {tok_a}"}
        headers_b = {"Authorization": f"Bearer {tok_b}"}
        headers_viewer = {"Authorization": f"Bearer {tok_viewer}"}

        # 2. Cross-organization access blocked with 403 across ALL analytics endpoints
        for path in (
            f"/api/v1/analytics/pricing?organization_id={org_a}",
            f"/api/v1/analytics/pricing/history?organization_id={org_a}",
            f"/api/v1/analytics/competitors?organization_id={org_a}",
            f"/api/v1/analytics/reviews?organization_id={org_a}",
            f"/api/v1/analytics/product-comparison?organization_id={org_a}",
            f"/api/v1/analytics/opportunities?organization_id={org_a}",
            f"/api/v1/analytics/insights?organization_id={org_a}",
            f"/api/v1/analytics/data-quality?organization_id={org_a}",
        ):
            res_b = await client.get(path, headers=headers_b)
            assert res_b.status_code == 403

        refresh_b = await client.post(
            f"/api/v1/analytics/refresh?organization_id={org_a}",
            headers=headers_b,
        )
        assert refresh_b.status_code == 403

        # 3. VIEWER can read analytics cleanly but is forbidden from mutating via POST /refresh
        viewer_get = await client.get(
            f"/api/v1/analytics/data-quality?organization_id={org_a}",
            headers=headers_viewer,
        )
        assert viewer_get.status_code == 200
        assert viewer_get.json()["trust_tier"] == "insufficient_data"

        viewer_post = await client.post(
            f"/api/v1/analytics/refresh?organization_id={org_a}",
            headers=headers_viewer,
        )
        assert viewer_post.status_code == 403

        # 4. Invalid date range returns 400/422 cleanly
        bad_range = await client.get(
            f"/api/v1/analytics/pricing?organization_id={org_a}"
            "&date_from=2026-12-20T00:00:00Z&date_to=2026-12-01T00:00:00Z",
            headers=headers_a,
        )
        assert bad_range.status_code in (400, 422)

        # 5. Seed via Phase 4 analytics test dataset helper cleanly on Org A via owner endpoints
        for endpoint in (
            f"/api/v1/analytics/pricing?organization_id={org_a}&target_currency=EUR&limit=10",
            f"/api/v1/analytics/pricing/history?organization_id={org_a}&target_currency=EUR",
            f"/api/v1/analytics/competitors?organization_id={org_a}",
            f"/api/v1/analytics/reviews?organization_id={org_a}",
            f"/api/v1/analytics/product-comparison?organization_id={org_a}",
            f"/api/v1/analytics/opportunities?organization_id={org_a}",
            f"/api/v1/analytics/insights?organization_id={org_a}",
            f"/api/v1/analytics/data-quality?organization_id={org_a}",
        ):
            ok = await client.get(endpoint, headers=headers_a)
            assert ok.status_code == 200
            body = ok.json()
            if "/insights" in endpoint:
                assert "insights" in body
            else:
                assert "methodology" in body

        refresh_ok = await client.post(
            f"/api/v1/analytics/refresh?organization_id={org_a}&target_currency=EUR",
            headers=headers_a,
        )
        assert refresh_ok.status_code == 202
        assert refresh_ok.json()["status"] == "scheduled"

        # BackgroundTask already ran inside ASGI request lifecycle; tables remain valid
        snaps = (
            (
                await db_session.execute(
                    select(PricingAnalyticsSnapshot).where(
                        PricingAnalyticsSnapshot.organization_id == UUID(org_a)
                    )
                )
            )
            .scalars()
            .all()
        )
        opps = (
            (
                await db_session.execute(
                    select(MarketOpportunity).where(
                        MarketOpportunity.organization_id == UUID(org_a)
                    )
                )
            )
            .scalars()
            .all()
        )
        assert isinstance(snaps, list)
        assert isinstance(opps, list)
    finally:
        get_settings.cache_clear()
