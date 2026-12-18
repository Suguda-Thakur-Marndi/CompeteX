"""Stage 6 tests: full autonomous workspace API, server budget clamping, & PDF/JSON exports."""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest
from app.autonomous_research.execution_budget import HARD_MAX_TOKENS, HARD_MAX_TOOL_CALLS
from app.autonomous_research.service import AutonomousResearchService
from app.core.config import get_settings
from app.core.security import create_access_token
from app.database.session import get_session_factory
from app.jobs.manager import JobManager
from app.main import app
from app.models.agent_research import ResearchExecutionStatus
from app.models.autonomous_research import (
    AutonomousProjectStatus,
    PlanApprovalStatus,
)
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from tests.test_phase10_approval_lifecycle import _GateScriptedProvider, _seed_governance_org


def _auth_headers(user_id) -> dict[str, str]:
    tok = create_access_token(str(user_id))
    return {"Authorization": f"Bearer {tok}"}


@pytest.mark.asyncio
async def test_workspace_api_crud_planning_execution_evidence_and_exports(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Exercise all Stage 6 workspace API routes, RBAC, clamping, idempotency, & PDF/JSON export."""
    seeded = await _seed_governance_org(db_session, tag="ws6")
    org_id = seeded["org_id"]
    other_org_id = seeded["other_org_id"]
    owner_id = seeded["owner_id"]
    viewer_id = seeded["viewer_id"]
    outsider_id = seeded["outsider_id"]

    # Avoid actually pushing onto live Redis queue while testing API launch
    async def _noop_enqueue(self, session, execution):
        execution.status = ResearchExecutionStatus.QUEUED.value
        await session.commit()
        await session.refresh(execution)
        return execution

    from app.jobs.research_manager import ResearchExecutionManager

    monkeypatch.setattr(ResearchExecutionManager, "enqueue_execution", _noop_enqueue)

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        # 1. Unauthenticated access rejected with 401
        r_unauth = await client.get("/api/v1/autonomous-research/dashboard")
        assert r_unauth.status_code == 401

        # 2. Empty dashboard telemetry returns honest zero baseline + server bounds
        r_dash0 = await client.get(
            f"/api/v1/autonomous-research/dashboard?organization_id={org_id}",
            headers=_auth_headers(owner_id),
        )
        assert r_dash0.status_code == 200
        d0 = r_dash0.json()
        assert d0["total_projects"] == 0
        assert d0["active_executions"] == 0
        assert d0["pending_approvals"] == 0
        assert d0["confidence_distribution"]["average_confidence"] is None
        assert len(d0["agent_catalog"]) == 9
        assert d0["server_budget_limits"]["hard_max_tool_calls"] == HARD_MAX_TOOL_CALLS

        # 3. Viewer blocked from creating projects (403); owner succeeds (201)
        proj_payload = {
            "organization_id": str(org_id),
            "name": "US Pricing & Competition Intelligence",
            "description": "Compare verified competitor pricing and positioning in US.",
            "target_markets": ["us"],
            "competitor_scope": ["Gov Peer Brand"],
            "product_categories": ["Audio"],
            "require_plan_approval": True,
            "require_action_approval": False,
            "objective_title": "US Pricing Baseline",
            "objective_text": "Analyze competitor pricing and simulate what-if discounts in US",
            "research_depth": "standard",
            "requested_agents": ["pricing_intelligence", "strategic_decision"],
            "budget_limits": {
                "max_tool_calls": 99999,
                "max_tokens": 9999999,
                "max_cost_usd": "2.50",
            },
        }
        r_v_create = await client.post(
            "/api/v1/autonomous-research/projects",
            headers=_auth_headers(viewer_id),
            json=proj_payload,
        )
        assert r_v_create.status_code == 403

        r_create = await client.post(
            "/api/v1/autonomous-research/projects",
            headers=_auth_headers(owner_id),
            json=proj_payload,
        )
        assert r_create.status_code == 201
        proj_detail = r_create.json()
        proj_id = proj_detail["id"]
        assert proj_detail["status"] == AutonomousProjectStatus.ACTIVE.value
        assert proj_detail["target_markets"] == ["US"]
        assert proj_detail["active_objective"]["version"] == 1
        # Client budget limits clamped to server hard caps
        assert proj_detail["default_budget_json"]["max_tool_calls"] == HARD_MAX_TOOL_CALLS
        assert proj_detail["default_budget_json"]["max_tokens"] == HARD_MAX_TOKENS

        # 4. List & Edit project & Cross-tenant isolation (403)
        r_list = await client.get(
            f"/api/v1/autonomous-research/projects?organization_id={org_id}",
            headers=_auth_headers(owner_id),
        )
        assert r_list.status_code == 200
        assert r_list.json()["total"] == 1

        r_cross = await client.get(
            f"/api/v1/autonomous-research/projects/{proj_id}",
            headers=_auth_headers(outsider_id),
        )
        assert r_cross.status_code == 403

        r_patch = await client.patch(
            f"/api/v1/autonomous-research/projects/{proj_id}",
            headers=_auth_headers(owner_id),
            json={"name": "US Pricing & Competition V2", "product_categories": ["Audio", "DAC"]},
        )
        assert r_patch.status_code == 200
        assert r_patch.json()["name"] == "US Pricing & Competition V2"

        # 5. Upsert Objective -> version 2 active, version 1 preserved in history
        r_obj = await client.patch(
            f"/api/v1/autonomous-research/projects/{proj_id}/objective",
            headers=_auth_headers(owner_id),
            json={
                "title": "US Pricing + Simulation Objective v2",
                "objective_text": (
                    "Evaluate competitor pricing, what-if scenario math, and recommend strategy"
                ),
                "target_countries": ["US"],
                "product_categories": ["Audio"],
                "research_depth": "quick",
                "requested_agents": ["pricing_intelligence", "strategic_decision"],
                "budget_limits": {"max_cost_usd": "1.25"},
            },
        )
        assert r_obj.status_code == 200
        obj_v2 = r_obj.json()
        assert obj_v2["version"] == 2
        assert obj_v2["is_active"] is True

        # 6. Draft Plan Preview & Approve Plan
        r_plan = await client.post(
            f"/api/v1/autonomous-research/projects/{proj_id}/plans",
            headers=_auth_headers(owner_id),
            json={"objective_id": obj_v2["id"]},
        )
        assert r_plan.status_code == 201
        plan_json = r_plan.json()
        plan_id = plan_json["id"]
        assert plan_json["requires_human_approval"] is True
        assert plan_json["approval_status"] == PlanApprovalStatus.PENDING.value
        assert "pricing_intelligence" in plan_json["selected_agents"]

        r_plan_app = await client.post(
            f"/api/v1/autonomous-research/plans/{plan_id}/approve",
            headers=_auth_headers(owner_id),
            json={"reason": "Plan approved cleanly prior to launch"},
        )
        assert r_plan_app.status_code == 200
        assert r_plan_app.json()["approval_status"] == PlanApprovalStatus.APPROVED.value

        # 7. Launch Execution (idempotency honored)
        idem = f"launch-{uuid4().hex[:8]}"
        r_exec1 = await client.post(
            f"/api/v1/autonomous-research/projects/{proj_id}/executions",
            headers=_auth_headers(owner_id),
            json={
                "objective_id": obj_v2["id"],
                "execution_plan_id": plan_id,
                "idempotency_key": idem,
                "require_plan_approval": False,
                "require_action_approval": False,
            },
        )
        assert r_exec1.status_code == 202
        exec_id = r_exec1.json()["id"]

        r_exec2 = await client.post(
            f"/api/v1/autonomous-research/projects/{proj_id}/executions",
            headers=_auth_headers(owner_id),
            json={
                "objective_id": obj_v2["id"],
                "execution_plan_id": plan_id,
                "idempotency_key": idem,
            },
        )
        assert r_exec2.status_code == 202
        assert r_exec2.json()["id"] == exec_id

        # Execute deterministically via Stage 4/5 engine to populate real findings & report
        settings = get_settings()
        svc = AutonomousResearchService(
            settings=settings,
            session_factory=get_session_factory(),
            job_manager=JobManager(settings=settings, session_factory=get_session_factory()),
            model_provider=_GateScriptedProvider(),
        )
        run_res = await svc.execute_run(UUID(exec_id))
        assert run_res["final_status"] in {
            ResearchExecutionStatus.COMPLETED.value,
            ResearchExecutionStatus.PARTIALLY_COMPLETED.value,
        }

        # 8. Query Executions, Detail, Trace, Findings, Evidence, Recommendations
        r_ex_list = await client.get(
            f"/api/v1/autonomous-research/executions?project_id={proj_id}",
            headers=_auth_headers(owner_id),
        )
        assert r_ex_list.status_code == 200
        assert r_ex_list.json()["total"] == 1

        r_ex_det = await client.get(
            f"/api/v1/autonomous-research/executions/{exec_id}",
            headers=_auth_headers(owner_id),
        )
        assert r_ex_det.status_code == 200
        det = r_ex_det.json()
        assert det["findings_count"] >= 1
        assert det["report_id"] is not None

        r_trace = await client.get(
            f"/api/v1/autonomous-research/executions/{exec_id}/trace",
            headers=_auth_headers(owner_id),
        )
        assert r_trace.status_code == 200
        assert len(r_trace.json()["agent_runs"]) >= 3

        r_finds = await client.get(
            f"/api/v1/autonomous-research/executions/{exec_id}/findings",
            headers=_auth_headers(owner_id),
        )
        assert r_finds.status_code == 200
        assert r_finds.json()["total"] >= 1
        classifications = {f["classification"] for f in r_finds.json()["items"]}
        assert classifications & {"OBSERVED_FACT", "CALCULATED_RESULT", "ASSUMPTION"}

        r_ev = await client.get(
            f"/api/v1/autonomous-research/executions/{exec_id}/evidence",
            headers=_auth_headers(owner_id),
        )
        assert r_ev.status_code == 200
        assert r_ev.json()["total"] >= 1

        r_recs = await client.get(
            f"/api/v1/autonomous-research/executions/{exec_id}/recommendations",
            headers=_auth_headers(owner_id),
        )
        assert r_recs.status_code == 200
        recs_items = r_recs.json()["items"]
        assert len(recs_items) >= 1
        rec_id = recs_items[0]["id"]

        # Viewer forbidden on recommendation decision; owner approves cleanly
        r_rec_v = await client.post(
            f"/api/v1/autonomous-research/recommendations/{rec_id}/decision",
            headers=_auth_headers(viewer_id),
            json={"decision": "approved", "reason": "Viewer cannot decide"},
        )
        assert r_rec_v.status_code == 403

        r_rec_ok = await client.post(
            f"/api/v1/autonomous-research/recommendations/{rec_id}/decision",
            headers=_auth_headers(owner_id),
            json={"decision": "approved", "reason": "Validated pricing upside"},
        )
        assert r_rec_ok.status_code == 200
        assert r_rec_ok.json()["approval_status"] == "approved"

        # 9. Report retrieval, JSON export & ReportLab PDF export
        r_rep_list = await client.get(
            f"/api/v1/autonomous-research/reports?execution_id={exec_id}",
            headers=_auth_headers(owner_id),
        )
        assert r_rep_list.status_code == 200
        assert r_rep_list.json()["total"] == 1
        rep_id = r_rep_list.json()["items"][0]["id"]

        r_rep_det = await client.get(
            f"/api/v1/autonomous-research/reports/{rep_id}",
            headers=_auth_headers(owner_id),
        )
        assert r_rep_det.status_code == 200

        r_json_exp = await client.get(
            f"/api/v1/autonomous-research/reports/{rep_id}/export?format=json",
            headers=_auth_headers(owner_id),
        )
        assert r_json_exp.status_code == 200
        assert "application/json" in r_json_exp.headers["content-type"]
        assert r_json_exp.json()["report"]["id"] == rep_id

        r_pdf_exp = await client.get(
            f"/api/v1/autonomous-research/reports/{rep_id}/export?format=pdf",
            headers=_auth_headers(owner_id),
        )
        assert r_pdf_exp.status_code == 200
        assert "application/pdf" in r_pdf_exp.headers["content-type"]
        assert r_pdf_exp.content.startswith(b"%PDF-")
        assert len(r_pdf_exp.content) > 1000

        # Outsider cross-org export rejected 403
        r_cross_pdf = await client.get(
            f"/api/v1/autonomous-research/reports/{rep_id}/export?format=pdf",
            headers=_auth_headers(outsider_id),
        )
        assert r_cross_pdf.status_code == 403

        # 10. Archive project blocks new launches (409) and updates dashboard counts
        r_arch = await client.post(
            f"/api/v1/autonomous-research/projects/{proj_id}/archive",
            headers=_auth_headers(owner_id),
        )
        assert r_arch.status_code == 200
        assert r_arch.json()["status"] == AutonomousProjectStatus.ARCHIVED.value

        r_launch_arch = await client.post(
            f"/api/v1/autonomous-research/projects/{proj_id}/executions",
            headers=_auth_headers(owner_id),
            json={},
        )
        assert r_launch_arch.status_code == 409

        r_dash_after = await client.get(
            f"/api/v1/autonomous-research/dashboard?organization_id={org_id}",
            headers=_auth_headers(owner_id),
        )
        assert r_dash_after.status_code == 200
        da = r_dash_after.json()
        assert da["total_projects"] == 1
        assert da["archived_projects"] == 1
        assert da["completed_executions"] >= 1
        assert da["evidence_coverage"]["total_findings"] >= 1
        assert da["confidence_distribution"]["average_confidence"] is not None

        # Other organization remains isolated with zero counts
        r_dash_other = await client.get(
            f"/api/v1/autonomous-research/dashboard?organization_id={other_org_id}",
            headers=_auth_headers(outsider_id),
        )
        assert r_dash_other.status_code == 200
        assert r_dash_other.json()["total_projects"] == 0
