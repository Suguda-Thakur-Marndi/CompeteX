"""Tests for Phase 5 Monitoring/Alerts/Notifications APIs, RBAC, isolation, and auto-research."""

from __future__ import annotations

import json
from pathlib import Path
from uuid import UUID

import httpx
import pytest
from app.collectors.http.client import AsyncHttpCollectionClient
from app.core.config import Settings, get_settings
from app.database.session import get_session_factory
from app.jobs.manager import JobManager
from app.jobs.research_manager import ResearchExecutionManager
from app.main import create_app
from app.models.agent_research import ResearchExecution
from app.models.membership import OrganizationMembership, OrganizationRole
from app.models.monitoring import MonitoringExecutionStatus
from app.monitoring.manager import MonitoringManager
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


async def _register(client: AsyncClient, email: str, org_name: str) -> tuple[str, str, str]:
    resp = await client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "full_name": "Phase5 User",
            "password": "StrongPassword!123",
            "organization_name": org_name,
        },
    )
    assert resp.status_code == 201
    data = resp.json()
    return data["access_token"], data["organizations"][0]["id"], data["user"]["id"]


@pytest.mark.asyncio
async def test_monitoring_pipeline_triggers_bounded_non_recursive_research_and_alerts(
    client: AsyncClient,
    db_session: AsyncSession,
    tmp_path: Path,
) -> None:
    tok, org_id, _ = await _register(client, "automon@competex.ai", "AutoMon Org")
    headers = {"Authorization": f"Bearer {tok}"}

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

    # Price drops from 200 -> 140 (-30%, high/critical) on second feed fetch!
    feed_price = {"current": "200.00"}

    def _feed_handler(request: httpx.Request) -> httpx.Response:
        if "merchant.example" in str(request.url):
            xml = f"""<?xml version="1.0" encoding="UTF-8"?>
            <rss version="2.0" xmlns:g="http://base.google.com/ns/1.0">
              <channel><item>
                <g:id>MON-SKU-1</g:id>
                <title>Monitor Target Grinder</title>
                <g:brand>GrindPro</g:brand>
                <g:price>200.00 USD</g:price>
                <g:sale_price>{feed_price["current"]} USD</g:sale_price>
                <g:availability>in_stock</g:availability>
                <link>https://merchant.example/grinder</link>
              </item></channel>
            </rss>"""
            return httpx.Response(
                200, content=xml.encode("utf-8"), headers={"content-type": "application/xml"}
            )
        return httpx.Response(404)

    settings = Settings(
        jwt_secret_key="competex-pytest-jwt-secret-key-minimum-32-chars",
        database_url="postgresql+asyncpg://competex_user:local-test-password@127.0.0.1:5432/competex_test",
        redis_url="redis://127.0.0.1:6379/0",
        environment="test",
        evidence_storage_dir=str(tmp_path / "evidence"),
        playwright_enabled=False,
        job_worker_enabled=False,
        agent_worker_enabled=False,
        monitoring_worker_enabled=False,
        collection_rate_limit_seconds=0.0,
        monitoring_max_auto_research_per_day_per_org=2,
        fx_provider_mode="configured",
        fx_rates_json=json.dumps(
            {
                "source": "Configured Test FX",
                "timestamp": "2026-12-14T10:00:00Z",
                "base": "USD",
                "rates": {"USD": "1.0"},
            }
        ),
    )
    sf = get_session_factory()
    mock_http = AsyncHttpCollectionClient(
        user_agent="CompeteX-MonTest/1.0",
        min_request_interval_seconds=0.0,
        transport=httpx.MockTransport(_feed_handler),
    )
    jm = JobManager(settings=settings, session_factory=sf, http_client=mock_http)
    rm = ResearchExecutionManager(settings=settings, session_factory=sf, job_manager=jm)
    mm = MonitoringManager(
        settings=settings, session_factory=sf, job_manager=jm, research_manager=rm
    )

    from app.api.deps import get_monitoring_manager

    app = create_app(settings)
    app.dependency_overrides[get_monitoring_manager] = lambda: mm

    async with AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as api_client:
        # Ensure proxy names are rejected as monitoring sources
        bad_src = await api_client.post(
            "/api/v1/monitoring",
            headers=headers,
            json={
                "organization_id": org_id,
                "name": "Invalid Proxy Source Watch",
                "target_type": "source_catalog",
                "target_identifiers": ["https://merchant.example/feed.xml"],
                "selected_sources": ["dataimpulse"],
                "frequency": "daily",
            },
        )
        assert bad_src.status_code == 422

        # Sync sources first so merchant_product_feed is in PostgreSQL
        s_resp = await api_client.get("/api/v1/sources", headers=headers)
        assert s_resp.status_code == 200

        cfg_resp = await api_client.post(
            "/api/v1/monitoring",
            headers=headers,
            json={
                "organization_id": org_id,
                "market_id": market_id,
                "name": "Grinder Feed Monitor",
                "target_type": "source_catalog",
                "target_identifiers": ["https://merchant.example/feed.xml"],
                "selected_sources": ["merchant_product_feed"],
                "frequency": "daily",
                "auto_research_enabled": True,
            },
        )
        assert cfg_resp.status_code == 201
        cfg_id = cfg_resp.json()["id"]

        # Create explicit AlertRule for >= 10% price drops with auto_trigger_research=True
        rule_resp = await api_client.post(
            "/api/v1/alerts/rules",
            headers=headers,
            json={
                "organization_id": org_id,
                "monitoring_config_id": cfg_id,
                "rule_name": "Price Drop >= 10%",
                "change_category": "pricing",
                "comparison_method": "pct_drop_gte",
                "threshold_value": 10,
                "auto_trigger_research": True,
                "notification_channels": ["in_app", "email"],
            },
        )
        assert rule_resp.status_code == 201

        # Run #1: establishes initial MonitoringCheckpoint at 200.00
        run1 = await api_client.post(f"/api/v1/monitoring/{cfg_id}/run", headers=headers)
        assert run1.status_code == 202
        exec1 = await mm.run_execution_now(UUID(run1.json()["id"]))
        assert exec1 is not None and exec1.status == MonitoringExecutionStatus.COMPLETED.value

        # Run #2: price drops 200 -> 140 (-30%) -> change + alert + 1 bounded Phase 3 run
        feed_price["current"] = "140.00"
        run2 = await api_client.post(f"/api/v1/monitoring/{cfg_id}/run", headers=headers)
        assert run2.status_code == 202
        exec2 = await mm.run_execution_now(UUID(run2.json()["id"]))
        assert exec2 is not None and exec2.changes_detected_count >= 1
        assert exec2.alerts_generated_count >= 1
        assert exec2.research_triggered_count == 1

        # Verify ResearchExecution row marked trigger_source='monitoring' with quick budget
        rex = (
            (
                await db_session.execute(
                    select(ResearchExecution).where(
                        ResearchExecution.organization_id == UUID(org_id),
                        ResearchExecution.trigger_source == "monitoring",
                    )
                )
            )
            .scalars()
            .all()
        )
        assert len(rex) == 1
        assert rex[0].trigger_change_id is not None

        # Verify history, changes, alerts, and notifications without leaking SMTP secrets
        changes_resp = await api_client.get(
            f"/api/v1/changes?organization_id={org_id}&change_category=pricing",
            headers=headers,
        )
        assert changes_resp.status_code == 200
        assert changes_resp.json()["total_count"] >= 1

        alerts_resp = await api_client.get(
            f"/api/v1/alerts?organization_id={org_id}",
            headers=headers,
        )
        assert alerts_resp.status_code == 200
        triggered_alerts = [
            a for a in alerts_resp.json()["alerts"] if a["research_execution_id"] == str(rex[0].id)
        ]
        assert len(triggered_alerts) == 1
        alert_id = triggered_alerts[0]["id"]

        ack_resp = await api_client.post(
            f"/api/v1/alerts/{alert_id}/acknowledge",
            headers=headers,
        )
        assert ack_resp.status_code == 200 and ack_resp.json()["status"] == "acknowledged"

        res_resp = await api_client.post(
            f"/api/v1/alerts/{alert_id}/resolve",
            headers=headers,
            json={"resolution_note": "Confirmed competitive price response."},
        )
        assert res_resp.status_code == 200 and res_resp.json()["status"] == "resolved"

        notif_resp = await api_client.get(
            f"/api/v1/notifications?organization_id={org_id}",
            headers=headers,
        )
        assert notif_resp.status_code == 200
        assert notif_resp.json()["unread_count"] >= 1
        assert notif_resp.json()["email_provider_configured"] is False

        read_all_resp = await api_client.post(
            f"/api/v1/notifications/read-all?organization_id={org_id}",
            headers=headers,
        )
        assert read_all_resp.status_code == 200
        assert read_all_resp.json()["marked_read_count"] >= 1


