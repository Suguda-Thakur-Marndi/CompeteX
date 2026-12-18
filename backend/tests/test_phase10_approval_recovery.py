"""Stage 5 tests: worker restart PostgreSQL checkpoint recovery, expiry & Phase 3 compat."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from app.autonomous_research.approvals import ApprovalGovernanceService
from app.autonomous_research.service import AutonomousResearchService
from app.core.config import get_settings
from app.database.session import get_redis_client, get_session_factory
from app.jobs.manager import JobManager
from app.jobs.research_manager import ResearchExecutionManager
from app.models.agent_research import (
    AgentExecutionEvent,
    AgentRun,
    ResearchDepth,
    ResearchExecution,
    ResearchExecutionStatus,
)
from app.models.autonomous_research import ApprovalStatus, ResearchApproval
from app.models.user import User
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tests.test_phase10_approval_lifecycle import _GateScriptedProvider, _seed_governance_org


@pytest.mark.asyncio
async def test_process_restart_postgres_checkpoint_recovery_after_approval(
    db_session: AsyncSession,
) -> None:
    """Pause at Postgres checkpoint, tear down manager, restart fresh manager & complete."""
    seeded = await _seed_governance_org(db_session, tag="restart")
    org_id = seeded["org_id"]
    owner_id = seeded["owner_id"]
    reviewer_id = seeded["reviewer_id"]
    settings = get_settings()
    provider_1 = _GateScriptedProvider()
    job_mgr = JobManager(settings=settings, session_factory=get_session_factory())

    # Process 1: Start worker instance 1 with durable PostgreSQL checkpointer
    mgr_1 = ResearchExecutionManager(
        settings=settings,
        session_factory=get_session_factory(),
        job_manager=job_mgr,
        redis_client=get_redis_client(),
        model_provider=provider_1,
    )
    cp_1 = await mgr_1.ensure_checkpointer()
    svc_1 = AutonomousResearchService(
        settings=settings,
        session_factory=get_session_factory(),
        job_manager=job_mgr,
        redis_client=get_redis_client(),
        model_provider=provider_1,
        checkpointer=cp_1,
    )
    proj, obj = await svc_1.create_project_and_objective(
        db_session,
        organization_id=org_id,
        created_by_id=owner_id,
        name="Restart Recovery Campaign",
        slug=f"rec-camp-{uuid4().hex[:6]}",
        objective_title="US Pricing Audit",
        objective_text="Analyze product pricing in US",
        research_depth=ResearchDepth.QUICK,
    )
    proj_id, obj_id, obj_text = proj.id, obj.id, obj.objective_text
    proj.require_plan_approval = True
    await db_session.commit()

    exec_row = await svc_1.create_execution(
        db_session,
        organization_id=org_id,
        created_by_id=owner_id,
        objective_text=obj_text,
        autonomous_project_id=proj_id,
        objective_id=obj_id,
        research_depth=ResearchDepth.QUICK,
    )
    exec_id = exec_row.id

    await mgr_1.run_execution_now(exec_id)
    assert provider_1.calls.count("planner") == 1

    # Complete shutdown simulating container / process restart (all in-memory state discarded)
    await mgr_1.stop_worker()

    # Approve via API service while worker is offline, leaving execution QUEUED before restart
    gov = ApprovalGovernanceService(settings=settings, session_factory=get_session_factory())
    approval = (
        await db_session.execute(
            select(ResearchApproval).where(ResearchApproval.execution_id == exec_id)
        )
    ).scalar_one()
    app_id = approval.id
    reviewer_u = await db_session.get(User, reviewer_id)
    assert reviewer_u is not None
    await gov.decide_approval(
        db_session,
        reviewer_u,
        approval_id=app_id,
        decision=ApprovalStatus.APPROVED,
        reason="Approved offline across restart",
        auto_resume=False,
    )
    # Mark QUEUED as if crash occurred immediately after approval before worker consumed queue
    db_session.expire_all()
    ex_mid = await db_session.get(ResearchExecution, exec_id)
    assert ex_mid is not None
    assert ex_mid.status == ResearchExecutionStatus.AWAITING_APPROVAL.value

    # Process 2: Brand new ResearchExecutionManager recovers approved run & finishes!
    provider_2 = _GateScriptedProvider()
    mgr_2 = ResearchExecutionManager(
        settings=settings,
        session_factory=get_session_factory(),
        job_manager=job_mgr,
        redis_client=get_redis_client(),
        model_provider=provider_2,
    )
    await mgr_2.ensure_checkpointer()
    # Startup tick reconciles approved execution into QUEUED for recovery pick-up
    tick_res = await mgr_2.expire_and_recover_approvals()
    assert tick_res["requeued"] == 1
    recovered = await mgr_2.recover_unfinished_executions()
    assert recovered >= 1

    await mgr_2.run_execution_now(exec_id)
    # Planner did NOT execute in Process 2 because checkpoint resumed from plan_approval_gate!
    assert provider_2.calls.count("planner") == 0
    assert "synthesis" in provider_2.calls

    db_session.expire_all()
    finished = await db_session.get(ResearchExecution, exec_id)
    assert finished is not None
    assert finished.status == ResearchExecutionStatus.COMPLETED.value

    planner_runs = (
        (
            await db_session.execute(
                select(AgentRun).where(
                    AgentRun.execution_id == exec_id,
                    AgentRun.node_name == "planner",
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(planner_runs) == 1
    await mgr_2.stop_worker()


@pytest.mark.asyncio
async def test_restart_expires_overdue_approval_and_prevents_stuck_execution(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Confirm startup expires overdue approvals, unstucks runs, and handles resume failure."""
    seeded = await _seed_governance_org(db_session, tag="stuck")
    org_id = seeded["org_id"]
    owner_id = seeded["owner_id"]
    reviewer_id = seeded["reviewer_id"]
    settings = get_settings()
    provider = _GateScriptedProvider()
    job_mgr = JobManager(settings=settings, session_factory=get_session_factory())
    mgr = ResearchExecutionManager(
        settings=settings,
        session_factory=get_session_factory(),
        job_manager=job_mgr,
        redis_client=get_redis_client(),
        model_provider=provider,
    )
    cp = await mgr.ensure_checkpointer()
    svc = AutonomousResearchService(
        settings=settings,
        session_factory=get_session_factory(),
        job_manager=job_mgr,
        redis_client=get_redis_client(),
        model_provider=provider,
        checkpointer=cp,
    )
    proj, obj = await svc.create_project_and_objective(
        db_session,
        organization_id=org_id,
        created_by_id=owner_id,
        name="Expiry Recovery",
        slug=f"exp-rec-{uuid4().hex[:6]}",
        objective_title="US Price",
        objective_text="Check current pricing in US",
        research_depth=ResearchDepth.QUICK,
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
    await mgr.run_execution_now(exec_id)

    app = (
        await db_session.execute(
            select(ResearchApproval).where(ResearchApproval.execution_id == exec_id)
        )
    ).scalar_one()
    app.expires_at = datetime.now(UTC) - timedelta(seconds=10)
    await db_session.commit()
    await mgr.stop_worker()

    # Restart manager -> expiration sweep transitions approval EXPIRED and execution CANCELLED
    mgr_restarted = ResearchExecutionManager(
        settings=settings,
        session_factory=get_session_factory(),
        job_manager=job_mgr,
        redis_client=get_redis_client(),
        model_provider=provider,
    )
    await mgr_restarted.ensure_checkpointer()
    tick = await mgr_restarted.expire_and_recover_approvals()
    assert tick["expired"] == 1
    assert tick["reconciled"] == 1

    db_session.expire_all()
    ex_done = await db_session.get(ResearchExecution, exec_id)
    assert ex_done is not None
    assert ex_done.status == ResearchExecutionStatus.CANCELLED.value

    # Resume failure test: queue push throws error -> logs failure cleanly & recovers
    ex_rf = await svc.create_execution(
        db_session,
        organization_id=org_id,
        created_by_id=owner_id,
        objective_text="Check current pricing in US",
        autonomous_project_id=proj_id,
        objective_id=obj_id,
        research_depth=ResearchDepth.QUICK,
    )
    ex_rf_id = ex_rf.id
    await mgr_restarted.run_execution_now(ex_rf_id)
    rf_app = (
        await db_session.execute(
            select(ResearchApproval).where(ResearchApproval.execution_id == ex_rf_id)
        )
    ).scalar_one()
    rf_app_id = rf_app.id
    gov = ApprovalGovernanceService(
        settings=settings,
        session_factory=get_session_factory(),
        research_manager=mgr_restarted,
    )

    async def _broken_queue(eid):
        raise ConnectionError("Simulated Redis outage during resume enqueue")

    monkeypatch.setattr(mgr_restarted, "_push_to_queues", _broken_queue)
    reviewer_u = await db_session.get(User, reviewer_id)
    assert reviewer_u is not None
    await gov.decide_approval(
        db_session,
        reviewer_u,
        approval_id=rf_app_id,
        decision=ApprovalStatus.APPROVED,
        auto_resume=True,
    )

    rf_events = (
        (
            await db_session.execute(
                select(AgentExecutionEvent).where(AgentExecutionEvent.execution_id == ex_rf_id)
            )
        )
        .scalars()
        .all()
    )
    assert any(e.event_type == "resume_failure" for e in rf_events)

    db_session.expire_all()
    rf_failed = await db_session.get(ResearchExecution, ex_rf_id)
    assert rf_failed is not None
    assert rf_failed.status == ResearchExecutionStatus.FAILED.value

    # Recover safely once queue heals
    monkeypatch.undo()
    owner_u = await db_session.get(User, owner_id)
    assert owner_u is not None
    await gov.resume_execution_safe(
        db_session,
        owner_u,
        execution_id=ex_rf_id,
        approval_id=rf_app_id,
        reason="Retry after queue recovery",
    )
    await mgr_restarted.run_execution_now(ex_rf_id)
    db_session.expire_all()
    rf_recovered = await db_session.get(ResearchExecution, ex_rf_id)
    assert rf_recovered is not None
    assert rf_recovered.status == ResearchExecutionStatus.COMPLETED.value

    # Verify manager scheduler loop executes cleanly when started & stopped
    settings_copy: Any = settings.model_copy(update={"agent_worker_enabled": True})
    sched_mgr = ResearchExecutionManager(
        settings=settings_copy,
        session_factory=get_session_factory(),
        job_manager=job_mgr,
        redis_client=get_redis_client(),
        model_provider=provider,
    )
    await sched_mgr.start_worker()
    await sched_mgr.stop_worker()
    await mgr_restarted.stop_worker()
