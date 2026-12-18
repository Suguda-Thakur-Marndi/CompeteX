"""Stage 3 database model, integrity constraint, approval concurrency, and Phase 3 reuse tests."""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
from app.core.config import get_settings
from app.core.exceptions import ConflictError
from app.core.security import hash_password
from app.database.session import get_session_factory
from app.models.agent_research import (
    AgentExecutionEvent,
    AgentRun,
    AgentRunStatus,
    ResearchExecution,
    ResearchExecutionStatus,
)
from app.models.autonomous_research import (
    ApprovalStatus,
    ApprovalType,
    AutonomousProjectStatus,
    AutonomousRecommendationPriority,
    AutonomousResearchProject,
    AutonomousResearchReport,
    EvidenceClassification,
    FindingCategory,
    PlanApprovalStatus,
    RecommendationApprovalStatus,
    ResearchApproval,
    ResearchEvidenceLink,
    ResearchExecutionPlan,
    ResearchFinding,
    ResearchObjective,
    ResearchRecommendation,
    apply_approval_transition,
    expire_stale_approvals,
)
from app.models.competitor import Competitor
from app.models.market import Market
from app.models.organization import Organization
from app.models.price_observation import PriceObservation
from app.models.product import DataQualityStatus, Product
from app.models.research_source import ResearchSource
from app.models.user import User
from sqlalchemy import delete, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine


async def _seed_org_and_user(
    session: AsyncSession,
    *,
    tag: str,
) -> tuple[User, Organization]:
    user = User(
        email=f"stage3_{tag}_{uuid4().hex[:6]}@competex.ai",
        full_name=f"Stage3 User {tag}",
        password_hash=hash_password("StrongPassword123!"),
    )
    session.add(user)
    await session.flush()
    org = Organization(
        name=f"Stage3 Org {tag} {uuid4().hex[:4]}",
        slug=f"stage3-org-{tag}-{uuid4().hex[:6]}",
        owner_id=user.id,
    )
    session.add(org)
    await session.flush()
    return user, org


@pytest.mark.asyncio
async def test_phase10_all_models_and_metadata_registered(db_session: AsyncSession) -> None:
    tables_rows = (
        await db_session.execute(
            text("SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'")
        )
    ).all()
    table_names = {r[0] for r in tables_rows}
    expected_new = {
        "autonomous_research_projects",
        "research_objectives",
        "research_execution_plans",
        "research_findings",
        "research_evidence_links",
        "research_recommendations",
        "research_approvals",
        "autonomous_research_reports",
    }
    assert expected_new.issubset(table_names)

    # Verify JSONB storage on PostgreSQL
    col_types = (
        await db_session.execute(
            text(
                "SELECT table_name, column_name, data_type "
                "FROM information_schema.columns "
                "WHERE table_schema = 'public' "
                "AND ((table_name = 'research_executions' AND column_name = 'selected_agents') "
                "OR (table_name = 'research_approvals' AND column_name = 'decision_history'))"
            )
        )
    ).all()
    assert {(r[0], r[1], r[2]) for r in col_types} == {
        ("research_executions", "selected_agents", "jsonb"),
        ("research_approvals", "decision_history", "jsonb"),
    }


