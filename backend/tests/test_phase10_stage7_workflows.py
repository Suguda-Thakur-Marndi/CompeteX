"""Stage 7 tests: all 10 end-to-end autonomous research & cross-phase workflows."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import uuid4

import pytest
from app.agents.llm.provider import BaseModelProvider, ModelCallUsage, StructuredModelResponse
from app.autonomous_research.approvals import ApprovalGovernanceService
from app.autonomous_research.service import AutonomousResearchService
from app.autonomous_research.workspace import AutonomousWorkspaceService
from app.core.config import get_settings
from app.core.exceptions import ConflictError
from app.database.session import get_session_factory
from app.jobs.manager import JobManager
from app.models.agent_research import (
    AgentRun,
    ResearchDepth,
    ResearchExecution,
    ResearchExecutionStatus,
)
from app.models.autonomous_research import (
    ApprovalStatus,
    AutonomousResearchReport,
    EvidenceClassification,
    FindingCategory,
    ResearchApproval,
    ResearchEvidenceLink,
    ResearchFinding,
)
from app.models.competitor import Competitor
from app.models.connector import (
    ConnectorConfiguration,
    ConnectorRegistryEntry,
    ProductMatchReview,
    ReviewObservation,
    SourcePolicy,
)
from app.models.monitoring import NotificationChannel, NotificationDelivery
from app.models.product import Product
from app.models.research_source import ResearchSource
from app.models.user import User
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tests.test_phase10_approval_lifecycle import _seed_governance_org


class _Stage7ScriptedProvider(BaseModelProvider):
    """Deterministic test provider verifying cross-phase integration cleanly."""

    def resolve_provider_and_model(
        self,
        *,
        provider_override: str | None = None,
        model_override: str | None = None,
    ) -> tuple[str, str]:
        return (provider_override or "gemini", model_override or "gemini-2.5-flash")

    async def generate_structured(
        self,
        *,
        schema: type[Any],
        system_prompt: str,
        user_prompt: str,
        node_name: str,
        temperature: float | None = None,
        provider_override: str | None = None,
        model_override: str | None = None,
    ) -> StructuredModelResponse[Any]:
        name = schema.__name__
        if name == "PlannerRefinementLLMOutput":
            parsed: BaseModel = schema(
                interpreted_objective="Evaluate verified peer pricing & evidence cleanly.",
                research_questions=["What verified competitor & pricing evidence exists?"],
                additional_missing_inputs=[],
            )
        elif name == "DecisionFramingLLMOutput":
            parsed = schema(
                action_summary="Consider measured -8% pricing positioning test.",
                rationale="Grounded in deterministic Phase 7 Decimal calculations.",
                risks=["Sample depth varies by SKU."],
            )
        else:
            parsed = schema(
                executive_summary=(
                    "Evidence-backed multi-agent competitive summary completed cleanly."
                ),
                key_limitations=[],
            )
        return StructuredModelResponse(
            parsed=parsed,
            usage=ModelCallUsage(
                provider="gemini",
                model_name="gemini-2.5-flash",
                prompt_tokens=30,
                completion_tokens=20,
                total_tokens=50,
                estimated_cost_usd=Decimal("0.000120"),
                latency_ms=4,
            ),
        )


@pytest.mark.asyncio
async def test_stage7_e2e_discovery_pricing_comparison_reviews_and_forecast_gates(
    db_session: AsyncSession,
) -> None:
    """Verify Discovery, Pricing, Product Comparison, Reviews, & Forecast Gates (1,2,3,4,8)."""
    seeded = await _seed_governance_org(db_session, tag="s7core")
    org_id = seeded["org_id"]
    owner_id = seeded["owner_id"]
    prod_id = seeded["prod_id"]
    base_prod = await db_session.get(Product, prod_id)
    assert base_prod is not None and base_prod.source_id is not None
    src_id = base_prod.source_id

    # Seed peer SKU under a distinct competitor for Phase 8 CrossSourceEntityResolver POSSIBLE_MATCH
    peer_comp = Competitor(
        organization_id=org_id,
        market_id=base_prod.market_id,
        name="GovAudio Direct Store",
        slug=f"govaudio-direct-{uuid4().hex[:5]}",
        domain="direct.govaudio.example.com",
        website_url="https://direct.govaudio.example.com",
        source_key=f"gov_peer_{uuid4().hex[:4]}",
    )
    db_session.add(peer_comp)
    await db_session.flush()
    peer_sku = Product(
        organization_id=org_id,
        competitor_id=peer_comp.id,
        market_id=base_prod.market_id,
        source_id=src_id,
        external_id=f"peer-{uuid4().hex[:6]}",
        title="Governance Reference Headset Pro Variant",
        brand="GovAudio",
        gtin=None,
        category="audio",
        product_url="https://govpeer.example.com/headset-pro",
        source_url="https://govpeer.example.com/feed.json",
        collected_at=datetime.now(UTC),
    )
    db_session.add(peer_sku)

    # Seed Phase 8 permitted SourcePolicy + ConnectorConfiguration
    src_row = await db_session.get(ResearchSource, src_id)
    assert src_row is not None
    reg_row = (
        await db_session.execute(
            select(ConnectorRegistryEntry).where(
                ConnectorRegistryEntry.connector_key == src_row.source_key
            )
        )
    ).scalar_one_or_none()
    if reg_row is None:
        db_session.add(
            ConnectorRegistryEntry(
                connector_key=src_row.source_key,
                provider_name="Test Feed Provider",
                name="Test Connector",
                category="ecommerce_feed",
                base_url="https://govpeer.example.com",
                permission_requirements="Permitted test feed",
            )
        )
        await db_session.flush()
    cfg = ConnectorConfiguration(
        organization_id=org_id,
        connector_key=src_row.source_key,
        research_source_id=src_id,
        name="Gov Permitted Feed",
        enabled=True,
        lifecycle_state="ACTIVE",
        config_settings={"base_url": "https://govpeer.example.com"},
    )
    db_session.add(cfg)
    await db_session.flush()
    db_session.add(
        SourcePolicy(
            organization_id=org_id,
            configuration_id=cfg.id,
            connector_key=src_row.source_key,
            permission_granted=True,
            permission_evidence_note="Permitted test source",
            allowed_countries=["US"],
        )
    )

    # Seed 5 authorized reviews (text_access_permitted=True) hitting complaint threshold
    now = datetime.now(UTC)
    for i in range(5):
        db_session.add(
            ReviewObservation(
                organization_id=org_id,
                product_id=prod_id,
                source_id=src_id,
                configuration_id=cfg.id,
                external_review_id=f"rev-auth-{uuid4().hex[:6]}-{i}",
                rating=Decimal("2.00"),
                review_title="Battery drain complaint",
                review_text=(
                    "Battery drains quickly after short charging; packaging seal was also loose."
                ),
                reviewed_at=now - timedelta(days=1),
                verified_purchase=True,
                language="en",
                text_access_permitted=True,
                is_aggregate_only=False,
                source_url="https://govpeer.example.com/reviews",
                consent_metadata={"authorized": True},
            )
        )
    await db_session.commit()

    settings = get_settings()
    svc = AutonomousResearchService(
        settings=settings,
        session_factory=get_session_factory(),
        job_manager=JobManager(settings=settings, session_factory=get_session_factory()),
        model_provider=_Stage7ScriptedProvider(),
    )
    proj, obj = await svc.create_project_and_objective(
        db_session,
        organization_id=org_id,
        created_by_id=owner_id,
        name="Stage 7 Core Suite",
        slug=f"s7-core-{uuid4().hex[:6]}",
        objective_title="Full Multi-Workflow Validation",
        objective_text="Discover competitors, compare products, analyze pricing and reviews",
        target_countries=["US"],
        research_depth=ResearchDepth.STANDARD,
    )

    # Workflow 1: Competitor Discovery
    ex_disc = await svc.create_execution(
        db_session,
        organization_id=org_id,
        created_by_id=owner_id,
        objective_text="Discover competing stores in US",
        autonomous_project_id=proj.id,
        objective_id=obj.id,
    )
    r_disc = await svc.execute_run(ex_disc.id, requested_agents=["competitor_discovery"])
    assert r_disc["final_status"] == ResearchExecutionStatus.COMPLETED.value
    disc_finds = (
        (
            await db_session.execute(
                select(ResearchFinding).where(ResearchFinding.execution_id == ex_disc.id)
            )
        )
        .scalars()
        .all()
    )
    assert any(f.finding_category == FindingCategory.COMPETITOR.value for f in disc_finds)

    # Workflow 2 & 8: Pricing Research + Insufficient Forecasting History refusal
    ex_price = await svc.create_execution(
        db_session,
        organization_id=org_id,
        created_by_id=owner_id,
        objective_text="Analyze US product pricing and forecast horizon",
        autonomous_project_id=proj.id,
        objective_id=obj.id,
    )
    r_price = await svc.execute_run(ex_price.id, requested_agents=["pricing_intelligence"])
    assert r_price["final_status"] == ResearchExecutionStatus.COMPLETED.value
    price_runs = (
        (await db_session.execute(select(AgentRun).where(AgentRun.execution_id == ex_price.id)))
        .scalars()
        .all()
    )
    assert not any(r.node_name == "customer" for r in price_runs)
    price_finds = (
        (
            await db_session.execute(
                select(ResearchFinding).where(ResearchFinding.execution_id == ex_price.id)
            )
        )
        .scalars()
        .all()
    )
    assert any(
        "insufficient" in f.title.lower() or "insufficient" in f.claim_text.lower()
        for f in price_finds
    )

    # Workflow 3: Product Comparison + Entity Resolution
    ex_prod = await svc.create_execution(
        db_session,
        organization_id=org_id,
        created_by_id=owner_id,
        objective_text="Compare product specifications and SKU matches in US",
        autonomous_project_id=proj.id,
        objective_id=obj.id,
    )
    r_prod = await svc.execute_run(ex_prod.id, requested_agents=["product_intelligence"])
    assert r_prod["final_status"] == ResearchExecutionStatus.COMPLETED.value
    matches = (
        (
            await db_session.execute(
                select(ProductMatchReview).where(ProductMatchReview.organization_id == org_id)
            )
        )
        .scalars()
        .all()
    )
    assert len(matches) >= 1

    # Workflow 4A: Customer Intelligence WITH permitted reviews
    ex_cust_ok = await svc.create_execution(
        db_session,
        organization_id=org_id,
        created_by_id=owner_id,
        objective_text="Analyze customer complaints and ratings in US",
        autonomous_project_id=proj.id,
        objective_id=obj.id,
    )
    r_cust_ok = await svc.execute_run(ex_cust_ok.id, requested_agents=["customer_intelligence"])
    assert r_cust_ok["final_status"] == ResearchExecutionStatus.COMPLETED.value
    cust_finds = (
        (
            await db_session.execute(
                select(ResearchFinding).where(
                    ResearchFinding.execution_id == ex_cust_ok.id,
                    ResearchFinding.finding_category == FindingCategory.CUSTOMER.value,
                )
            )
        )
        .scalars()
        .all()
    )
    assert any(
        f.classification == EvidenceClassification.CALCULATED_RESULT.value and "n=5" in f.claim_text
        for f in cust_finds
    )

    # Workflow 4B: Unpermitted reviews -> explicit unavailable disclosure (no fabricated text)
    seeded_no_rev = await _seed_governance_org(db_session, tag="s7norev")
    ex_cust_none = await svc.create_execution(
        db_session,
        organization_id=seeded_no_rev["org_id"],
        created_by_id=seeded_no_rev["owner_id"],
        objective_text="Analyze customer complaints in US",
    )
    r_cust_none = await svc.execute_run(ex_cust_none.id, requested_agents=["customer_intelligence"])
    assert r_cust_none["final_status"] == ResearchExecutionStatus.COMPLETED.value
    none_finds = (
        (
            await db_session.execute(
                select(ResearchFinding).where(
                    ResearchFinding.execution_id == ex_cust_none.id,
                    ResearchFinding.finding_category == FindingCategory.CUSTOMER.value,
                )
            )
        )
        .scalars()
        .all()
    )
    assert any("unavailable" in f.title.lower() for f in none_finds)


@pytest.mark.asyncio
async def test_stage7_e2e_approvals_notifications_partial_failure_and_report_exports(
    db_session: AsyncSession,
) -> None:
    """Verify Approval + Alerts, Reject, Expire, Partial Fail, & Report Export (5,6,7,9,10)."""
    seeded = await _seed_governance_org(db_session, tag="s7hitl")
    org_id = seeded["org_id"]
    owner_id = seeded["owner_id"]
    reviewer_id = seeded["reviewer_id"]
    settings = get_settings()

    svc = AutonomousResearchService(
        settings=settings,
        session_factory=get_session_factory(),
        job_manager=JobManager(settings=settings, session_factory=get_session_factory()),
        model_provider=_Stage7ScriptedProvider(),
    )
    gov = ApprovalGovernanceService(settings=settings, session_factory=get_session_factory())
    ws = AutonomousWorkspaceService(settings=settings, session_factory=get_session_factory())

    proj, obj = await svc.create_project_and_objective(
        db_session,
        organization_id=org_id,
        created_by_id=owner_id,
        name="Stage 7 Governance & Export",
        slug=f"s7-hitl-{uuid4().hex[:6]}",
        objective_title="Gated Pricing Strategy",
        objective_text="Analyze US prices and simulate strategic price adjustment",
        target_countries=["US"],
    )
    proj_id = proj.id
    obj_id = obj.id

    # Workflow 5 & 10: Approval Gate + Phase 5 In-App Notification + Full Report JSON & PDF Export
    ex_ok = await svc.create_execution(
        db_session,
        organization_id=org_id,
        created_by_id=owner_id,
        objective_text=obj.objective_text,
        autonomous_project_id=proj_id,
        objective_id=obj_id,
    )
    paused = await svc.execute_run(
        ex_ok.id,
        requested_agents=["pricing_intelligence", "strategic_decision"],
        extra_state={"require_plan_approval": True, "require_action_approval": False},
    )
    assert paused["interrupted"] is True

    # Phase 5 NotificationDelivery row emitted in-app for authorized org reviewers
    notifs = (
        (
            await db_session.execute(
                select(NotificationDelivery).where(
                    NotificationDelivery.organization_id == org_id,
                    NotificationDelivery.channel == NotificationChannel.IN_APP.value,
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(notifs) >= 1
    assert any("Approval Required" in n.title for n in notifs)

    app_ok = (
        await db_session.execute(
            select(ResearchApproval).where(ResearchApproval.execution_id == ex_ok.id)
        )
    ).scalar_one()
    reviewer_u = await db_session.get(User, reviewer_id)
    assert reviewer_u is not None
    await gov.decide_approval(
        db_session,
        reviewer_u,
        approval_id=app_ok.id,
        decision=ApprovalStatus.APPROVED,
        reason="Approved for Stage 7 end-to-end report verification.",
        auto_resume=False,
    )
    res_done = await svc.execute_run(ex_ok.id)
    assert res_done["final_status"] == ResearchExecutionStatus.COMPLETED.value

    rep = (
        await db_session.execute(
            select(AutonomousResearchReport).where(
                AutonomousResearchReport.execution_id == ex_ok.id
            )
        )
    ).scalar_one()
    owner_u = await db_session.get(User, owner_id)
    assert owner_u is not None
    json_str, json_mt, _ = await ws.export_report(
        db_session, owner_u, report_id=rep.id, export_format="json"
    )
    assert json_mt == "application/json"
    assert '"approvals"' in json_str and '"findings"' in json_str

    pdf_bytes, pdf_mt, _ = await ws.export_report(
        db_session, owner_u, report_id=rep.id, export_format="pdf"
    )
    assert pdf_mt == "application/pdf"
    assert isinstance(pdf_bytes, bytes) and pdf_bytes.startswith(b"%PDF-")

    # Workflow 6: Rejected plan_scope cancels execution cleanly
    ex_rej = await svc.create_execution(
        db_session,
        organization_id=org_id,
        created_by_id=owner_id,
        objective_text="US price check requiring plan gate",
        autonomous_project_id=proj_id,
        objective_id=obj_id,
    )
    ex_rej_id = ex_rej.id
    await svc.execute_run(
        ex_rej_id,
        requested_agents=["pricing_intelligence"],
        extra_state={"require_plan_approval": True},
    )
    app_rej = (
        await db_session.execute(
            select(ResearchApproval).where(ResearchApproval.execution_id == ex_rej_id)
        )
    ).scalar_one()
    await gov.decide_approval(
        db_session,
        reviewer_u,
        approval_id=app_rej.id,
        decision=ApprovalStatus.REJECTED,
        reason="Rejected in Stage 7 gate test",
        auto_resume=False,
    )
    db_session.expire_all()
    rej_row = await db_session.get(ResearchExecution, ex_rej_id)
    assert rej_row is not None and rej_row.status == ResearchExecutionStatus.CANCELLED.value

    # Workflow 7: Expired approval reconciles cleanly & blocks resume
    ex_exp = await svc.create_execution(
        db_session,
        organization_id=org_id,
        created_by_id=owner_id,
        objective_text="US expiry check",
        autonomous_project_id=proj_id,
        objective_id=obj_id,
    )
    ex_exp_id = ex_exp.id
    await svc.execute_run(
        ex_exp_id,
        requested_agents=["pricing_intelligence"],
        extra_state={"require_plan_approval": True},
    )
    app_exp = (
        await db_session.execute(
            select(ResearchApproval).where(ResearchApproval.execution_id == ex_exp_id)
        )
    ).scalar_one()
    app_exp_id = app_exp.id
    app_exp.expires_at = datetime.now(UTC) - timedelta(seconds=10)
    await db_session.commit()
    tick = await gov.expire_stale_for_organizations(db_session, organization_ids=[org_id])
    await db_session.commit()
    assert tick["expired"] >= 1
    owner_u = await db_session.get(User, owner_id)
    assert owner_u is not None
    with pytest.raises(ConflictError):
        await gov.resume_execution_safe(
            db_session, owner_u, execution_id=ex_exp_id, approval_id=app_exp_id
        )

    # Workflow 9: Partial agent failure preserves sibling branch results -> PARTIALLY_COMPLETED
    async def _failing_pricing_tool(runtime, **kwargs):
        raise RuntimeError("Simulated upstream pricing database timeout")

    svc.tool_registry._handlers["analyze_pricing_and_fx"] = _failing_pricing_tool
    ex_part = await svc.create_execution(
        db_session,
        organization_id=org_id,
        created_by_id=owner_id,
        objective_text="Compare pricing and market benchmarks",
        autonomous_project_id=proj_id,
        objective_id=obj_id,
    )
    res_part = await svc.execute_run(
        ex_part.id,
        requested_agents=["pricing_intelligence", "market_intelligence"],
    )
    assert res_part["final_status"] == ResearchExecutionStatus.PARTIALLY_COMPLETED.value
    part_finds = (
        (
            await db_session.execute(
                select(ResearchFinding).where(ResearchFinding.execution_id == ex_part.id)
            )
        )
        .scalars()
        .all()
    )
    assert any(f.finding_category == FindingCategory.MARKET.value for f in part_finds)
    ev_links = (
        (
            await db_session.execute(
                select(ResearchEvidenceLink).where(ResearchEvidenceLink.execution_id == ex_part.id)
            )
        )
        .scalars()
        .all()
    )
    assert len(ev_links) >= 1
