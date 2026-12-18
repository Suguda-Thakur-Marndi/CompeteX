"""Stage 5 tests: HITL approval lifecycle, all 5 gate types, anti-replay, SoD & audit events."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import uuid4

import pytest
from app.agents.llm.provider import BaseModelProvider, ModelCallUsage, StructuredModelResponse
from app.autonomous_research.approvals import (
    EVENT_APPROVAL_APPROVED,
    EVENT_APPROVAL_CANCELLED,
    EVENT_APPROVAL_EXPIRED,
    EVENT_APPROVAL_REQUESTED,
    EVENT_EXECUTION_CANCELLED,
    EVENT_EXECUTION_PAUSED,
    EVENT_EXECUTION_RESUMED,
    EVENT_RESUME_FAILURE,
    ApprovalGovernanceService,
)
from app.autonomous_research.service import AutonomousResearchService
from app.core.config import get_settings
from app.core.exceptions import AuthorizationError, ConflictError
from app.core.security import hash_password
from app.database.session import get_redis_client, get_session_factory
from app.jobs.manager import JobManager
from app.models.agent_research import (
    AgentExecutionEvent,
    ResearchDepth,
    ResearchExecution,
    ResearchExecutionStatus,
)
from app.models.autonomous_research import (
    ApprovalStatus,
    ApprovalType,
    PlanApprovalStatus,
    RecommendationApprovalStatus,
    ResearchApproval,
    ResearchExecutionPlan,
    ResearchRecommendation,
)
from app.models.competitor import Competitor
from app.models.market import Market
from app.models.membership import OrganizationMembership, OrganizationRole
from app.models.organization import Organization
from app.models.price_observation import PriceObservation
from app.models.product import DataQualityStatus, Product
from app.models.research_source import ResearchSource
from app.models.user import User
from langgraph.errors import GraphInterrupt  # noqa: F401
from langgraph.types import Command
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


class _GateScriptedProvider(BaseModelProvider):
    """Deterministic test model provider (not claimed as live LLM execution)."""

    def __init__(self) -> None:
        self.calls: list[str] = []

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
        self.calls.append(node_name)
        name = schema.__name__
        if name == "PlannerRefinementLLMOutput":
            parsed: BaseModel = schema(
                interpreted_objective="Evaluate competitor pricing safely with HITL gate.",
                research_questions=["What is verified peer price?"],
                additional_missing_inputs=[],
            )
        elif name == "DecisionFramingLLMOutput":
            parsed = schema(
                action_summary="Propose -8% adjustment contingent on commercial sign-off.",
                rationale="Derived strictly from Phase 7 Decimal simulation.",
                risks=["Unit cost unavailable."],
            )
        else:
            parsed = schema(
                executive_summary="Verified HITL synthesis complete.",
                key_limitations=[],
            )
        return StructuredModelResponse(
            parsed=parsed,
            usage=ModelCallUsage(
                provider="gemini",
                model_name="gemini-2.5-flash",
                prompt_tokens=25,
                completion_tokens=15,
                total_tokens=40,
                estimated_cost_usd=Decimal("0.000100"),
                latency_ms=3,
            ),
        )


async def _seed_governance_org(session: AsyncSession, *, tag: str) -> dict[str, Any]:
    now = (datetime.now(UTC) - timedelta(days=1)).replace(
        hour=12, minute=0, second=0, microsecond=0
    )
    owner = User(
        email=f"own_{tag}_{uuid4().hex[:6]}@competex.ai",
        full_name="Org Owner",
        password_hash=hash_password("StrongPassword123!"),
    )
    reviewer = User(
        email=f"rev_{tag}_{uuid4().hex[:6]}@competex.ai",
        full_name="Org Reviewer",
        password_hash=hash_password("StrongPassword123!"),
    )
    viewer = User(
        email=f"view_{tag}_{uuid4().hex[:6]}@competex.ai",
        full_name="Org Viewer",
        password_hash=hash_password("StrongPassword123!"),
    )
    outsider = User(
        email=f"out_{tag}_{uuid4().hex[:6]}@competex.ai",
        full_name="Other Org User",
        password_hash=hash_password("StrongPassword123!"),
    )
    session.add_all([owner, reviewer, viewer, outsider])
    await session.flush()

    org = Organization(
        name=f"Gov Org {tag}",
        slug=f"gov-org-{tag}-{uuid4().hex[:6]}",
        owner_id=owner.id,
    )
    other_org = Organization(
        name=f"Other Gov Org {tag}",
        slug=f"other-gov-{tag}-{uuid4().hex[:6]}",
        owner_id=outsider.id,
    )
    session.add_all([org, other_org])
    await session.flush()

    session.add_all(
        [
            OrganizationMembership(
                organization_id=org.id, user_id=owner.id, role=OrganizationRole.OWNER
            ),
            OrganizationMembership(
                organization_id=org.id, user_id=reviewer.id, role=OrganizationRole.ADMIN
            ),
            OrganizationMembership(
                organization_id=org.id, user_id=viewer.id, role=OrganizationRole.VIEWER
            ),
            OrganizationMembership(
                organization_id=other_org.id, user_id=outsider.id, role=OrganizationRole.OWNER
            ),
        ]
    )
    market = Market(
        code=f"G{uuid4().hex[:3]}",
        name="United States",
        country_code="US",
        currency_code="USD",
        region="North America",
        timezone="America/New_York",
    )
    session.add(market)
    await session.flush()

    src = ResearchSource(
        source_key=f"gov_src_{tag}_{uuid4().hex[:4]}",
        name="Gov Feed",
        source_type="api",
        base_url="https://govfeed.example.com",
        supported_countries=["US"],
        supported_methods=["api"],
        is_active=True,
    )
    session.add(src)
    await session.flush()

    comp = Competitor(
        organization_id=org.id,
        market_id=market.id,
        name="Gov Peer Brand",
        slug=f"gp-{tag}-{uuid4().hex[:5]}",
        domain="govpeer.example.com",
        website_url="https://govpeer.example.com",
        source_key=src.source_key,
    )
    session.add(comp)
    await session.flush()

    prod = Product(
        organization_id=org.id,
        competitor_id=comp.id,
        market_id=market.id,
        source_id=src.id,
        external_id=f"sku-{uuid4().hex[:6]}",
        title="Governance Reference Headset",
        brand="GovAudio",
        gtin="0123456789012",
        category="audio",
        product_url="https://govpeer.example.com/headset",
        source_url="https://govpeer.example.com/feed.json",
        collected_at=now,
    )
    other_comp = Competitor(
        organization_id=other_org.id,
        market_id=market.id,
        name="Foreign Org Brand",
        slug=f"for-{tag}-{uuid4().hex[:5]}",
        domain="foreign.example.com",
        website_url="https://foreign.example.com",
        source_key=src.source_key,
    )
    session.add_all([prod, other_comp])
    await session.flush()

    other_prod = Product(
        organization_id=other_org.id,
        competitor_id=other_comp.id,
        market_id=market.id,
        source_id=src.id,
        external_id=f"fsku-{uuid4().hex[:6]}",
        title="Foreign Org SKU",
        category="audio",
        product_url="https://foreign.example.com/item",
        source_url="https://foreign.example.com/feed.json",
        collected_at=now,
    )
    session.add(other_prod)
    await session.flush()

    session.add(
        PriceObservation(
            organization_id=org.id,
            product_id=prod.id,
            market_id=market.id,
            source_id=src.id,
            price_amount=Decimal("180.00"),
            currency_code="USD",
            is_discounted=False,
            availability="in_stock",
            data_quality_status=DataQualityStatus.VALID.value,
            source_url="https://govpeer.example.com/feed.json",
            observed_at=now,
        )
    )
    await session.commit()
    return {
        "owner": owner,
        "reviewer": reviewer,
        "viewer": viewer,
        "outsider": outsider,
        "org": org,
        "other_org": other_org,
        "prod": prod,
        "other_prod": other_prod,
        "owner_id": owner.id,
        "reviewer_id": reviewer.id,
        "viewer_id": viewer.id,
        "outsider_id": outsider.id,
        "org_id": org.id,
        "other_org_id": other_org.id,
        "prod_id": prod.id,
        "other_prod_id": other_prod.id,
    }


@pytest.mark.asyncio
async def test_plan_scope_interrupt_pause_block_approve_resume_and_anti_replay(
    db_session: AsyncSession,
) -> None:
    """Verify LangGraph interrupt at plan_approval_gate, pending block, SoD, & anti-replay."""
    seeded = await _seed_governance_org(db_session, tag="plan")
    org_id = seeded["org_id"]
    owner_id = seeded["owner_id"]
    reviewer_id = seeded["reviewer_id"]
    viewer_id = seeded["viewer_id"]
    settings = get_settings()
    provider = _GateScriptedProvider()
    svc = AutonomousResearchService(
        settings=settings,
        session_factory=get_session_factory(),
        job_manager=JobManager(settings=settings, session_factory=get_session_factory()),
        redis_client=get_redis_client(),
        model_provider=provider,
    )
    gov = ApprovalGovernanceService(settings=settings, session_factory=get_session_factory())

    proj, obj = await svc.create_project_and_objective(
        db_session,
        organization_id=org_id,
        created_by_id=owner_id,
        name="Plan Gate Campaign",
        slug=f"plan-gate-{uuid4().hex[:6]}",
        objective_title="US Headset Pricing",
        objective_text="Analyze current product pricing in US",
        research_depth=ResearchDepth.QUICK,
        budget_overrides={"require_separation_of_duties": True},
    )
    proj_id, obj_id, obj_text = proj.id, obj.id, obj.objective_text
    proj.require_plan_approval = True
    await db_session.commit()

    exec_row = await svc.create_execution(
        db_session,
        organization_id=org_id,
        created_by_id=owner_id,
        objective_text=obj_text,
        autonomous_project_id=proj_id,
        objective_id=obj_id,
        research_depth=ResearchDepth.QUICK,
    )
    exec_id = exec_row.id

    # Step 1: Run starts -> planner runs once -> pauses at plan_approval_gate
    first = await svc.execute_run(exec_id)
    assert first["interrupted"] is True
    assert first["status"] == ResearchExecutionStatus.AWAITING_APPROVAL.value
    assert provider.calls.count("planner") == 1

    db_session.expire_all()
    persisted = await db_session.get(ResearchExecution, exec_id)
    assert persisted is not None
    assert persisted.status == ResearchExecutionStatus.AWAITING_APPROVAL.value
    assert persisted.paused_at is not None
    assert persisted.execution_plan_id is not None

    plan_row = await db_session.get(ResearchExecutionPlan, persisted.execution_plan_id)
    assert plan_row is not None
    assert plan_row.approval_status == PlanApprovalStatus.PENDING.value

    approvals = (
        (
            await db_session.execute(
                select(ResearchApproval).where(ResearchApproval.execution_id == exec_id)
            )
        )
        .scalars()
        .all()
    )
    assert len(approvals) == 1
    approval = approvals[0]
    app_id = approval.id
    app_subj_type = approval.subject_type
    app_subj_id = approval.subject_id
    assert approval.approval_type == ApprovalType.PLAN_SCOPE.value
    assert approval.status == ApprovalStatus.PENDING.value

    # Step 2: Graph CANNOT proceed past gate while approval remains pending
    blocked = await svc.execute_run(exec_id)
    assert "error" in blocked
    assert "pending" in blocked["error"].lower()
    assert provider.calls.count("planner") == 1

    # Duplicate request returns same pending approval idempotently cleanly
    dup, created = await gov.create_approval_request(
        db_session,
        organization_id=org_id,
        execution_id=exec_id,
        approval_type=ApprovalType.PLAN_SCOPE,
        subject_type=app_subj_type,
        subject_id=app_subj_id,
        summary="Duplicate gate check",
        requested_by_id=owner_id,
    )
    await db_session.commit()
    assert created is False
    assert dup.id == app_id

    # Step 3: Separation of duties blocks owner from approving own request
    owner_u = await db_session.get(User, owner_id)
    viewer_u = await db_session.get(User, viewer_id)
    reviewer_u = await db_session.get(User, reviewer_id)
    assert owner_u is not None and viewer_u is not None and reviewer_u is not None

    with pytest.raises(AuthorizationError):
        await gov.decide_approval(
            db_session,
            owner_u,
            approval_id=app_id,
            decision=ApprovalStatus.APPROVED,
            reason="Trying self-approval",
            auto_resume=False,
        )

    # Step 4: Viewer cannot approve
    with pytest.raises(AuthorizationError):
        await gov.decide_approval(
            db_session,
            viewer_u,
            approval_id=app_id,
            decision=ApprovalStatus.APPROVED,
            reason="Viewer attempt",
            auto_resume=False,
        )

    # Step 5: Concurrent approve/reject race on dedicated approval -> exact winner + ConflictError
    race_exec = await svc.create_execution(
        db_session,
        organization_id=org_id,
        created_by_id=owner_id,
        objective_text="Concurrency race check",
        autonomous_project_id=proj_id,
        objective_id=obj_id,
    )
    race_exec_id = race_exec.id
    race_app, _ = await gov.create_approval_request(
        db_session,
        organization_id=org_id,
        autonomous_project_id=proj_id,
        execution_id=race_exec_id,
        approval_type=ApprovalType.CONSEQUENTIAL_ACTION,
        subject_type="consequential_action_batch",
        subject_id=race_exec_id,
        summary="Concurrent decision race",
        requested_by_id=owner_id,
    )
    race_app_id = race_app.id
    await db_session.commit()

    factory = get_session_factory()

    async def _race(uid: Any, dec: ApprovalStatus) -> str:
        async with factory() as s:
            u = await s.get(User, uid)
            assert u is not None
            g = ApprovalGovernanceService(settings=settings, session_factory=factory)
            try:
                await g.decide_approval(
                    s,
                    u,
                    approval_id=race_app_id,
                    decision=dec,
                    reason=f"Race {dec.value}",
                    auto_resume=False,
                )
                return f"committed:{dec.value}"
            except ConflictError:
                return "conflict"

    r1, r2 = await asyncio.gather(
        _race(reviewer_id, ApprovalStatus.APPROVED),
        _race(reviewer_id, ApprovalStatus.REJECTED),
    )
    assert sorted([r1, r2]) in (
        ["committed:approved", "conflict"],
        ["committed:rejected", "conflict"],
    )

    # Approve plan_scope deterministically cleanly for Step 6-7 verification
    reviewer_u = await db_session.get(User, reviewer_id)
    assert reviewer_u is not None
    await gov.decide_approval(
        db_session,
        reviewer_u,
        approval_id=app_id,
        decision=ApprovalStatus.APPROVED,
        reason="Verified plan budget and US scope",
        auto_resume=False,
    )

    # Step 6: Prepare resume and verify planner DOES NOT re-execute on checkpoint resume
    db_session.expire_all()
    persisted = await db_session.get(ResearchExecution, exec_id)
    assert persisted is not None
    await svc.prepare_resume(db_session, persisted)
    resumed = await svc.execute_run(exec_id)
    assert resumed["final_status"] == ResearchExecutionStatus.COMPLETED.value
    assert provider.calls.count("planner") == 1

    # Step 7: Replay attempt with already-consumed approval_id MUST fail with ConflictError
    db_session.expire_all()
    refreshed_exec = await db_session.get(ResearchExecution, exec_id)
    owner_u = await db_session.get(User, owner_id)
    assert refreshed_exec is not None and owner_u is not None
    with pytest.raises(ConflictError):
        await gov.resume_execution_safe(
            db_session,
            owner_u,
            execution_id=exec_id,
            approval_id=app_id,
        )

    # Verify comprehensive audit trail persisted cleanly
    events = (
        (
            await db_session.execute(
                select(AgentExecutionEvent).where(AgentExecutionEvent.execution_id == exec_id)
            )
        )
        .scalars()
        .all()
    )
    ev_types = {e.event_type for e in events}
    assert {
        EVENT_APPROVAL_REQUESTED,
        EVENT_EXECUTION_PAUSED,
        EVENT_APPROVAL_APPROVED,
        EVENT_EXECUTION_RESUMED,
        EVENT_RESUME_FAILURE,
    }.issubset(ev_types)


@pytest.mark.asyncio
async def test_scope_change_consequential_and_recommendation_rejection_redirects_safely(
    db_session: AsyncSession,
) -> None:
    """Verify scope_change narrow redirect + consequential_action/recommendation gate rejection."""
    seeded = await _seed_governance_org(db_session, tag="redir")
    org_id = seeded["org_id"]
    owner_id = seeded["owner_id"]
    reviewer_id = seeded["reviewer_id"]
    settings = get_settings()
    provider = _GateScriptedProvider()
    svc = AutonomousResearchService(
        settings=settings,
        session_factory=get_session_factory(),
        job_manager=JobManager(settings=settings, session_factory=get_session_factory()),
        model_provider=provider,
    )
    gov = ApprovalGovernanceService(settings=settings, session_factory=get_session_factory())

    # Part A: scope_change rejection safely redirects back to baseline narrow scope
    proj, obj = await svc.create_project_and_objective(
        db_session,
        organization_id=org_id,
        created_by_id=owner_id,
        name="Scope Change Campaign",
        slug=f"scope-{uuid4().hex[:6]}",
        objective_title="US Pricing Check",
        objective_text="Analyze product pricing and recommend strategy in US",
        target_countries=["US"],
        research_depth=ResearchDepth.STANDARD,
    )
    proj_id, obj_id, obj_text = proj.id, obj.id, obj.objective_text
    ex_scope = await svc.create_execution(
        db_session,
        organization_id=org_id,
        created_by_id=owner_id,
        objective_text=obj_text,
        autonomous_project_id=proj_id,
        objective_id=obj_id,
        target_countries=["US"],
    )
    ex_scope_id = ex_scope.id
    res_1 = await svc.execute_run(
        ex_scope_id,
        extra_state={
            "require_scope_change_approval": True,
            "proposed_scope_changes": {"target_countries": ["US", "DE", "GB"]},
            "require_recommendation_approval": True,
        },
    )
    assert res_1["interrupted"] is True

    scope_app = (
        await db_session.execute(
            select(ResearchApproval).where(ResearchApproval.execution_id == ex_scope_id)
        )
    ).scalar_one()
    scope_app_id = scope_app.id
    assert scope_app.approval_type == ApprovalType.SCOPE_CHANGE.value

    reviewer_u = await db_session.get(User, reviewer_id)
    assert reviewer_u is not None
    await gov.decide_approval(
        db_session,
        reviewer_u,
        approval_id=scope_app_id,
        decision=ApprovalStatus.REJECTED,
        reason="Keep scope restricted to US only.",
        auto_resume=False,
    )
    # Manually simulate resume passing through safe-redirect to downstream action/rec gate
    res_2 = await svc.execute_run(ex_scope_id)
    # Now hits second gate: strategic_recommendation!
    assert res_2["interrupted"] is True
    all_apps = (
        (
            await db_session.execute(
                select(ResearchApproval)
                .where(ResearchApproval.execution_id == ex_scope_id)
                .order_by(ResearchApproval.created_at.asc())
            )
        )
        .scalars()
        .all()
    )
    assert len(all_apps) == 2
    rec_app = all_apps[1]
    rec_app_id = rec_app.id
    assert rec_app.approval_type == ApprovalType.STRATEGIC_RECOMMENDATION.value

    # Gate 1 approval cannot be replayed at Gate 2
    db_session.expire_all()
    ex_loaded = await db_session.get(ResearchExecution, ex_scope_id)
    assert ex_loaded is not None
    with pytest.raises(ConflictError):
        await gov.verify_approval_for_resume(
            db_session,
            execution=ex_loaded,
            gate_node="action_approval_gate",
            approval_id_hint=scope_app_id,
        )

    # Reject strategic_recommendation -> completes read-only synthesis without applying actions!
    reviewer_u = await db_session.get(User, reviewer_id)
    assert reviewer_u is not None
    await gov.decide_approval(
        db_session,
        reviewer_u,
        approval_id=rec_app_id,
        decision=ApprovalStatus.REJECTED,
        reason="Hold commercial change this quarter.",
        auto_resume=False,
    )
    res_3 = await svc.execute_run(ex_scope_id)
    assert res_3["final_status"] == ResearchExecutionStatus.COMPLETED.value
    assert res_3["target_countries"] == ["US"]
    assert res_3["plan_gate_outcome"] == "redirect_narrow_scope"
    assert res_3["action_gate_outcome"] == "rejected"

    db_session.expire_all()
    recs = (
        (
            await db_session.execute(
                select(ResearchRecommendation).where(
                    ResearchRecommendation.execution_id == ex_scope_id
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(recs) >= 1
    assert all(r.approval_status == RecommendationApprovalStatus.REJECTED.value for r in recs)
    assert all(r.applied_at is None for r in recs)

    # Part B: budget_exceeded rejection terminates pre-domain execution cleanly
    ex_bdg = await svc.create_execution(
        db_session,
        organization_id=org_id,
        created_by_id=owner_id,
        objective_text="Check current pricing in US",
        autonomous_project_id=proj_id,
        objective_id=obj_id,
    )
    ex_bdg_id = ex_bdg.id
    b1 = await svc.execute_run(ex_bdg_id, extra_state={"require_budget_approval": True})
    assert b1["interrupted"] is True
    bdg_app = (
        await db_session.execute(
            select(ResearchApproval).where(ResearchApproval.execution_id == ex_bdg_id)
        )
    ).scalar_one()
    bdg_app_id = bdg_app.id
    assert bdg_app.approval_type == ApprovalType.BUDGET_EXCEEDED.value
    reviewer_u = await db_session.get(User, reviewer_id)
    assert reviewer_u is not None
    await gov.decide_approval(
        db_session,
        reviewer_u,
        approval_id=bdg_app_id,
        decision=ApprovalStatus.REJECTED,
        reason="Budget denied.",
        auto_resume=False,
    )
    db_session.expire_all()
    bdg_exec_done = await db_session.get(ResearchExecution, ex_bdg_id)
    assert bdg_exec_done is not None
    assert bdg_exec_done.status == ResearchExecutionStatus.CANCELLED.value


@pytest.mark.asyncio
async def test_expiration_cancellation_secret_redaction_and_stale_plan_rejection(
    db_session: AsyncSession,
) -> None:
    """Verify TTL expiry, execution cancel cascading approvals, secret redaction, & stale hash."""
    seeded = await _seed_governance_org(db_session, tag="exp")
    org_id = seeded["org_id"]
    owner_id = seeded["owner_id"]
    reviewer_id = seeded["reviewer_id"]
    prod_id = seeded["prod_id"]
    other_prod_id = seeded["other_prod_id"]
    settings = get_settings()
    provider = _GateScriptedProvider()
    svc = AutonomousResearchService(
        settings=settings,
        session_factory=get_session_factory(),
        job_manager=JobManager(settings=settings, session_factory=get_session_factory()),
        model_provider=provider,
    )
    gov = ApprovalGovernanceService(settings=settings, session_factory=get_session_factory())

    # 1. Secret redaction + cross-tenant evidence rejection
    proj, obj = await svc.create_project_and_objective(
        db_session,
        organization_id=org_id,
        created_by_id=owner_id,
        name="Security Campaign",
        slug=f"sec-{uuid4().hex[:6]}",
        objective_title="Price Check",
        objective_text="Check current pricing in US",
    )
    proj_id, obj_id, obj_text = proj.id, obj.id, obj.objective_text
    ex_sec = await svc.create_execution(
        db_session,
        organization_id=org_id,
        created_by_id=owner_id,
        objective_text=obj_text,
        autonomous_project_id=proj_id,
        objective_id=obj_id,
    )
    ex_sec_id = ex_sec.id
    with pytest.raises(AuthorizationError):
        await gov.create_approval_request(
            db_session,
            organization_id=org_id,
            autonomous_project_id=proj_id,
            execution_id=ex_sec_id,
            approval_type=ApprovalType.CONSEQUENTIAL_ACTION,
            subject_type="consequential_action_batch",
            subject_id=ex_sec_id,
            summary="Should fail on cross-org product evidence",
            evidence_refs=[{"product_id": str(other_prod_id)}],
        )

    sec_app, _ = await gov.create_approval_request(
        db_session,
        organization_id=org_id,
        autonomous_project_id=proj_id,
        execution_id=ex_sec_id,
        approval_type=ApprovalType.CONSEQUENTIAL_ACTION,
        subject_type="consequential_action_batch",
        subject_id=ex_sec_id,
        summary="Update monitor with api_key=sk-proj-secret1234567890abcd",
        details={
            "api_key": "raw-secret-value",
            "connector_credentials": {"password": "hunter2"},
            "nested": {"token": "AIzaSySecretTokenValue12345"},
            "safe_field": "kept",
        },
        evidence_refs=[{"product_id": str(prod_id)}],
        expires_at=datetime.now(UTC) + timedelta(minutes=30),
    )
    sec_app_id = sec_app.id
    await db_session.commit()
    assert "sk-proj-secret1234567890abcd" not in sec_app.summary
    assert sec_app.details_json["api_key"] == "[REDACTED]"
    assert sec_app.details_json["connector_credentials"] == "[REDACTED]"
    assert sec_app.details_json["nested"]["token"] == "[REDACTED]"
    assert sec_app.details_json["safe_field"] == "kept"

    # 2. Parent execution cancellation cancels attached pending approval + records audit events
    owner_u = await db_session.get(User, owner_id)
    assert owner_u is not None
    await gov.cancel_execution(db_session, owner_u, execution_id=ex_sec_id, reason="Operator abort")
    db_session.expire_all()
    c_app = await db_session.get(ResearchApproval, sec_app_id)
    c_exec = await db_session.get(ResearchExecution, ex_sec_id)
    assert c_app is not None and c_app.status == ApprovalStatus.CANCELLED.value
    assert c_exec is not None and c_exec.status == ResearchExecutionStatus.CANCELLED.value

    # Cancelled approval cannot be approved or resumed
    reviewer_u = await db_session.get(User, reviewer_id)
    assert reviewer_u is not None
    with pytest.raises(ConflictError):
        await gov.decide_approval(
            db_session,
            reviewer_u,
            approval_id=sec_app_id,
            decision=ApprovalStatus.APPROVED,
            auto_resume=False,
        )

    # 3. Expiration sweep transitions overdue approval -> EXPIRED and execution -> CANCELLED
    ex_exp = await svc.create_execution(
        db_session,
        organization_id=org_id,
        created_by_id=owner_id,
        objective_text="Check current pricing in US",
        autonomous_project_id=proj_id,
        objective_id=obj_id,
    )
    ex_exp_id = ex_exp.id
    r_exp = await svc.execute_run(ex_exp_id, extra_state={"require_plan_approval": True})
    assert r_exp["interrupted"] is True
    exp_app = (
        await db_session.execute(
            select(ResearchApproval).where(ResearchApproval.execution_id == ex_exp_id)
        )
    ).scalar_one()
    exp_app_id = exp_app.id
    # Move expiry into past deterministically cleanly
    exp_app.expires_at = datetime.now(UTC) - timedelta(seconds=5)
    await db_session.commit()

    # Running sweep idempotently twice must work safely
    tick1 = await gov.expire_stale_for_organizations(db_session, organization_ids=[org_id])
    await db_session.commit()
    tick2 = await gov.expire_stale_for_organizations(db_session, organization_ids=[org_id])
    await db_session.commit()
    assert tick1["expired"] == 1 and tick1["reconciled"] == 1
    assert tick2["expired"] == 0 and tick2["reconciled"] == 0

    db_session.expire_all()
    exp_exec_after = await db_session.get(ResearchExecution, ex_exp_id)
    owner_u = await db_session.get(User, owner_id)
    assert exp_exec_after is not None and owner_u is not None
    assert exp_exec_after.status == ResearchExecutionStatus.CANCELLED.value
    with pytest.raises(ConflictError):
        await gov.resume_execution_safe(
            db_session, owner_u, execution_id=ex_exp_id, approval_id=exp_app_id
        )

    # 4. Stale plan_hash detection blocks resume
    ex_stale = await svc.create_execution(
        db_session,
        organization_id=org_id,
        created_by_id=owner_id,
        objective_text="Check current pricing in US",
        autonomous_project_id=proj_id,
        objective_id=obj_id,
    )
    ex_stale_id = ex_stale.id
    await svc.execute_run(ex_stale_id, extra_state={"require_plan_approval": True})
    stale_app = (
        await db_session.execute(
            select(ResearchApproval).where(ResearchApproval.execution_id == ex_stale_id)
        )
    ).scalar_one()
    stale_app_id = stale_app.id
    reviewer_u = await db_session.get(User, reviewer_id)
    assert reviewer_u is not None
    await gov.decide_approval(
        db_session,
        reviewer_u,
        approval_id=stale_app_id,
        decision=ApprovalStatus.APPROVED,
        auto_resume=False,
    )
    stale_exec = await db_session.get(ResearchExecution, ex_stale_id)
    assert stale_exec is not None and stale_exec.execution_plan_id is not None
    stale_plan = await db_session.get(ResearchExecutionPlan, stale_exec.execution_plan_id)
    assert stale_plan is not None
    stale_plan.plan_hash = "modified-superseded-plan-hash-value"
    await db_session.commit()
    owner_u = await db_session.get(User, owner_id)
    assert owner_u is not None
    with pytest.raises(ConflictError, match="Stale approval"):
        await gov.resume_execution_safe(
            db_session, owner_u, execution_id=ex_stale_id, approval_id=stale_app_id
        )

    # Verify EVENT_APPROVAL_EXPIRED, EVENT_APPROVAL_CANCELLED, EVENT_EXECUTION_CANCELLED emitted
    exp_events = (
        (
            await db_session.execute(
                select(AgentExecutionEvent).where(AgentExecutionEvent.execution_id == ex_exp_id)
            )
        )
        .scalars()
        .all()
    )
    assert EVENT_APPROVAL_EXPIRED in {e.event_type for e in exp_events}
    assert EVENT_EXECUTION_CANCELLED in {e.event_type for e in exp_events}
    c_events = (
        (
            await db_session.execute(
                select(AgentExecutionEvent).where(AgentExecutionEvent.execution_id == ex_sec_id)
            )
        )
        .scalars()
        .all()
    )
    assert EVENT_APPROVAL_CANCELLED in {e.event_type for e in c_events}
    # Part C: consequential_action gate APPROVED -> resumes action_approval_gate cleanly
    ex_act = await svc.create_execution(
        db_session,
        organization_id=org_id,
        created_by_id=owner_id,
        objective_text="Check current pricing in US",
        autonomous_project_id=proj_id,
        objective_id=obj_id,
        research_depth=ResearchDepth.QUICK,
    )
    ex_act_id = ex_act.id
    a1 = await svc.execute_run(
        ex_act_id,
        extra_state={
            "consequential_actions": [
                {"action": "enable_price_alert_rule", "threshold_pct": "10.0"}
            ]
        },
    )
    assert a1["interrupted"] is True
    act_app = (
        await db_session.execute(
            select(ResearchApproval).where(ResearchApproval.execution_id == ex_act_id)
        )
    ).scalar_one()
    act_app_id = act_app.id
    assert act_app.approval_type == ApprovalType.CONSEQUENTIAL_ACTION.value
    reviewer_u = await db_session.get(User, reviewer_id)
    assert reviewer_u is not None
    await gov.decide_approval(
        db_session,
        reviewer_u,
        approval_id=act_app_id,
        decision=ApprovalStatus.APPROVED,
        reason="Action gate verified and approved.",
        auto_resume=False,
    )
    a2 = await svc.execute_run(ex_act_id)
    assert a2["final_status"] == ResearchExecutionStatus.COMPLETED.value
    assert a2["action_gate_outcome"] == "approved"

    _ = Command  # import referenced clearly for resume contracts