@pytest.mark.asyncio
async def test_phase10_cross_organization_references_rejected(db_session: AsyncSession) -> None:
    user_a, org_a = await _seed_org_and_user(db_session, tag="a")
    user_b, org_b = await _seed_org_and_user(db_session, tag="b")

    proj_a = AutonomousResearchProject(
        organization_id=org_a.id,
        created_by_id=user_a.id,
        name="Org A Intelligence",
        slug=f"proj-a-{uuid4().hex[:6]}",
        target_markets=["US"],
    )
    proj_b = AutonomousResearchProject(
        organization_id=org_b.id,
        created_by_id=user_b.id,
        name="Org B Intelligence",
        slug=f"proj-b-{uuid4().hex[:6]}",
        target_markets=["DE"],
    )
    db_session.add_all([proj_a, proj_b])
    await db_session.flush()

    obj_a = ResearchObjective(
        organization_id=org_a.id,
        autonomous_project_id=proj_a.id,
        created_by_id=user_a.id,
        title="Pricing review",
        objective_text="Compare US pricing gaps",
        target_countries=["US"],
    )
    db_session.add(obj_a)
    await db_session.commit()

    # 1. Cross-org ResearchObjective -> AutonomousResearchProject blocked by composite FK
    async with db_session.begin_nested():
        bad_obj = ResearchObjective(
            organization_id=org_a.id,
            autonomous_project_id=proj_b.id,
            title="Cross tenant objective",
            objective_text="Should fail FK",
        )
        db_session.add(bad_obj)
        with pytest.raises(IntegrityError):
            await db_session.flush()

    # 2. Cross-org ResearchExecution -> AutonomousResearchProject blocked by composite FK
    exec_b = ResearchExecution(
        organization_id=org_b.id,
        created_by_id=user_b.id,
        autonomous_project_id=proj_b.id,
        objective="Org B objective",
        langgraph_thread_id=f"thread-b-{uuid4().hex}",
        workflow_version="phase10_v1",
    )
    db_session.add(exec_b)
    await db_session.flush()

    async with db_session.begin_nested():
        bad_exec = ResearchExecution(
            organization_id=org_a.id,
            autonomous_project_id=proj_b.id,
            objective="Cross tenant execution",
            langgraph_thread_id=f"thread-bad-{uuid4().hex}",
            workflow_version="phase10_v1",
        )
        db_session.add(bad_exec)
        with pytest.raises(IntegrityError):
            await db_session.flush()

    # 3. Cross-org ResearchEvidenceLink -> Product blocked by Postgres trigger
    mkt = Market(
        code=f"U{uuid4().hex[:3].upper()}",
        name="US Test",
        country_code="US",
        currency_code="USD",
        region="NA",
        timezone="UTC",
    )
    src = ResearchSource(
        source_key=f"src_{uuid4().hex[:8]}",
        name="Permitted Feed",
        source_type="api",
        base_url="https://feed.example.com",
        supported_countries=["US"],
        is_active=True,
    )
    db_session.add_all([mkt, src])
    await db_session.flush()

    comp_b = Competitor(
        organization_id=org_b.id,
        market_id=mkt.id,
        name="Org B Brand",
        slug=f"comp-b-{uuid4().hex[:6]}",
        domain="b.example.com",
        website_url="https://b.example.com",
        source_key=src.source_key,
    )
    db_session.add(comp_b)
    await db_session.flush()

    prod_b = Product(
        organization_id=org_b.id,
        competitor_id=comp_b.id,
        market_id=mkt.id,
        source_id=src.id,
        external_id=f"ext-{uuid4().hex[:6]}",
        title="Org B SKU",
        product_url="https://b.example.com/p1",
        source_url="https://b.example.com/feed.json",
        collected_at=datetime.now(UTC),
    )
    db_session.add(prod_b)
    await db_session.flush()

    exec_a = ResearchExecution(
        organization_id=org_a.id,
        autonomous_project_id=proj_a.id,
        objective_id=obj_a.id,
        objective="Org A execution",
        langgraph_thread_id=f"thread-a-{uuid4().hex}",
        workflow_version="phase10_v1",
    )
    db_session.add(exec_a)
    await db_session.flush()

    finding_a = ResearchFinding(
        organization_id=org_a.id,
        execution_id=exec_a.id,
        agent_name="Pricing Intelligence Agent",
        finding_category=FindingCategory.PRICING.value,
        classification=EvidenceClassification.OBSERVED_FACT.value,
        title="Price snapshot",
        claim_text="Observed USD 49.00",
        dedup_fingerprint=f"fp-{uuid4().hex}",
    )
    db_session.add(finding_a)
    await db_session.flush()

    async with db_session.begin_nested():
        bad_link = ResearchEvidenceLink(
            organization_id=org_a.id,
            execution_id=exec_a.id,
            finding_id=finding_a.id,
            source_type="product_observation",
            product_id=prod_b.id,
            source_url="https://b.example.com/p1",
        )
        db_session.add(bad_link)
        with pytest.raises(IntegrityError):
            await db_session.flush()

    await db_session.commit()


