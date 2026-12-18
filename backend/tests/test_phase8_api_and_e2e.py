"""Phase 8 REST API, Fernet DB storage, governance, sync, entity matching, and RBAC tests."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from decimal import Decimal
from unittest.mock import patch
from uuid import UUID

import httpx
import pytest
from app.agents.tools.context import AgentToolContext
from app.agents.tools.source_tools import list_permitted_org_connectors
from app.analytics.common import build_validated_match_groups
from app.analytics.reviews import ReviewAnalyticsService
from app.collectors.http.client import AsyncHttpCollectionClient
from app.connectors.service import ConnectorEcosystemService
from app.core.config import get_settings
from app.database.session import get_session_factory
from app.jobs.manager import get_job_manager
from app.models.connector import ConnectorConfiguration
from app.models.market import Market
from app.models.membership import OrganizationMembership, OrganizationRole
from app.models.price_observation import PriceObservation
from app.models.product import DataQualityStatus, Product
from app.models.research_source import ResearchSource
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


async def _register(client: AsyncClient, email: str, org_name: str) -> tuple[str, str, str]:
    resp = await client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "full_name": "Phase8 Operator",
            "password": "StrongPassword!123",
            "organization_name": org_name,
        },
    )
    assert resp.status_code == 201
    data = resp.json()
    return data["access_token"], data["organizations"][0]["id"], data["user"]["id"]


@pytest.mark.asyncio
async def test_phase8_connector_api_governance_sync_coverage_and_integrations(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    tok_a, org_a, user_a_id = await _register(client, "phase8_a@competex.ai", "Phase8 Alpha")
    tok_b, org_b, _ = await _register(client, "phase8_b@competex.ai", "Phase8 Beta")
    hdr_a = {"Authorization": f"Bearer {tok_a}"}
    hdr_b = {"Authorization": f"Bearer {tok_b}"}

    # Seed markets (IN, US, GB, DE) cleanly
    for cc, code, name, curr, tz, langs in (
        ("US", "US", "United States", "USD", "America/New_York", ["en"]),
        ("IN", "IN", "India", "INR", "Asia/Kolkata", ["en", "hi"]),
        ("GB", "GB", "United Kingdom", "GBP", "Europe/London", ["en"]),
        ("DE", "DE", "Germany", "EUR", "Europe/Berlin", ["de", "en"]),
    ):
        existing = (
            await db_session.execute(select(Market).where(Market.country_code == cc))
        ).scalar_one_or_none()
        if existing is None:
            db_session.add(
                Market(
                    code=code,
                    name=name,
                    country_code=cc,
                    currency_code=curr,
                    region="Global",
                    timezone=tz,
                    supported_languages=langs,
                    is_active=True,
                )
            )
    await db_session.commit()

    # 1. Registry & Capabilities endpoints
    reg_resp = await client.get(
        "/api/v1/connectors/registry",
        params={"organization_id": org_a},
        headers=hdr_a,
    )
    assert reg_resp.status_code == 200
    reg_items = reg_resp.json()
    keys = {r["connector_key"] for r in reg_items}
    assert {
        "open_food_facts",
        "shopify_public_catalog",
        "merchant_product_feed",
        "permitted_jsonld",
        "serpapi_shopping",
        "dataforseo_shopping",
        "trustpilot_business",
        "yotpo_reviews",
        "bazaarvoice_conversations",
        "frankfurter_v2_fx",
    }.issubset(keys)
    assert all(r["org_lifecycle_state"] == "NOT_CONFIGURED" for r in reg_items)

    cap_resp = await client.get(
        "/api/v1/connectors/registry/shopify_public_catalog/capabilities",
        params={"organization_id": org_a},
        headers=hdr_a,
    )
    assert cap_resp.status_code == 200
    assert cap_resp.json()["requires_target_url"] is True

    # 2. SSRF rejection when saving private IP target_url
    ssrf_resp = await client.post(
        "/api/v1/connectors/configurations",
        headers=hdr_a,
        json={
            "organization_id": org_a,
            "connector_key": "merchant_product_feed",
            "name": "Internal SSRF Attempt",
            "config_settings": {"target_url": "http://127.0.0.1:8000/internal"},
            "policy": {"permission_granted": True},
        },
    )
    assert ssrf_resp.status_code == 422

    # 3. Configuration creation with encrypted credentials + unverified -> never ACTIVE
    cfg_resp = await client.post(
        "/api/v1/connectors/configurations",
        headers=hdr_a,
        json={
            "organization_id": org_a,
            "connector_key": "merchant_product_feed",
            "name": "Permitted Partner CSV Feed",
            "config_settings": {
                "target_url": "https://partner.example.com/feed.csv",
                "feed_format": "csv",
            },
            "allowed_domains": ["partner.example.com"],
            "credentials": {"api_key": "partner_secret_token_8899"},
            "policy": {
                "permission_granted": False,
                "allowed_domains": ["partner.example.com"],
                "allowed_countries": ["US"],
            },
        },
    )
    assert cfg_resp.status_code == 201
    cfg_data = cfg_resp.json()
    assert cfg_data["lifecycle_state"] == "PERMISSION_REQUIRED"
    assert cfg_data["has_credentials"] is True
    assert cfg_data["credential_hint"] == "api_key:***8899"
    assert "partner_secret_token_8899" not in json.dumps(cfg_data)

    # Verify DB encrypted column contains ciphertext, NOT raw secret
    raw_row = (
        await db_session.execute(
            select(ConnectorConfiguration).where(ConnectorConfiguration.id == UUID(cfg_data["id"]))
        )
    ).scalar_one()
    assert raw_row.encrypted_credentials is not None
    assert "partner_secret_token_8899" not in raw_row.encrypted_credentials

    # Sync fails cleanly with 403 while permission_granted is False
    denied_sync = await client.post(
        f"/api/v1/connectors/configurations/{cfg_data['id']}/sync",
        headers=hdr_a,
        json={"organization_id": org_a, "country_code": "US"},
    )
    assert denied_sync.status_code == 403

    # Grant Source Policy permission via PATCH -> lifecycle transitions to CONFIGURED
    patch_resp = await client.patch(
        f"/api/v1/connectors/configurations/{cfg_data['id']}",
        headers=hdr_a,
        json={
            "organization_id": org_a,
            "policy": {
                "permission_granted": True,
                "permission_evidence_note": "Signed merchant feed agreement",
                "allowed_domains": ["partner.example.com"],
                "allowed_countries": ["US"],
                "allowed_categories": ["products", "prices", "availability"],
            },
        },
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["lifecycle_state"] == "CONFIGURED"

    # Mock external partner CSV + Yotpo reviews HTTP responses cleanly
    csv_payload = (
        "id,title,brand,gtin,sku,price,currency,availability,link\n"
        "PART-1,Studio Lamp Black,Lumina,0123456789012,LUM-1,59.99 USD,USD,in stock,https://partner.example.com/lamp\n"
    )

    def _mock_handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "partner.example.com" in url:
            return httpx.Response(200, text=csv_payload, headers={"content-type": "text/csv"})
        if "api.yotpo.com" in url:
            return httpx.Response(
                200,
                json={
                    "response": {
                        "reviews": [
                            {
                                "id": "y-101",
                                "score": 2,
                                "title": "Battery drain",
                                "content": (
                                    "Battery life drains quickly and build quality feels loose."
                                ),
                                "verified_buyer": True,
                                "created_at": "2026-12-12T10:00:00Z",
                            }
                        ]
                    }
                },
            )
        return httpx.Response(404)

    mock_http = AsyncHttpCollectionClient(
        user_agent="CompeteXTest/1.0",
        min_request_interval_seconds=0.0,
        max_retries=0,
        transport=httpx.MockTransport(_mock_handler),
    )

    with (
        patch(
            "app.connectors.governance.validate_external_url",
            return_value="https://partner.example.com/feed.csv",
        ),
        patch(
            "app.api.v1.connectors._svc",
            side_effect=lambda session, redis_client: ConnectorEcosystemService(
                session,
                settings=get_settings(),
                redis_client=redis_client,
                http_client=mock_http,
            ),
        ),
    ):
        # Test connection promotes CONFIGURED -> ACTIVE and writes ConnectorHealthCheck
        test_resp = await client.post(
            f"/api/v1/connectors/configurations/{cfg_data['id']}/test",
            params={"organization_id": org_a},
            headers=hdr_a,
        )
        assert test_resp.status_code == 200
        assert test_resp.json()["healthy"] is True
        assert test_resp.json()["status"] == "ACTIVE"

        health_hist = await client.get(
            f"/api/v1/connectors/configurations/{cfg_data['id']}/health",
            params={"organization_id": org_a},
            headers=hdr_a,
        )
        assert health_hist.status_code == 200 and len(health_hist.json()) == 1

        # Trigger sync with idempotency_key
        sync_resp = await client.post(
            f"/api/v1/connectors/configurations/{cfg_data['id']}/sync",
            headers=hdr_a,
            json={
                "organization_id": org_a,
                "country_code": "US",
                "idempotency_key": "sync-csv-001",
            },
        )
        assert sync_resp.status_code == 201
        sync_run = sync_resp.json()
        assert sync_run["status"] == "completed"
        assert sync_run["items_normalized"] == 1
        assert sync_run["prices_recorded"] == 1

        # Idempotent replay returns identical sync_run ID
        replay_resp = await client.post(
            f"/api/v1/connectors/configurations/{cfg_data['id']}/sync",
            headers=hdr_a,
            json={
                "organization_id": org_a,
                "country_code": "US",
                "idempotency_key": "sync-csv-001",
            },
        )
        assert replay_resp.status_code == 201
        assert replay_resp.json()["id"] == sync_run["id"]

        # Subsequent sync within freshness window skips redundant external pull cleanly
        skip_resp = await client.post(
            f"/api/v1/connectors/configurations/{cfg_data['id']}/sync",
            headers=hdr_a,
            json={"organization_id": org_a, "country_code": "US"},
        )
        assert skip_resp.status_code == 201
        assert skip_resp.json()["freshness_skipped"] is True

        # Configure + sync Yotpo review connector -> feeds Phase 4 ReviewAnalytics
        yotpo_cfg = (
            await client.post(
                "/api/v1/connectors/configurations",
                headers=hdr_a,
                json={
                    "organization_id": org_a,
                    "connector_key": "yotpo_reviews",
                    "name": "Yotpo Partner UGC",
                    "credentials": {"app_key": "yotpo_key_4455"},
                    "policy": {
                        "permission_granted": True,
                        "allowed_countries": ["US"],
                        "allowed_categories": ["reviews"],
                    },
                },
            )
        ).json()
        y_sync = await client.post(
            f"/api/v1/connectors/configurations/{yotpo_cfg['id']}/sync",
            headers=hdr_a,
            json={"organization_id": org_a, "country_code": "US"},
        )
        assert y_sync.status_code == 201
        assert y_sync.json()["reviews_recorded"] == 1

    # Verify Phase 4 ReviewAnalytics consumes persisted Phase 8 ReviewObservation cleanly
    rev_analytics = await ReviewAnalyticsService().compute_review_analytics(
        db_session, organization_id=UUID(org_a)
    )
    assert rev_analytics["total_reviews"] == 1
    assert any(t["topic_key"] == "battery_life" for t in rev_analytics["topics"])

    # Verify immutable PriceObservation rows remain intact
    price_rows = (
        (
            await db_session.execute(
                select(PriceObservation).where(PriceObservation.organization_id == UUID(org_a))
            )
        )
        .scalars()
        .all()
    )
    assert len(price_rows) == 1 and price_rows[0].price_amount == Decimal("59.9900")

    # 4. Seed a second product from another source sharing GTIN -> test Entity Resolution
    other_src = ResearchSource(
        source_key="shopify_public_catalog",
        name="Shopify Public Storefront",
        source_type="api",
        base_url="https://shopify.dev",
        supported_countries=["US"],
        supported_methods=["api"],
    )
    existing_src = (
        await db_session.execute(
            select(ResearchSource).where(ResearchSource.source_key == "shopify_public_catalog")
        )
    ).scalar_one_or_none()
    if existing_src is None:
        db_session.add(other_src)
        await db_session.flush()
        src2_id = other_src.id
    else:
        src2_id = existing_src.id

    db_session.add(
        Product(
            organization_id=UUID(org_a),
            source_id=src2_id,
            external_id="shop-lamp-1",
            title="Lumina Desk Lamp Black",
            brand="Lumina",
            gtin="0123456789012",
            sku="SHP-LUM",
            product_url="https://store.example/lamp",
            source_url="https://store.example/products.json",
            collected_at=datetime.now(UTC),
            data_quality_status=DataQualityStatus.VALID.value,
        )
    )
    await db_session.commit()

    eval_resp = await client.post(
        "/api/v1/connectors/product-matches/evaluate",
        headers=hdr_a,
        json={"organization_id": org_a},
    )
    assert eval_resp.status_code == 200
    matches = eval_resp.json()
    assert len(matches) == 1
    assert matches[0]["classification"] == "EXACT_MATCH"
    assert matches[0]["review_status"] == "pending_review"

    # Human approval propagates into Phase 4/6/7 build_validated_match_groups
    approve_resp = await client.patch(
        f"/api/v1/connectors/product-matches/{matches[0]['id']}/review",
        headers=hdr_a,
        json={"organization_id": org_a, "review_status": "approved"},
    )
    assert approve_resp.status_code == 200
    assert approve_resp.json()["review_status"] == "approved"

    groups = await build_validated_match_groups(db_session, UUID(org_a))
    assert len(groups) == 2 and len(set(groups.values())) == 1

    # Verify sync run history, detail, and terminal cancel conflict
    runs_r = await client.get(
        "/api/v1/connectors/sync-runs",
        params={"organization_id": org_a},
        headers=hdr_a,
    )
    assert runs_r.status_code == 200 and len(runs_r.json()) >= 2
    first_run_id = runs_r.json()[0]["id"]
    run_det = await client.get(
        f"/api/v1/connectors/sync-runs/{first_run_id}",
        params={"organization_id": org_a},
        headers=hdr_a,
    )
    assert run_det.status_code == 200
    cancel_done = await client.post(
        f"/api/v1/connectors/sync-runs/{first_run_id}/cancel",
        params={"organization_id": org_a},
        headers=hdr_a,
    )
    assert cancel_done.status_code == 409

    # Verify Phase 3 agent permission-scoped discovery excludes unpermitted & leaks no secrets
    ctx = AgentToolContext(
        organization_id=UUID(org_a),
        execution_id=UUID(org_a),
        project_id=None,
        user_id=UUID(user_a_id),
        settings=get_settings(),
        session_factory=get_session_factory(),
        job_manager=get_job_manager(),
    )
    agent_conns = await list_permitted_org_connectors(ctx, UUID(org_a))
    assert len(agent_conns) == 2
    assert "partner_secret_token_8899" not in json.dumps(agent_conns)

    # 5. Coverage endpoints across markets/products/sources
    for path in (
        "/api/v1/connectors/coverage",
        "/api/v1/connectors/coverage/markets",
        "/api/v1/connectors/coverage/products",
        "/api/v1/connectors/coverage/sources",
    ):
        cov_r = await client.get(path, params={"organization_id": org_a}, headers=hdr_a)
        assert cov_r.status_code == 200

    # 6. Tenant Isolation + RBAC VIEWER rejection + DELETE
    cross_cfg = await client.get(
        f"/api/v1/connectors/configurations/{cfg_data['id']}",
        params={"organization_id": org_a},
        headers=hdr_b,
    )
    cross_match = await client.patch(
        f"/api/v1/connectors/product-matches/{matches[0]['id']}/review",
        headers=hdr_b,
        json={"organization_id": org_a, "review_status": "rejected"},
    )
    assert cross_cfg.status_code == 403
    assert cross_match.status_code == 403

    # Downgrade user A membership temporarily to VIEWER -> verify write endpoints return 403
    mem = (
        await db_session.execute(
            select(OrganizationMembership).where(
                OrganizationMembership.organization_id == UUID(org_a),
                OrganizationMembership.user_id == UUID(user_a_id),
            )
        )
    ).scalar_one()
    mem.role = OrganizationRole.VIEWER.value
    await db_session.commit()

    viewer_create = await client.post(
        "/api/v1/connectors/configurations",
        headers=hdr_a,
        json={
            "organization_id": org_a,
            "connector_key": "frankfurter_v2_fx",
            "name": "Viewer Write Blocked",
        },
    )
    assert viewer_create.status_code == 403
    mem.role = OrganizationRole.OWNER.value
    await db_session.commit()

    del_resp = await client.delete(
        f"/api/v1/connectors/configurations/{cfg_data['id']}",
        params={"organization_id": org_a},
        headers=hdr_a,
    )
    assert del_resp.status_code == 204
