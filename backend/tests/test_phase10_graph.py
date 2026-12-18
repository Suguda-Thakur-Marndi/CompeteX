"""Stage 4 conditional routing, parallel fan-out/join, & end-to-end graph tests."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import uuid4

import pytest
from app.agents.llm.provider import BaseModelProvider, ModelCallUsage, StructuredModelResponse
from app.autonomous_research.agent_registry import PHASE10_WORKFLOW_VERSION
from app.autonomous_research.planner import select_relevant_agents
from app.autonomous_research.service import AutonomousResearchService
from app.core.config import get_settings
from app.core.security import hash_password
from app.database.session import get_session_factory
from app.jobs.manager import JobManager
from app.models.agent_research import (
    AgentExecutionEvent,
    AgentRun,
    ResearchDepth,
    ResearchExecution,
    ResearchExecutionStatus,
)
from app.models.autonomous_research import (
    AutonomousResearchReport,
    ResearchEvidenceLink,
    ResearchExecutionPlan,
    ResearchFinding,
)
from app.models.competitor import Competitor
from app.models.market import Market
from app.models.organization import Organization
from app.models.price_observation import PriceObservation
from app.models.product import DataQualityStatus, Product
from app.models.research_source import ResearchSource
from app.models.user import User
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


class _GraphScriptedProvider(BaseModelProvider):
    """Minimal scripted provider for Stage 4 LangGraph execution tests."""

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
                interpreted_objective="Evaluate competitor pricing and positioning cleanly.",
                research_questions=["Which peer is priced lowest on comparable SKUs?"],
                additional_missing_inputs=[],
            )
        elif name == "DecisionFramingLLMOutput":
            parsed = schema(
                action_summary="Consider verified -8% simulation scenario after commercial review.",
                rationale="Grounded strictly in Phase 7 Decimal simulation output.",
                risks=["Unit cost unavailable."],
            )
        else:
            parsed = schema(
                executive_summary="Grounded synthesis over verified observations and simulations.",
                key_limitations=[],
            )
        return StructuredModelResponse(
            parsed=parsed,
            usage=ModelCallUsage(
                provider="gemini",
                model_name="gemini-2.5-flash",
                prompt_tokens=30,
                completion_tokens=15,
                total_tokens=45,
                estimated_cost_usd=Decimal("0.000100"),
                latency_ms=4,
            ),
        )


async def _seed_graph_org(session: AsyncSession, *, tag: str) -> dict[str, Any]:
    now = (datetime.now(UTC) - timedelta(days=1)).replace(
        hour=12, minute=0, second=0, microsecond=0
    )
    user = User(
        email=f"g4_{tag}_{uuid4().hex[:6]}@competex.ai",
        full_name=f"Graph User {tag}",
        password_hash=hash_password("StrongPassword123!"),
    )
    session.add(user)
    await session.flush()

    org = Organization(
        name=f"Graph Org {tag}",
        slug=f"g4-org-{tag}-{uuid4().hex[:6]}",
        owner_id=user.id,
    )
    session.add(org)
    await session.flush()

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
        source_key=f"graph_src_{tag}_{uuid4().hex[:4]}",
        name="Graph Source",
        source_type="api",
        base_url="https://graph.example.com",
        supported_countries=["US"],
        supported_methods=["api"],
        is_active=True,
    )
    session.add(src)
    await session.flush()

    comp = Competitor(
        organization_id=org.id,
        market_id=market.id,
        name="Graph Peer Retail",
        slug=f"gp-{tag}-{uuid4().hex[:5]}",
        domain="graphpeer.example.com",
        website_url="https://graphpeer.example.com",
        source_key=src.source_key,
    )
    session.add(comp)
    await session.flush()

    prod = Product(
        organization_id=org.id,
        competitor_id=comp.id,
        market_id=market.id,
        source_id=src.id,
        external_id=f"gp-sku-{uuid4().hex[:5]}",
        title="Studio Audio Mixer Pro",
        brand="AudioCo",
        gtin="0987654321098",
        category="audio",
        product_url="https://graphpeer.example.com/mixer",
        source_url="https://graphpeer.example.com/products.json",
        specifications={"channels": "8"},
        availability="in_stock",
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
            price_amount=Decimal("250.00"),
            currency_code="USD",
            is_discounted=False,
            availability="in_stock",
            data_quality_status=DataQualityStatus.VALID.value,
            source_url="https://graphpeer.example.com/products.json",
            observed_at=now,
        )
    )
    await session.commit()
    return {"user": user, "org": org, "prod": prod}


@pytest.mark.asyncio
async def test_conditional_agent_selection_routing() -> None:
    """Confirm objective-driven routing avoids unrelated agents cleanly."""
    pricing_only = select_relevant_agents(
        objective_text="Analyze current product pricing and discount levels in US",
        requested_agents=None,
        target_urls=None,
        research_depth="quick",
    )
    assert pricing_only == ["pricing_intelligence"]
    assert "customer_intelligence" not in pricing_only
    assert "product_intelligence" not in pricing_only

    product_focus = select_relevant_agents(
        objective_text="Compare product features, specifications, SKU variants and matches",
        requested_agents=None,
        target_urls=None,
        research_depth="standard",
    )
    assert "product_intelligence" in product_focus
    assert "customer_intelligence" not in product_focus

    strategic_combo = select_relevant_agents(
        objective_text="Evaluate market positioning, pricing strategy, and what-if simulation",
        requested_agents=None,
        target_urls=None,
        research_depth="standard",
    )
    assert {"pricing_intelligence", "market_intelligence", "strategic_decision"}.issubset(
        set(strategic_combo)
    )


@pytest.mark.asyncio
async def test_pricing_only_graph_skips_unselected_agents(db_session: AsyncSession) -> None:
    """Execute full LangGraph workflow for pricing-only objective & verify skipped branches."""
    seeded = await _seed_graph_org(db_session, tag="pxonly")
    settings = get_settings()
    service = AutonomousResearchService(
        settings=settings,
        session_factory=get_session_factory(),
        job_manager=JobManager(settings=settings, session_factory=get_session_factory()),
        model_provider=_GraphScriptedProvider(),
    )
    proj, obj = await service.create_project_and_objective(
        db_session,
        organization_id=seeded["org"].id,
        created_by_id=seeded["user"].id,
        name="Pricing Audit Campaign",
        slug=f"px-camp-{uuid4().hex[:6]}",
        objective_title="US Pricing Check",
        objective_text="Check current pricing and discount margins for audio equipment",
        target_countries=["US"],
        research_depth=ResearchDepth.QUICK,
    )
    execution = await service.create_execution(
        db_session,
        organization_id=seeded["org"].id,
        created_by_id=seeded["user"].id,
        objective_text=obj.objective_text,
        autonomous_project_id=proj.id,
        objective_id=obj.id,
        research_depth=ResearchDepth.QUICK,
    )

    final_state = await service.execute_run(execution.id)
    assert final_state["final_status"] == ResearchExecutionStatus.COMPLETED.value
    assert final_state["selected_agents"] == ["pricing_intelligence"]

    ran_nodes = set((final_state.get("node_statuses") or {}).keys())
    assert ran_nodes == {"planner", "pricing", "qa_gate_1", "synthesis"}

    exec_id = execution.id
    db_session.expire_all()
    persisted_exec = await db_session.get(ResearchExecution, exec_id)
    assert persisted_exec is not None
    assert persisted_exec.workflow_version == PHASE10_WORKFLOW_VERSION
    assert persisted_exec.execution_plan_id is not None

    plan_row = await db_session.get(ResearchExecutionPlan, persisted_exec.execution_plan_id)
    assert plan_row is not None
    assert plan_row.selected_agents == ["pricing_intelligence"]

    reports = (
        (
            await db_session.execute(
                select(AutonomousResearchReport).where(
                    AutonomousResearchReport.execution_id == exec_id
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(reports) == 1


@pytest.mark.asyncio
async def test_parallel_multi_agent_execution_concurrency_and_persistence(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Confirm parallel research agents overlap in time cleanly and persist all Stage 3 tables."""
    seeded = await _seed_graph_org(db_session, tag="parallel")
    settings = get_settings()
    service = AutonomousResearchService(
        settings=settings,
        session_factory=get_session_factory(),
        job_manager=JobManager(settings=settings, session_factory=get_session_factory()),
        model_provider=_GraphScriptedProvider(),
    )

    # Instrument parallel domain tools to prove genuine concurrent superstep execution
    active_counter = 0
    max_observed_parallel = 0

    orig_read_products = service.tool_registry._handlers["read_product_observations"]
    orig_pricing = service.tool_registry._handlers["analyze_pricing_and_fx"]
    orig_reviews = service.tool_registry._handlers["analyze_authorized_reviews"]
    orig_bench = service.tool_registry._handlers["compute_competitor_benchmarks"]

    def _wrap_probe(fn):
        async def _inner(runtime, **kwargs):
            nonlocal active_counter, max_observed_parallel
            active_counter += 1
            max_observed_parallel = max(max_observed_parallel, active_counter)
            await asyncio.sleep(0.08)
            try:
                return await fn(runtime, **kwargs)
            finally:
                active_counter -= 1

        return _inner

    monkeypatch.setitem(
        service.tool_registry._handlers,
        "read_product_observations",
        _wrap_probe(orig_read_products),
    )
    monkeypatch.setitem(
        service.tool_registry._handlers, "analyze_pricing_and_fx", _wrap_probe(orig_pricing)
    )
    monkeypatch.setitem(
        service.tool_registry._handlers, "analyze_authorized_reviews", _wrap_probe(orig_reviews)
    )
    monkeypatch.setitem(
        service.tool_registry._handlers, "compute_competitor_benchmarks", _wrap_probe(orig_bench)
    )

    proj, obj = await service.create_project_and_objective(
        db_session,
        organization_id=seeded["org"].id,
        created_by_id=seeded["user"].id,
        name="Parallel Intelligence Campaign",
        slug=f"par-camp-{uuid4().hex[:6]}",
        objective_title="Full Market & Decision Research",
        objective_text=(
            "Discover competitor stores, compare product features, review pricing, "
            "check customer reviews, evaluate market positioning, and simulate pricing strategy"
        ),
        target_countries=["US"],
        research_depth=ResearchDepth.STANDARD,
    )
    execution = await service.create_execution(
        db_session,
        organization_id=seeded["org"].id,
        created_by_id=seeded["user"].id,
        objective_text=obj.objective_text,
        autonomous_project_id=proj.id,
        objective_id=obj.id,
    )

    final_state = await service.execute_run(execution.id)
    assert max_observed_parallel >= 2
    assert final_state["final_status"] == ResearchExecutionStatus.COMPLETED.value

    ran_nodes = set((final_state.get("node_statuses") or {}).keys())
    assert {
        "planner",
        "discovery",
        "product",
        "pricing",
        "customer",
        "market",
        "qa_gate_1",
        "decision",
        "qa_gate_2",
        "synthesis",
    }.issubset(ran_nodes)

    exec_id = execution.id
    db_session.expire_all()
    agent_runs = (
        (await db_session.execute(select(AgentRun).where(AgentRun.execution_id == exec_id)))
        .scalars()
        .all()
    )
    events = (
        (
            await db_session.execute(
                select(AgentExecutionEvent).where(AgentExecutionEvent.execution_id == exec_id)
            )
        )
        .scalars()
        .all()
    )
    findings = (
        (
            await db_session.execute(
                select(ResearchFinding).where(ResearchFinding.execution_id == exec_id)
            )
        )
        .scalars()
        .all()
    )
    ev_links = (
        (
            await db_session.execute(
                select(ResearchEvidenceLink).where(ResearchEvidenceLink.execution_id == exec_id)
            )
        )
        .scalars()
        .all()
    )

    assert len(agent_runs) >= 9
    assert len(events) >= 18
    assert len(findings) >= 4
    assert len(ev_links) >= 4