@pytest.mark.asyncio
async def test_phase10_unique_constraints_evidence_integrity_and_safe_deletion(
    db_session: AsyncSession,
) -> None:
    user, org = await _seed_org_and_user(db_session, tag="uniq")
    _, other_org = await _seed_org_and_user(db_session, tag="other")

    shared_slug = f"shared-slug-{uuid4().hex[:6]}"
    proj_1 = AutonomousResearchProject(
        organization_id=org.id,
        created_by_id=user.id,
        name="Project One",
        slug=shared_slug,
    )
    proj_other = AutonomousResearchProject(
        organization_id=other_org.id,
        name="Other Org Same Slug",
        slug=shared_slug,
    )
    db_session.add_all([proj_1, proj_other])
    await db_session.flush()

    # Duplicate slug in SAME organization violates uq_auto_research_proj_org_slug
    async with db_session.begin_nested():
        db_session.add(
            AutonomousResearchProject(
                organization_id=org.id,
                name="Duplicate Slug",
                slug=shared_slug,
            )
        )
        with pytest.raises(IntegrityError):
            await db_session.flush()

    obj = ResearchObjective(
        organization_id=org.id,
        autonomous_project_id=proj_1.id,
        version=1,
        title="Obj v1",
        objective_text="Inspect pricing",
    )
    db_session.add(obj)
    await db_session.flush()

    plan = ResearchExecutionPlan(
        organization_id=org.id,
        autonomous_project_id=proj_1.id,
        objective_id=obj.id,
        version=1,
        interpreted_objective="Analyze pricing",
        selected_agents=["planner", "pricing", "evidence_qa", "synthesis"],
        plan_hash=uuid4().hex,
        approval_status=PlanApprovalStatus.APPROVED.value,
    )
    db_session.add(plan)
    await db_session.flush()

    # Duplicate plan version on same objective violates uq_research_exec_plans_obj_ver
    async with db_session.begin_nested():
        db_session.add(
            ResearchExecutionPlan(
                organization_id=org.id,
                autonomous_project_id=proj_1.id,
                objective_id=obj.id,
                version=1,
                interpreted_objective="Duplicate v1",
                plan_hash=uuid4().hex,
            )
        )
        with pytest.raises(IntegrityError):
            await db_session.flush()

    execution = ResearchExecution(
        organization_id=org.id,
        autonomous_project_id=proj_1.id,
        objective_id=obj.id,
        execution_plan_id=plan.id,
        objective="Execute pricing intelligence",
        langgraph_thread_id=f"p10-{uuid4().hex}",
        selected_agents=["planner", "pricing"],
        workflow_version="phase10_v1",
    )
    db_session.add(execution)
    await db_session.flush()

    # Invalid finding classification rejected by DB check constraint
    async with db_session.begin_nested():
        db_session.add(
            ResearchFinding(
                organization_id=org.id,
                execution_id=execution.id,
                agent_name="Agent 4",
                finding_category=FindingCategory.PRICING.value,
                classification="FABRICATED_CLAIM",
                title="Invalid taxonomy",
                claim_text="Bad",
                dedup_fingerprint=f"bad-{uuid4().hex}",
            )
        )
        with pytest.raises(IntegrityError):
            await db_session.flush()

    fp = f"dedup-{uuid4().hex}"
    finding = ResearchFinding(
        organization_id=org.id,
        execution_id=execution.id,
        agent_name="Pricing Intelligence Agent",
        finding_category=FindingCategory.PRICING.value,
        classification=EvidenceClassification.OBSERVED_FACT.value,
        title="Observed store price",
        claim_text="Price is 19.99 USD",
        confidence_score=Decimal("0.910"),
        dedup_fingerprint=fp,
    )
    db_session.add(finding)
    await db_session.flush()

    # Duplicate finding fingerprint in same execution violates uq_research_findings_exec_fp
    async with db_session.begin_nested():
        db_session.add(
            ResearchFinding(
                organization_id=org.id,
                execution_id=execution.id,
                agent_name="Pricing Intelligence Agent",
                finding_category=FindingCategory.PRICING.value,
                classification=EvidenceClassification.OBSERVED_FACT.value,
                title="Duplicate snapshot",
                claim_text="Price is 19.99 USD",
                dedup_fingerprint=fp,
            )
        )
        with pytest.raises(IntegrityError):
            await db_session.flush()

    # Ungrounded evidence link missing anchor fails CheckConstraint
    async with db_session.begin_nested():
        db_session.add(
            ResearchEvidenceLink(
                organization_id=org.id,
                execution_id=execution.id,
                finding_id=finding.id,
                source_type="api",
            )
        )
        with pytest.raises(IntegrityError):
            await db_session.flush()

    # Valid evidence link + recommendation + report
    mkt = Market(
        code=f"M{uuid4().hex[:3].upper()}",
        name="Market US",
        country_code="US",
        currency_code="USD",
        region="NA",
        timezone="UTC",
    )
    src = ResearchSource(
        source_key=f"src_{uuid4().hex[:8]}",
        name="Shopify Public",
        source_type="api",
        base_url="https://store.example.com",
        supported_countries=["US"],
        is_active=True,
    )
    db_session.add_all([mkt, src])
    await db_session.flush()

    comp = Competitor(
        organization_id=org.id,
        market_id=mkt.id,
        name="Peer Store",
        slug=f"peer-{uuid4().hex[:6]}",
        domain="store.example.com",
        website_url="https://store.example.com",
        source_key=src.source_key,
    )
    db_session.add(comp)
    await db_session.flush()

    prod = Product(
        organization_id=org.id,
        competitor_id=comp.id,
        market_id=mkt.id,
        source_id=src.id,
        external_id="sku-1",
        title="Travel Mug",
        product_url="https://store.example.com/mug",
        source_url="https://store.example.com/products.json",
        collected_at=datetime.now(UTC),
    )
    db_session.add(prod)
    await db_session.flush()

    px = PriceObservation(
        organization_id=org.id,
        product_id=prod.id,
        market_id=mkt.id,
        source_id=src.id,
        price_amount=Decimal("19.99"),
        currency_code="USD",
        is_discounted=False,
        data_quality_status=DataQualityStatus.VALID.value,
        source_url="https://store.example.com/products.json",
        observed_at=datetime.now(UTC),
    )
    db_session.add(px)
    await db_session.flush()

    ev_link = ResearchEvidenceLink(
        organization_id=org.id,
        execution_id=execution.id,
        finding_id=finding.id,
        source_id=src.id,
        connector_key=src.source_key,
        source_type="price_observation",
        source_url=px.source_url,
        product_id=prod.id,
        competitor_id=comp.id,
        price_observation_id=px.id,
        market_code="US",
        currency_code="USD",
        evidence_excerpt="Observed 19.99 USD in stock",
    )
    rec = ResearchRecommendation(
        organization_id=org.id,
        execution_id=execution.id,
        title="Maintain 19.99 USD parity",
        action_summary="Keep current price aligned with verified peer median.",
        rationale="Observed peer median equals 19.99 USD.",
        priority=AutonomousRecommendationPriority.MEDIUM.value,
        expected_tradeoffs=["Preserves margin without discounting"],
        risks=["Single-day observation sample"],
        assumptions_json={"target_margin": "unknown"},
        supporting_finding_ids=[str(finding.id)],
        confidence_score=Decimal("0.780"),
        approval_status=RecommendationApprovalStatus.PENDING.value,
    )
    report = AutonomousResearchReport(
        organization_id=org.id,
        autonomous_project_id=proj_1.id,
        execution_id=execution.id,
        title="Stage 3 Test Report",
        executive_summary="Grounded summary",
        methodology="4-class taxonomy + deterministic analytics",
        fact_count=1,
        calculated_count=0,
        assumption_count=0,
        interpretation_count=0,
        sections_json={"pricing": {"summary": "19.99 USD"}},
        limitations_json=["Single-day series"],
        confidence_breakdown={"overall": 0.78},
    )
    db_session.add_all([ev_link, rec, report])
    await db_session.commit()

    # Deleting project that has executions/reports MUST fail ON DELETE RESTRICT
    with pytest.raises(IntegrityError):
        async with db_session.begin_nested():
            await db_session.execute(
                delete(AutonomousResearchProject).where(AutonomousResearchProject.id == proj_1.id)
            )

    # Archival preserves project & historical records cleanly
    proj_1.status = AutonomousProjectStatus.ARCHIVED.value
    proj_1.archived_at = datetime.now(UTC)
    await db_session.commit()

    # Unexecuted draft project deletes cleanly and cascades unused objective
    draft = AutonomousResearchProject(
        organization_id=org.id,
        name="Draft Project",
        slug=f"draft-{uuid4().hex[:6]}",
    )
    db_session.add(draft)
    await db_session.flush()
    draft_obj = ResearchObjective(
        organization_id=org.id,
        autonomous_project_id=draft.id,
        title="Draft Obj",
        objective_text="Unused",
    )
    db_session.add(draft_obj)
    await db_session.commit()
    await db_session.delete(draft)
    await db_session.commit()
    assert (await db_session.get(ResearchObjective, draft_obj.id)) is None