@pytest.mark.asyncio
async def test_phase5_api_isolation_rbac_pause_resume_and_secret_redaction(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SMTP_ENABLED", "true")
    monkeypatch.setenv("SMTP_HOST", "smtp.example.internal")
    monkeypatch.setenv("SMTP_USERNAME", "secret-smtp-user")
    monkeypatch.setenv("SMTP_PASSWORD", "super-secret-smtp-password")
    monkeypatch.setenv("SMTP_FROM_EMAIL", "alerts@competex.ai")
    get_settings.cache_clear()
    try:
        tok_a, org_a, _ = await _register(client, "monorga@competex.ai", "Mon Org Alpha")
        tok_b, _org_b, _ = await _register(client, "monorgb@competex.ai", "Mon Org Beta")
        _, _, viewer_id = await _register(client, "monviewer@competex.ai", "Viewer Personal")

        db_session.add(
            OrganizationMembership(
                organization_id=UUID(org_a),
                user_id=UUID(viewer_id),
                role=OrganizationRole.VIEWER,
            )
        )
        await db_session.commit()
        v_login = await client.post(
            "/api/v1/auth/login",
            json={"email": "monviewer@competex.ai", "password": "StrongPassword!123"},
        )
        tok_v = v_login.json()["access_token"]

        h_a = {"Authorization": f"Bearer {tok_a}"}
        h_b = {"Authorization": f"Bearer {tok_b}"}
        h_v = {"Authorization": f"Bearer {tok_v}"}

        # Unauthenticated rejected
        client.cookies.clear()
        assert (await client.get("/api/v1/monitoring")).status_code == 401
        assert (await client.get("/api/v1/changes")).status_code == 401
        assert (await client.get("/api/v1/alerts")).status_code == 401
        assert (await client.get("/api/v1/notifications")).status_code == 401

        # Owner A creates monitor + rule
        cfg = await client.post(
            "/api/v1/monitoring",
            headers=h_a,
            json={
                "organization_id": org_a,
                "name": "Org A Exclusive Watch",
                "target_type": "market",
                "target_identifiers": [],
                "selected_sources": [],
                "frequency": "weekly",
            },
        )
        assert cfg.status_code == 201
        cfg_id = cfg.json()["id"]

        # Pause & Resume + History
        assert (await client.post(f"/api/v1/monitoring/{cfg_id}/pause", headers=h_a)).json()[
            "status"
        ] == "paused"
        resumed = await client.post(f"/api/v1/monitoring/{cfg_id}/resume", headers=h_a)
        assert resumed.status_code == 200 and resumed.json()["next_run_at"] is not None
        assert (
            await client.get(f"/api/v1/monitoring/{cfg_id}/history", headers=h_a)
        ).status_code == 200

        # Org B cross-tenant isolation enforced with 403 everywhere
        for path in (
            f"/api/v1/monitoring?organization_id={org_a}",
            f"/api/v1/monitoring/{cfg_id}",
            f"/api/v1/monitoring/{cfg_id}/history",
            f"/api/v1/changes?organization_id={org_a}",
            f"/api/v1/alerts?organization_id={org_a}",
            f"/api/v1/alerts/rules?organization_id={org_a}",
            f"/api/v1/notifications?organization_id={org_a}",
            f"/api/v1/notifications/preferences?organization_id={org_a}",
        ):
            assert (await client.get(path, headers=h_b)).status_code == 403

        assert (
            await client.post(f"/api/v1/monitoring/{cfg_id}/run", headers=h_b)
        ).status_code == 403
        assert (await client.delete(f"/api/v1/monitoring/{cfg_id}", headers=h_b)).status_code == 403

        # VIEWER role: read permitted (200) but mutations forbidden (403)
        assert (
            await client.get(f"/api/v1/monitoring?organization_id={org_a}", headers=h_v)
        ).status_code == 200
        assert (
            await client.post(f"/api/v1/monitoring/{cfg_id}/pause", headers=h_v)
        ).status_code == 403
        assert (
            await client.post(f"/api/v1/monitoring/{cfg_id}/run", headers=h_v)
        ).status_code == 403
        assert (
            await client.post(
                "/api/v1/alerts/rules",
                headers=h_v,
                json={
                    "organization_id": org_a,
                    "rule_name": "Viewer Fail Rule",
                    "change_category": "pricing",
                },
            )
        ).status_code == 403

        # Notification preferences timezone validation & secret redaction check
        bad_tz = await client.patch(
            "/api/v1/notifications/preferences",
            headers=h_a,
            json={"organization_id": org_a, "timezone": "Invalid/Zone_999"},
        )
        assert bad_tz.status_code == 422

        prefs = await client.patch(
            "/api/v1/notifications/preferences",
            headers=h_a,
            json={
                "organization_id": org_a,
                "email_enabled": True,
                "quiet_hours_start": "22:00",
                "quiet_hours_end": "07:00",
                "timezone": "Asia/Kolkata",
                "daily_digest_enabled": True,
            },
        )
        assert prefs.status_code == 200
        raw_text = prefs.text
        assert prefs.json()["email_provider_configured"] is True
        assert "super-secret-smtp-password" not in raw_text
        assert "secret-smtp-user" not in raw_text
    finally:
        get_settings.cache_clear()
