"""Stage 5 API tests: /api/v1/autonomous-research approvals, pause/resume, RBAC & tenancy."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import uuid4

import pytest
from app.api.deps import get_research_manager
from app.core.config import get_settings
from app.core.security import create_access_token, hash_password
from app.database.session import get_redis_client, get_session_factory
from app.jobs.manager import JobManager
from app.jobs.research_manager import ResearchExecutionManager
from app.main import create_app
from app.models.agent_research import ResearchDepth, ResearchExecutionStatus
from app.models.autonomous_research import ApprovalStatus, ApprovalType
from app.models.competitor import Competitor
from app.models.market import Market
from app.models.membership import OrganizationMembership, OrganizationRole
from app.models.organization import Organization
from app.models.price_observation import PriceObservation
from app.models.product import DataQualityStatus, Product
from app.models.research_source import ResearchSource
from app.models.user import User
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from tests.test_phase10_approval_lifecycle import _GateScriptedProvider


async def _seed_api_fixtures(session: AsyncSession, *, tag: str) -> dict[str, Any]:
    now = (datetime.now(UTC) - timedelta(days=1)).replace(
        hour=12, minute=0, second=0, microsecond=0
    )
    owner = User(
        email=f"api_own_{tag}_{uuid4().hex[:6]}@competex.ai",
        full_name="API Owner",
        password_hash=hash_password("StrongPassword123!"),
    )
    admin = User(
        email=f"api_adm_{tag}_{uuid4().hex[:6]}@competex.ai",
        full_name="API Admin",
        password_hash=hash_password("StrongPassword123!"),
    )
    viewer = User(
        email=f"api_view_{tag}_{uuid4().hex[:6]}@competex.ai",
        full_name="API Viewer",
        password_hash=hash_password("StrongPassword123!"),
    )
    other_user = User(
        email=f"api_oth_{tag}_{uuid4().hex[:6]}@competex.ai",
        full_name="API Outsider",
        password_hash=hash_password("StrongPassword123!"),
    )
    session.add_all([owner, admin, viewer, other_user])
    await session.flush()

    org = Organization(
        name=f"API Org {tag}",
        slug=f"api-org-{tag}-{uuid4().hex[:6]}",
        owner_id=owner.id,
    )
    other_org = Organization(
        name=f"API Other {tag}",
        slug=f"api-oth-{tag}-{uuid4().hex[:6]}",
        owner_id=other_user.id,
    )
    session.add_all([org, other_org])
    await session.flush()

    session.add_all(
        [
            OrganizationMembership(
                organization_id=org.id, user_id=owner.id, role=OrganizationRole.OWNER
            ),
            OrganizationMembership(
                organization_id=org.id, user_id=admin.id, role=OrganizationRole.ADMIN
            ),
            OrganizationMembership(
                organization_id=org.id, user_id=viewer.id, role=OrganizationRole.VIEWER
            ),
            OrganizationMembership(
                organization_id=other_org.id, user_id=other_user.id, role=OrganizationRole.OWNER
            ),
        ]
    )
    market = Market(
        code=f"A{uuid4().hex[:3]}",
        name="United States",
        country_code="US",
        currency_code="USD",
        region="North America",
        timezone="America/New_York",
    )
    session.add(market)
    await session.flush()

    src = ResearchSource(
        source_key=f"api_src_{tag}_{uuid4().hex[:4]}",
        name="API Feed",
        source_type="api",
        base_url="https://apifeed.example.com",
        supported_countries=["US"],
        supported_methods=["api"],
        is_active=True,
    )
    session.add(src)
    await session.flush()

    comp = Competitor(
        organization_id=org.id,
        market_id=market.id,
        name="API Peer Brand",
        slug=f"ap-{tag}-{uuid4().hex[:5]}",
        domain="apipeeer.example.com",
        website_url="https://apipeeer.example.com",
        source_key=src.source_key,
    )
    session.add(comp)
    await session.flush()

    prod = Product(
        organization_id=org.id,
        competitor_id=comp.id,
        market_id=market.id,
        source_id=src.id,
        external_id=f"ap-sku-{uuid4().hex[:6]}",
        title="API Bench Product",
        brand="APIBrand",
        category="audio",
        product_url="https://apipeeer.example.com/item",
        source_url="https://apipeeer.example.com/feed.json",
        collected_at=now,
    )
    session.add(prod)
    await session.flush()

    session.add(
        PriceObservation(
            organization_id=org.id,
            product_id=prod.id,
            market_id=market.id,
            source_id=src.id,
            price_amount=Decimal("99.00"),
            currency_code="USD",
            is_discounted=False,
            availability="in_stock",
            data_quality_status=DataQualityStatus.VALID.value,
            source_url="https://apipeeer.example.com/feed.json",
            observed_at=now,
        )
    )
    await session.commit()
    return {
        "owner": owner,
        "admin": admin,
        "viewer": viewer,
        "other_user": other_user,
        "org": org,
        "other_org": other_org,
        "prod": prod,
        "owner_id": owner.id,
        "admin_id": admin.id,
        "viewer_id": viewer.id,
        "org_id": org.id,
        "prod_id": prod.id,
        "headers_owner": {"Authorization": f"Bearer {create_access_token(owner.id)}"},
        "headers_admin": {"Authorization": f"Bearer {create_access_token(admin.id)}"},
        "headers_viewer": {"Authorization": f"Bearer {create_access_token(viewer.id)}"},
        "headers_other": {"Authorization": f"Bearer {create_access_token(other_user.id)}"},
    }


@pytest.mark.asyncio
async def test_approval_governance_api_endpoints_rbac_isolation_and_resume(
    db_session: AsyncSession,
) -> None:
    """Exercise all Stage 5 REST routes over ASGI HTTPX with auth, RBAC, isolation & resume."""
    seeded = await _seed_api_fixtures(db_session, tag="api1")
    org_id = seeded["org_id"]
    owner_id = seeded["owner_id"]
    prod_id = seeded["prod_id"]
    settings = get_settings()
    provider = _GateScriptedProvider()
    manager = ResearchExecutionManager(
        settings=settings,
        session_factory=get_session_factory(),
        job_manager=JobManager(settings=settings, session_factory=get_session_factory()),
        redis_client=get_redis_client(),
        model_provider=provider,
    )

    from app.autonomous_research.service import AutonomousResearchService

    p10_svc = AutonomousResearchService(
        settings=settings,
        session_factory=get_session_factory(),
        job_manager=manager.job_manager,
        redis_client=manager.redis_client,
        model_provider=provider,
        checkpointer=await manager.ensure_checkpointer(),
    )
    proj, obj = await p10_svc.create_project_and_objective(
        db_session,
        organization_id=org_id,
        created_by_id=owner_id,
        name="API Governance Project",
        slug=f"api-gov-{uuid4().hex[:6]}",
        objective_title="US Pricing Check",
        objective_text="Check current pricing in US",
        research_depth=ResearchDepth.QUICK,
        budget_overrides={"require_separation_of_duties": True},
    )
    proj_id, obj_id, obj_text = proj.id, obj.id, obj.objective_text
    proj.require_plan_approval = True
    await db_session.commit()

    exec_row = await p10_svc.create_execution(
        db_session,
        organization_id=org_id,
        created_by_id=owner_id,
        objective_text=obj_text,
        autonomous_project_id=proj_id,
        objective_id=obj_id,
        research_depth=ResearchDepth.QUICK,
    )
    exec_id = exec_row.id
    await manager.run_execution_now(exec_id)

    app = create_app(settings)
    app.dependency_overrides[get_research_manager] = lambda: manager

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as cli:
        # 1. Unauthenticated access rejected 401
        unauth = await cli.get("/api/v1/autonomous-research/approvals")
        assert unauth.status_code == 401

        # 2. Paginated list filtered by status & organization_id succeeds for owner & viewer
        lst = await cli.get(
            "/api/v1/autonomous-research/approvals",
            params={"organization_id": str(org_id), "status": "pending", "limit": 10},
            headers=seeded["headers_viewer"],
        )
        assert lst.status_code == 200
        body = lst.json()
        assert body["total"] == 1
        assert len(body["items"]) == 1
        app_id = body["items"][0]["id"]
        assert body["items"][0]["approval_type"] == "plan_scope"

        # 3. Execution governance status returns redacted summary (no raw state leaks)
        st_res = await cli.get(
            f"/api/v1/autonomous-research/executions/{exec_id}/status",
            headers=seeded["headers_viewer"],
        )
        assert st_res.status_code == 200
        st_json = st_res.json()
        assert st_json["status"] == ResearchExecutionStatus.AWAITING_APPROVAL.value
        assert st_json["pending_gate_node"] == "plan_approval_gate"
        assert "channel_values" not in st_json
        assert st_json["can_cancel"] is True

        # 4. Cross-tenant access strictly rejected 403
        for path, method, payload in [
            (f"/api/v1/autonomous-research/approvals/{app_id}", "GET", None),
            (f"/api/v1/autonomous-research/approvals/{app_id}/history", "GET", None),
            (
                f"/api/v1/autonomous-research/approvals/{app_id}/approve",
                "POST",
                {"reason": "Hack"},
            ),
            (f"/api/v1/autonomous-research/executions/{exec_id}/status", "GET", None),
            (
                f"/api/v1/autonomous-research/executions/{exec_id}/resume",
                "POST",
                {"approval_id": app_id},
            ),
        ]:
            if method == "GET":
                r = await cli.get(path, headers=seeded["headers_other"])
            else:
                r = await cli.post(path, json=payload, headers=seeded["headers_other"])
            assert r.status_code == 403

        # 5. Viewer write operations rejected 403
        v_appr = await cli.post(
            f"/api/v1/autonomous-research/approvals/{app_id}/approve",
            json={"reason": "Viewer write"},
            headers=seeded["headers_viewer"],
        )
        assert v_appr.status_code == 403

        v_pause = await cli.post(
            f"/api/v1/autonomous-research/executions/{exec_id}/pause",
            json={"reason": "Viewer pause"},
            headers=seeded["headers_viewer"],
        )
        assert v_pause.status_code == 403

        # 6. Pending execution CANNOT be resumed prior to approval -> 409
        premature = await cli.post(
            f"/api/v1/autonomous-research/executions/{exec_id}/resume",
            json={"approval_id": app_id},
            headers=seeded["headers_admin"],
        )
        assert premature.status_code == 409

        # 7. Requester (owner) cannot self-approve under SoD policy -> 403
        self_app = await cli.post(
            f"/api/v1/autonomous-research/approvals/{app_id}/approve",
            json={"reason": "Self approve"},
            headers=seeded["headers_owner"],
        )
        assert self_app.status_code == 403

        # 8. Admin approves (auto_resume=False), checks detail + history, then explicit /resume
        ok_app = await cli.post(
            f"/api/v1/autonomous-research/approvals/{app_id}/approve",
            json={"reason": "Verified plan budget and US scope", "auto_resume": False},
            headers=seeded["headers_admin"],
        )
        assert ok_app.status_code == 200
        assert ok_app.json()["status"] == ApprovalStatus.APPROVED.value
        assert ok_app.json()["version"] == 2

        # Duplicate decision rejected 409
        dup_dec = await cli.post(
            f"/api/v1/autonomous-research/approvals/{app_id}/decide",
            json={"decision": "rejected", "reason": "Too late"},
            headers=seeded["headers_admin"],
        )
        assert dup_dec.status_code == 409

        hist = await cli.get(
            f"/api/v1/autonomous-research/approvals/{app_id}/history",
            headers=seeded["headers_owner"],
        )
        assert hist.status_code == 200
        hjson = hist.json()
        assert len(hjson["decision_history"]) >= 2
        assert any(e["event_type"] == "approval_approved" for e in hjson["audit_events"])

        res_ep = await cli.post(
            f"/api/v1/autonomous-research/executions/{exec_id}/resume",
            json={"approval_id": app_id},
            headers=seeded["headers_owner"],
        )
        assert res_ep.status_code == 200
        assert res_ep.json()["status"] == ResearchExecutionStatus.QUEUED.value

        # Run resumed item through manager worker execution cleanly
        await manager.run_execution_now(exec_id)
        final_st = await cli.get(
            f"/api/v1/autonomous-research/executions/{exec_id}/status",
            headers=seeded["headers_owner"],
        )
        assert final_st.status_code == 200
        assert final_st.json()["status"] == ResearchExecutionStatus.COMPLETED.value

        # 9. Test manual POST /approvals + /pause + /cancel execution endpoints cleanly
        exec_2 = await p10_svc.create_execution(
            db_session,
            organization_id=org_id,
            created_by_id=owner_id,
            objective_text="Manual pause and cancel test",
            autonomous_project_id=proj_id,
            objective_id=obj_id,
        )
        exec_2_id = exec_2.id
        man_req = await cli.post(
            "/api/v1/autonomous-research/approvals",
            json={
                "organization_id": str(org_id),
                "autonomous_project_id": str(proj_id),
                "execution_id": str(exec_2_id),
                "approval_type": ApprovalType.CONSEQUENTIAL_ACTION.value,
                "subject_type": "research_execution",
                "subject_id": str(exec_2_id),
                "summary": "Manual consequential action gate",
                "evidence_references": [{"product_id": str(prod_id)}],
                "details": {"api_key": "sk-secret-must-redact"},
            },
            headers=seeded["headers_owner"],
        )
        assert man_req.status_code == 201
        man_id = man_req.json()["id"]
        assert man_req.json()["details_json"]["api_key"] == "[REDACTED]"

        c_exec = await cli.post(
            f"/api/v1/autonomous-research/executions/{exec_2_id}/cancel",
            json={"reason": "Aborted cleanly via API"},
            headers=seeded["headers_admin"],
        )
        assert c_exec.status_code == 200
        assert c_exec.json()["status"] == ResearchExecutionStatus.CANCELLED.value

        app_after = await cli.get(
            f"/api/v1/autonomous-research/approvals/{man_id}",
            headers=seeded["headers_owner"],
        )
        assert app_after.status_code == 200
        assert app_after.json()["status"] == ApprovalStatus.CANCELLED.value

        # 10. Manual pause & resume flow on QUEUED execution via API
        exec_3 = await p10_svc.create_project_and_objective(
            db_session,
            organization_id=org_id,
            created_by_id=owner_id,
            name="Manual Pause Proj",
            slug=f"mp-{uuid4().hex[:6]}",
            objective_title="US Price",
            objective_text="Check current product pricing in US",
        )
        p3, o3 = exec_3
        p3_id, o3_id, o3_text = p3.id, o3.id, o3.objective_text
        e3 = await p10_svc.create_execution(
            db_session,
            organization_id=org_id,
            created_by_id=owner_id,
            objective_text=o3_text,
            autonomous_project_id=p3_id,
            objective_id=o3_id,
            research_depth=ResearchDepth.QUICK,
        )
        e3_id = e3.id
        p_resp = await cli.post(
            f"/api/v1/autonomous-research/executions/{e3_id}/pause",
            json={"reason": "Hold before worker pops queue"},
            headers=seeded["headers_owner"],
        )
        assert p_resp.status_code == 200
        assert p_resp.json()["status"] == ResearchExecutionStatus.PAUSED.value
        r_resp = await cli.post(
            f"/api/v1/autonomous-research/executions/{e3_id}/resume",
            json={"reason": "Continue execution"},
            headers=seeded["headers_admin"],
        )
        assert r_resp.status_code == 200
        assert r_resp.json()["status"] == ResearchExecutionStatus.QUEUED.value

    await manager.stop_worker()