@pytest.mark.asyncio
async def test_phase10_approval_lifecycle_and_concurrent_updates(
    db_session: AsyncSession,
) -> None:
    user, org = await _seed_org_and_user(db_session, tag="appr")
    proj = AutonomousResearchProject(
        organization_id=org.id,
        created_by_id=user.id,
        name="Approval Lifecycle Proj",
        slug=f"appr-proj-{uuid4().hex[:6]}",
    )
    db_session.add(proj)
    await db_session.flush()

    subj_id = uuid4()
    app_1 = ResearchApproval(
        organization_id=org.id,
        autonomous_project_id=proj.id,
        approval_type=ApprovalType.BUDGET_EXCEEDED.value,
        subject_type="research_execution_plan",
        subject_id=subj_id,
        requested_by_id=user.id,
        summary="Deep research exceeds auto-budget cap",
        details_json={"estimated_cost_usd": "12.50"},
        expires_at=datetime.now(UTC) + timedelta(hours=24),
    )
    db_session.add(app_1)
    await db_session.commit()

    # Duplicate active pending approval on identical subject rejected by partial unique index
    async with db_session.begin_nested():
        db_session.add(
            ResearchApproval(
                organization_id=org.id,
                autonomous_project_id=proj.id,
                approval_type=ApprovalType.BUDGET_EXCEEDED.value,
                subject_type="research_execution_plan",
                subject_id=subj_id,
                requested_by_id=user.id,
                summary="Duplicate pending request",
                expires_at=datetime.now(UTC) + timedelta(hours=24),
            )
        )
        with pytest.raises(IntegrityError):
            await db_session.flush()

    # Concurrent update test across TWO independent sessions racing on app_1
    factory = get_session_factory()

    async def _race(decision: ApprovalStatus, reason: str) -> str:
        async with factory() as s:
            try:
                res = await apply_approval_transition(
                    s,
                    organization_id=org.id,
                    approval_id=app_1.id,
                    target_status=decision,
                    actor_user_id=user.id,
                    reason=reason,
                    expected_version=1,
                )
                await s.commit()
                return f"COMMITTED:{res.status}"
            except ConflictError as exc:
                await s.rollback()
                return f"CONFLICT:{exc.message}"

    outcomes = await asyncio.gather(
        _race(ApprovalStatus.APPROVED, "Approve budget"),
        _race(ApprovalStatus.REJECTED, "Reject budget"),
    )
    committed = [o for o in outcomes if o.startswith("COMMITTED:")]
    conflicts = [o for o in outcomes if o.startswith("CONFLICT:")]
    assert len(committed) == 1
    assert len(conflicts) == 1

    app_1_id = app_1.id
    org_id = org.id
    user_id = user.id
    proj_id = proj.id
    db_session.expire_all()
    persisted = await db_session.get(ResearchApproval, app_1_id)
    assert persisted is not None
    assert persisted.version == 2
    assert persisted.decided_by_id == user_id
    assert len(persisted.decision_history) == 1

    # Duplicate decision on finalized approval raises ConflictError without altering history
    with pytest.raises(ConflictError):
        await apply_approval_transition(
            db_session,
            organization_id=org_id,
            approval_id=app_1_id,
            target_status=ApprovalStatus.APPROVED,
            actor_user_id=user_id,
            reason="Late replay",
        )

    # New approval request for the same subject allowed once previous is non-pending + test expiry
    app_2 = ResearchApproval(
        organization_id=org_id,
        autonomous_project_id=proj_id,
        approval_type=ApprovalType.BUDGET_EXCEEDED.value,
        subject_type="research_execution_plan",
        subject_id=subj_id,
        requested_by_id=user_id,
        summary="Second request soon to expire",
        expires_at=datetime.now(UTC) - timedelta(minutes=5),
    )
    db_session.add(app_2)
    await db_session.flush()

    expired_rows = await expire_stale_approvals(db_session, organization_id=org_id)
    await db_session.commit()
    assert len(expired_rows) == 1
    assert expired_rows[0].status == ApprovalStatus.EXPIRED.value
    assert len(expired_rows[0].decision_history) == 1

    # Cancel lifecycle test
    app_3 = ResearchApproval(
        organization_id=org_id,
        autonomous_project_id=proj_id,
        approval_type=ApprovalType.CONSEQUENTIAL_ACTION.value,
        subject_type="research_recommendation",
        subject_id=uuid4(),
        requested_by_id=user_id,
        summary="Action to cancel",
        expires_at=datetime.now(UTC) + timedelta(hours=12),
    )
    db_session.add(app_3)
    await db_session.flush()
    cancelled = await apply_approval_transition(
        db_session,
        organization_id=org_id,
        approval_id=app_3.id,
        target_status=ApprovalStatus.CANCELLED,
        actor_user_id=user_id,
        reason="Execution cancelled by user",
    )
    await db_session.commit()
    assert cancelled.status == ApprovalStatus.CANCELLED.value


