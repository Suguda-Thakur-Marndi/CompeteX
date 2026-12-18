"""Stage 4 tests: checkpoint recovery, retries, timeouts, cancel, budgets, & Phase 3."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import uuid4

import pytest
from app.agents.llm.provider import BaseModelProvider, ModelCallUsage, StructuredModelResponse
from app.autonomous_research.agent_registry import PHASE10_WORKFLOW_VERSION
from app.autonomous_research.checkpoint import extract_checkpoint_progress
from app.autonomous_research.execution_budget import (
    HARD_MAX_TOOL_CALLS,
    BudgetTracker,
    resolve_autonomous_budget,
)
from app.autonomous_research.service import AutonomousResearchService
from app.core.config import get_settings
from app.core.security import hash_password
from app.database.session import get_session_factory
from app.jobs.manager import JobManager
from app.jobs.research_manager import ResearchExecutionManager
from app.models.agent_research import (
    ResearchDepth,
    ResearchExecution,
    ResearchExecutionStatus,
)
from app.models.competitor import Competitor
from app.models.market import Market
from app.models.organization import Organization
from app.models.price_observation import PriceObservation
from app.models.product import DataQualityStatus, Product
from app.models.research_source import ResearchSource
from app.models.user import User
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession


class _RecoveryScriptedProvider(BaseModelProvider):
    """Scripted provider capable of crashing deterministically inside targeted node."""

    def __init__(self, *, fail_node: str | None = None) -> None:
        self.fail_node = fail_node
        self.call_history: list[str] = []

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
        self.call_history.append(node_name)
        if self.fail_node and node_name == self.fail_node:
            raise RuntimeError(f"Simulated worker crash inside node '{node_name}'")

        if schema.__name__ == "PlannerRefinementLLMOutput":
            parsed: BaseModel = schema(
                interpreted_objective="Pricing analysis",
                research_questions=["Current price?"],
                additional_missing_inputs=[],
            )
        else:
            parsed = schema(executive_summary="Recovered synthesis complete.", key_limitations=[])

        return StructuredModelResponse(
            parsed=parsed,
            usage=ModelCallUsage(
                provider="gemini",
                model_name="gemini-2.5-flash",
                prompt_tokens=100,
                completion_tokens=50,
                total_tokens=150,
                estimated_cost_usd=Decimal("0.000500"),
                latency_ms=5,
            ),
        )


async def _seed_recovery_org(session: AsyncSession, *, tag: str) -> dict[str, Any]:
    now = (datetime.now(UTC) - timedelta(days=1)).replace(
        hour=12, minute=0, second=0, microsecond=0
    )
    user = User(
        email=f"rec_{tag}_{uuid4().hex[:6]}@competex.ai",
        full_name=f"Recovery {tag}",
        password_hash=hash_password("StrongPassword123!"),
    )
    session.add(user)
    await session.flush()

    org = Organization(
        name=f"Recovery Org {tag}",
        slug=f"rec-org-{tag}-{uuid4().hex[:6]}",
        owner_id=user.id,
    )
    session.add(org)
    await session.flush()

    market = Market(
        code=f"R{uuid4().hex[:3]}",
        name="United States",
        country_code="US",
        currency_code="USD",
        region="North America",
        timezone="America/New_York",
    )
    session.add(market)
    await session.flush()

    src = ResearchSource(
        source_key=f"rec_src_{tag}_{uuid4().hex[:4]}",
        name="Recovery Source",
        source_type="api",
        base_url="https://rec.example.com",
        supported_countries=["US"],
        supported_methods=["api"],
        is_active=True,
    )
    session.add(src)
    await session.flush()

    comp = Competitor(
        organization_id=org.id,
        market_id=market.id,
        name="Recovery Retail",
        slug=f"rec-ret-{tag}-{uuid4().hex[:5]}",
        domain="recretail.example.com",
        website_url="https://recretail.example.com",
        source_key=src.source_key,
    )
    session.add(comp)
    await session.flush()

    prod = Product(
        organization_id=org.id,
        competitor_id=comp.id,
        market_id=market.id,
        source_id=src.id,
        external_id=f"rec-sku-{uuid4().hex[:5]}",
        title="Recovery Pro Headset",
        brand="RecBrand",
        category="audio",
        product_url="https://recretail.example.com/headset",
        source_url="https://recretail.example.com/products.json",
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
            price_amount=Decimal("120.00"),
            currency_code="USD",
            is_discounted=False,
            availability="in_stock",
            data_quality_status=DataQualityStatus.VALID.value,
            source_url="https://recretail.example.com/products.json",
            observed_at=now,
        )
    )
    await session.commit()
    return {"user": user, "org": org}


@pytest.mark.asyncio
async def test_checkpoint_persistence_and_interrupted_execution_recovery(
    db_session: AsyncSession,
) -> None:
    """Crash mid-graph during synthesis, resume via checkpoint, and confirm no duplicate planner."""
    seeded = await _seed_recovery_org(db_session, tag="ckpt")
    settings = get_settings()
    provider = _RecoveryScriptedProvider(fail_node="synthesis")
    service = AutonomousResearchService(
        settings=settings,
        session_factory=get_session_factory(),
        job_manager=JobManager(settings=settings, session_factory=get_session_factory()),
        model_provider=provider,
    )
    exec_row = await service.create_execution(
        db_session,
        organization_id=seeded["org"].id,
        created_by_id=seeded["user"].id,
        objective_text="Check current product pricing in US",
        research_depth=ResearchDepth.QUICK,
        idempotency_key=f"idem-{uuid4().hex[:6]}",
    )

    # Idempotency check returns exact same execution row
    dup_row = await service.create_execution(
        db_session,
        organization_id=seeded["org"].id,
        created_by_id=seeded["user"].id,
        objective_text="Check current product pricing in US",
        research_depth=ResearchDepth.QUICK,
        idempotency_key=exec_row.idempotency_key,
    )
    assert dup_row.id == exec_row.id

    # First run crashes strictly in synthesis with fallback_on_llm_error=False
    first = await service.execute_run(exec_row.id, fallback_on_llm_error=False)
    assert first["status"] == "failed"
    assert provider.call_history.count("planner") == 1

    progress = await extract_checkpoint_progress(service.checkpointer, exec_row.langgraph_thread_id)
    assert progress["has_checkpoint"] is True
    assert "research_planner" in progress["completed_agents"]
    assert "pricing_intelligence" in progress["completed_agents"]

    # Prepare resume and re-run from checkpoint: planner must NOT re-execute!
    exec_id = exec_row.id
    db_session.expire_all()
    persisted = await db_session.get(ResearchExecution, exec_id)
    assert persisted is not None
    assert persisted.status == ResearchExecutionStatus.FAILED.value
    provider.fail_node = None
    await service.prepare_resume(db_session, persisted)

    resumed = await service.execute_run(exec_id, fallback_on_llm_error=False)
    assert resumed["final_status"] == ResearchExecutionStatus.COMPLETED.value
    assert provider.call_history.count("planner") == 1
    assert provider.call_history.count("synthesis") >= 2


@pytest.mark.asyncio
async def test_budget_exhaustion_agent_timeout_retries_and_cancellation(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify strict ExecutionBudget caps, per-agent timeout, bounded retries, & cancellation."""
    seeded = await _seed_recovery_org(db_session, tag="limits")
    settings = get_settings()

    # Budget hard-cap prevents callers or agents from exceeding platform bounds
    budget = resolve_autonomous_budget(
        depth=ResearchDepth.QUICK,
        settings=settings,
        overrides={"max_tool_calls": 99999},
    )
    assert budget.max_tool_calls == HARD_MAX_TOOL_CALLS
    assert not hasattr(BudgetTracker(budget), "increase_budget")

    # 1. Token budget overrun -> clean terminal FAILED status
    token_exec_svc = AutonomousResearchService(
        settings=settings,
        session_factory=get_session_factory(),
        job_manager=JobManager(settings=settings, session_factory=get_session_factory()),
        model_provider=_RecoveryScriptedProvider(),
    )
    ex_tok = await token_exec_svc.create_execution(
        db_session,
        organization_id=seeded["org"].id,
        created_by_id=seeded["user"].id,
        objective_text="Analyze product pricing in US",
        budget_overrides={"max_tokens": 100},
    )
    tok_res = await token_exec_svc.execute_run(ex_tok.id, fallback_on_llm_error=False)
    assert tok_res["status"] == "failed"
    assert "max_tokens" in tok_res["error"]

    # 2. Slow domain node hits per_agent_timeout_seconds & triggers bounded retry
    timeout_svc = AutonomousResearchService(
        settings=settings,
        session_factory=get_session_factory(),
        job_manager=JobManager(settings=settings, session_factory=get_session_factory()),
        model_provider=_RecoveryScriptedProvider(),
    )
    pricing_calls = 0

    async def _slow_pricing(*args, **kwargs):
        nonlocal pricing_calls
        pricing_calls += 1
        await asyncio.sleep(1.2)
        return {}

    monkeypatch.setitem(
        timeout_svc.tool_registry._handlers, "analyze_pricing_and_fx", _slow_pricing
    )
    ex_to = await timeout_svc.create_execution(
        db_session,
        organization_id=seeded["org"].id,
        created_by_id=seeded["user"].id,
        objective_text="Analyze product pricing in US",
        budget_overrides={"per_agent_timeout_seconds": 0.5, "max_retries": 1},
    )
    to_res = await timeout_svc.execute_run(
        ex_to.id,
        budget_overrides={"per_agent_timeout_seconds": 0.5, "max_retries": 1},
    )
    assert pricing_calls == 2
    assert to_res["final_status"] == ResearchExecutionStatus.PARTIALLY_COMPLETED.value

    # 3. Mid-flight cancellation marks execution CANCELLED cleanly
    cancel_svc = AutonomousResearchService(
        settings=settings,
        session_factory=get_session_factory(),
        job_manager=JobManager(settings=settings, session_factory=get_session_factory()),
        model_provider=_RecoveryScriptedProvider(),
    )
    cancel_ev = asyncio.Event()
    cancel_ev.set()
    ex_c = await cancel_svc.create_execution(
        db_session,
        organization_id=seeded["org"].id,
        created_by_id=seeded["user"].id,
        objective_text="Analyze product pricing in US",
    )
    ex_c_id = ex_c.id
    c_res = await cancel_svc.execute_run(ex_c_id, cancel_event=cancel_ev)
    assert c_res["status"] == "cancelled"
    db_session.expire_all()
    c_persisted = await db_session.get(ResearchExecution, ex_c_id)
    assert c_persisted is not None
    assert c_persisted.status == ResearchExecutionStatus.CANCELLED.value