@pytest.mark.asyncio
async def test_phase10_nullable_execution_fields_and_phase3_preservation(
    db_session: AsyncSession,
) -> None:
    user, org = await _seed_org_and_user(db_session, tag="p3keep")

    # Classic Phase 3 ResearchExecution with zero Phase 10 fields still works cleanly
    p3_exec = ResearchExecution(
        organization_id=org.id,
        created_by_id=user.id,
        objective="Legacy Phase 3 execution",
        langgraph_thread_id=f"p3-{uuid4().hex}",
        status=ResearchExecutionStatus.COMPLETED.value,
    )
    db_session.add(p3_exec)
    await db_session.flush()

    # Reused agent_runs and agent_execution_events work for both Phase 3 and Phase 10
    run = AgentRun(
        organization_id=org.id,
        execution_id=p3_exec.id,
        agent_name="Research Planner Agent",
        node_name="planner",
        status=AgentRunStatus.COMPLETED.value,
        progress_percent=100,
    )
    db_session.add(run)
    await db_session.flush()
    ev = AgentExecutionEvent(
        organization_id=org.id,
        execution_id=p3_exec.id,
        agent_run_id=run.id,
        agent_name="Research Planner Agent",
        event_type="completed",
        message="Plan persisted",
    )
    db_session.add(ev)
    await db_session.commit()

    refreshed = (
        await db_session.execute(
            select(ResearchExecution).where(ResearchExecution.id == p3_exec.id)
        )
    ).scalar_one()
    assert refreshed.autonomous_project_id is None
    assert refreshed.objective_id is None
    assert refreshed.execution_plan_id is None
    assert refreshed.paused_at is None
    assert refreshed.pause_reason is None
    assert refreshed.workflow_version == "phase3_v1"
    assert refreshed.selected_agents == []


@pytest.mark.asyncio
async def test_phase10_alembic_upgrade_downgrade_upgrade_preserves_phase1_to_9_data() -> None:
    """Test reversible 0011 -> 0012 -> 0011 -> 0012 migration cycle on a dedicated DB."""
    backend_dir = Path(__file__).resolve().parents[1]
    base_url = make_url(get_settings().database_url)
    mig_db_name = f"competex_phase10_mig_{uuid4().hex[:8]}"
    admin_url = base_url.set(database="postgres").render_as_string(hide_password=False)
    mig_url = base_url.set(database=mig_db_name).render_as_string(hide_password=False)

    phase10_tables = (
        "autonomous_research_projects",
        "research_objectives",
        "research_execution_plans",
        "research_findings",
        "research_evidence_links",
        "research_recommendations",
        "research_approvals",
        "autonomous_research_reports",
    )

    def _run_alembic(*args: str) -> None:
        env = {**os.environ, "DATABASE_URL": mig_url}
        proc = subprocess.run(
            [sys.executable, "-m", "alembic", *args],
            cwd=str(backend_dir),
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, (
            f"alembic {' '.join(args)} failed (rc={proc.returncode}): {proc.stdout}\n{proc.stderr}"
        )

    admin_engine = create_async_engine(admin_url, isolation_level="AUTOCOMMIT")
    mig_engine = create_async_engine(mig_url)
    try:
        async with admin_engine.connect() as conn:
            await conn.execute(text(f'DROP DATABASE IF EXISTS "{mig_db_name}" WITH (FORCE)'))
            await conn.execute(text(f'CREATE DATABASE "{mig_db_name}"'))

        # 1. Start at Phase 9 head (20261217_0011) and seed historical Phase 1 & Phase 3 rows
        await asyncio.to_thread(_run_alembic, "upgrade", "20261217_0011")

        user_id = uuid4()
        org_id = uuid4()
        exec_id = uuid4()
        run_id = uuid4()
        ev_id = uuid4()
        async with mig_engine.begin() as conn:
            rev_0011 = (
                await conn.execute(text("SELECT version_num FROM alembic_version"))
            ).scalar()
            assert rev_0011 == "20261217_0011"
            await conn.execute(
                text(
                    "INSERT INTO users (id, email, full_name, password_hash, is_active) "
                    "VALUES (:id, :email, :name, :pw, true)"
                ),
                {
                    "id": user_id,
                    "email": f"hist_{uuid4().hex[:6]}@competex.ai",
                    "name": "Historical User",
                    "pw": "hashed",
                },
            )
            await conn.execute(
                text(
                    "INSERT INTO organizations (id, name, slug, owner_id) "
                    "VALUES (:id, :name, :slug, :owner_id)"
                ),
                {
                    "id": org_id,
                    "name": "Historical Org",
                    "slug": f"hist-org-{uuid4().hex[:6]}",
                    "owner_id": user_id,
                },
            )
            await conn.execute(
                text(
                    "INSERT INTO research_executions ("
                    "id, organization_id, created_by_id, objective, target_countries, "
                    "research_depth, target_urls, status, progress_percent, "
                    "langgraph_thread_id, checkpoint_ns, max_duration_seconds, "
                    "max_iterations, max_collection_tasks, max_retries, max_tokens, "
                    "iterations_used, collection_tasks_used, retries_used, prompt_tokens, "
                    "completion_tokens, total_tokens, verified_observations_count, "
                    "review_availability_status"
                    ") VALUES ("
                    ":id, :org_id, :uid, :obj, '[]'::json, 'standard', '[]'::json, "
                    "'completed', 100, :tid, '', 300, 12, 10, 2, 120000, "
                    "1, 0, 0, 10, 10, 20, 0, 'unavailable'"
                    ")"
                ),
                {
                    "id": exec_id,
                    "org_id": org_id,
                    "uid": user_id,
                    "obj": "Pre-Phase-10 Historical Execution",
                    "tid": f"hist-{uuid4().hex[:8]}",
                },
            )
            await conn.execute(
                text(
                    "INSERT INTO agent_runs ("
                    "id, organization_id, execution_id, agent_name, node_name, "
                    "attempt_number, status, progress_percent, prompt_tokens, "
                    "completion_tokens, total_tokens, input_summary, output_summary"
                    ") VALUES ("
                    ":id, :org_id, :exec_id, 'Planner', 'planner', 1, 'completed', "
                    "100, 5, 5, 10, '{}'::json, '{}'::json"
                    ")"
                ),
                {"id": run_id, "org_id": org_id, "exec_id": exec_id},
            )
            await conn.execute(
                text(
                    "INSERT INTO agent_execution_events ("
                    "id, organization_id, execution_id, agent_run_id, agent_name, "
                    "event_type, message"
                    ") VALUES (:id, :org_id, :exec_id, :run_id, 'Planner', 'completed', 'Done')"
                ),
                {"id": ev_id, "org_id": org_id, "exec_id": exec_id, "run_id": run_id},
            )

        # 2. Upgrade 0011 -> 0012 and verify schema, triggers, and preserved historical rows
        await asyncio.to_thread(_run_alembic, "upgrade", "20261217_0012")
        async with mig_engine.begin() as conn:
            rev_0012 = (
                await conn.execute(text("SELECT version_num FROM alembic_version"))
            ).scalar()
            assert rev_0012 == "20261217_0012"

            tbl_rows = (
                (
                    await conn.execute(
                        text(
                            "SELECT table_name FROM information_schema.tables "
                            "WHERE table_schema = 'public' AND table_name = ANY(:names)"
                        ),
                        {"names": list(phase10_tables)},
                    )
                )
                .scalars()
                .all()
            )
            assert set(tbl_rows) == set(phase10_tables)

            triggers = (
                (
                    await conn.execute(
                        text(
                            "SELECT tgname FROM pg_trigger "
                            "WHERE tgname IN "
                            "('trg_phase10_rec_external_org', 'trg_phase10_ev_external_org')"
                        )
                    )
                )
                .scalars()
                .all()
            )
            assert set(triggers) == {
                "trg_phase10_rec_external_org",
                "trg_phase10_ev_external_org",
            }

            hist_row = (
                (
                    await conn.execute(
                        text(
                            "SELECT status, workflow_version, autonomous_project_id "
                            "FROM research_executions WHERE id = :id"
                        ),
                        {"id": exec_id},
                    )
                )
                .mappings()
                .one()
            )
            assert hist_row["status"] == "completed"
            assert hist_row["workflow_version"] == "phase3_v1"
            assert hist_row["autonomous_project_id"] is None

            await conn.execute(
                text(
                    "INSERT INTO autonomous_research_projects (id, organization_id, name, slug) "
                    "VALUES (:id, :org_id, 'Temp Phase 10 Proj', :slug)"
                ),
                {"id": uuid4(), "org_id": org_id, "slug": f"tmp-{uuid4().hex[:6]}"},
            )

        # 3. Downgrade 0012 -> 0011 and verify Phase 10 objects removed while Phase 1-9 intact
        await asyncio.to_thread(_run_alembic, "downgrade", "20261217_0011")
        async with mig_engine.connect() as conn:
            rev_down = (
                await conn.execute(text("SELECT version_num FROM alembic_version"))
            ).scalar()
            assert rev_down == "20261217_0011"

            leftover_tbls = (
                (
                    await conn.execute(
                        text(
                            "SELECT table_name FROM information_schema.tables "
                            "WHERE table_schema = 'public' AND table_name = ANY(:names)"
                        ),
                        {"names": list(phase10_tables)},
                    )
                )
                .scalars()
                .all()
            )
            assert leftover_tbls == []

            leftover_cols = (
                (
                    await conn.execute(
                        text(
                            "SELECT column_name FROM information_schema.columns "
                            "WHERE table_name = 'research_executions' "
                            "AND column_name = 'autonomous_project_id'"
                        )
                    )
                )
                .scalars()
                .all()
            )
            assert leftover_cols == []

            hist_after_down = (
                (
                    await conn.execute(
                        text("SELECT objective, status FROM research_executions WHERE id = :id"),
                        {"id": exec_id},
                    )
                )
                .mappings()
                .one()
            )
            assert hist_after_down["objective"] == "Pre-Phase-10 Historical Execution"
            assert hist_after_down["status"] == "completed"

        # 4. Upgrade again 0011 -> head (0012 -> Phase 11 0013) and verify historical preservation
        await asyncio.to_thread(_run_alembic, "upgrade", "head")
        async with mig_engine.connect() as conn:
            rev_head = (
                await conn.execute(text("SELECT version_num FROM alembic_version"))
            ).scalar()
            assert rev_head == "20261219_0013"

            tbl_rows_again = (
                (
                    await conn.execute(
                        text(
                            "SELECT table_name FROM information_schema.tables "
                            "WHERE table_schema = 'public' AND table_name = ANY(:names)"
                        ),
                        {"names": list(phase10_tables)},
                    )
                )
                .scalars()
                .all()
            )
            assert set(tbl_rows_again) == set(phase10_tables)

            hist_final = (
                (
                    await conn.execute(
                        text(
                            "SELECT re.status, count(ar.id) AS run_cnt, count(ae.id) AS ev_cnt "
                            "FROM research_executions re "
                            "JOIN agent_runs ar ON ar.execution_id = re.id "
                            "JOIN agent_execution_events ae ON ae.execution_id = re.id "
                            "WHERE re.id = :id GROUP BY re.status"
                        ),
                        {"id": exec_id},
                    )
                )
                .mappings()
                .one()
            )
            assert hist_final["status"] == "completed"
            assert hist_final["run_cnt"] == 1
            assert hist_final["ev_cnt"] == 1
    finally:
        await mig_engine.dispose()
        async with admin_engine.connect() as conn:
            await conn.execute(text(f'DROP DATABASE IF EXISTS "{mig_db_name}" WITH (FORCE)'))
        await admin_engine.dispose()