@pytest.mark.asyncio
async def test_research_manager_dispatches_phase10_preserving_phase3_compat(
    db_session: AsyncSession,
) -> None:
    """Confirm ResearchExecutionManager dispatches phase10_v1 cleanly via existing worker API."""
    seeded = await _seed_recovery_org(db_session, tag="mgr")
    settings = get_settings()
    manager = ResearchExecutionManager(
        settings=settings,
        session_factory=get_session_factory(),
        job_manager=JobManager(settings=settings, session_factory=get_session_factory()),
        model_provider=_RecoveryScriptedProvider(),
    )
    p10_svc = AutonomousResearchService(
        settings=settings,
        session_factory=get_session_factory(),
        job_manager=manager.job_manager,
        model_provider=manager.model_provider,
    )
    exec_row = await p10_svc.create_execution(
        db_session,
        organization_id=seeded["org"].id,
        created_by_id=seeded["user"].id,
        objective_text="Evaluate current US pricing trends",
        research_depth=ResearchDepth.QUICK,
    )
    assert exec_row.workflow_version == PHASE10_WORKFLOW_VERSION

    exec_id = exec_row.id
    await manager.run_execution_now(exec_id)
    db_session.expire_all()
    done = await db_session.get(ResearchExecution, exec_id)
    assert done is not None
    assert done.status == ResearchExecutionStatus.COMPLETED.value
    assert done.selected_agents == ["pricing_intelligence"]
    await manager.stop_worker()
