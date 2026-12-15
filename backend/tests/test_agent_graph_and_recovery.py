"""Tests for LangGraph workflows, parallel branches, retries, budgets, and checkpoint recovery."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import uuid4

import pytest
from app.agents.graph import build_research_graph, route_after_quality
from app.agents.llm.provider import BaseModelProvider, ModelCallUsage, StructuredModelResponse
from app.agents.nodes.base import AgentRuntime
from app.agents.schemas.competitor import (
    CompetitorClassificationItem,
    CompetitorDiscoveryLLMOutput,
)
from app.agents.schemas.insight import (
    MarketAnalysisOutput,
    MarketInsightCandidate,
    QualityAssuranceLLMOutput,
)
from app.agents.schemas.pricing import PricingIntelligenceLLMOutput
from app.agents.schemas.product import (
    ProductIntelligenceLLMOutput,
    ProductMatchingLLMOutput,
)
from app.agents.schemas.research_plan import PlannerLLMResponse
from app.agents.tools.context import AgentToolContext
from app.core.config import Settings
from app.core.security import hash_password
from app.database.session import get_session_factory
from app.jobs.manager import JobManager
from app.jobs.research_manager import ResearchExecutionManager
from app.models.agent_research import (
    AgentExecutionEvent,
    AgentRun,
    MarketInsight,
    ResearchExecution,
    ResearchExecutionStatus,
    ResearchPlanRecord,
)
from app.models.competitor import Competitor
from app.models.market import Market
from app.models.membership import OrganizationMembership, OrganizationRole
from app.models.organization import Organization
from app.models.price_observation import PriceObservation
from app.models.product import DataQualityStatus, Product
from app.models.research_source import ResearchSource
from app.models.user import User
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


class GraphScriptedProvider(BaseModelProvider):
    """Scripted provider tracking call order and supporting injected failures."""

    def __init__(
        self,
        responses: dict[type[BaseModel], list[BaseModel]],
        *,
        fail_on_node: str | None = None,
        tokens_per_call: int = 150,
    ) -> None:
        self.responses = responses
        self.fail_on_node = fail_on_node
        self.tokens_per_call = tokens_per_call
        self.invoked_nodes: list[str] = []
        self._counts: dict[type[BaseModel], int] = {}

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
        self.invoked_nodes.append(node_name)
        if self.fail_on_node == node_name:
            raise RuntimeError(f"Simulated crash in node '{node_name}'")

        seq = self.responses[schema]
        idx = self._counts.get(schema, 0)
        self._counts[schema] = idx + 1
        parsed = seq[min(idx, len(seq) - 1)]

        prompt_toks = self.tokens_per_call // 2
        comp_toks = self.tokens_per_call - prompt_toks
        return StructuredModelResponse(
            parsed=parsed,
            usage=ModelCallUsage(
                provider="gemini",
                model_name="gemini-2.5-flash",
                prompt_tokens=prompt_toks,
                completion_tokens=comp_toks,
                total_tokens=self.tokens_per_call,
                estimated_cost_usd=Decimal("0.000200"),
                latency_ms=10,
            ),
        )


def _default_responses(*, qa_retry_first: bool = False) -> dict[type[BaseModel], list[BaseModel]]:
    qa_seq: list[BaseModel] = []
    if qa_retry_first:
        qa_seq.append(
            QualityAssuranceLLMOutput(
                overall_status="needs_review",
                should_retry=True,
                retry_reason="Refresh incomplete product metadata",
                retry_focus=["specifications"],
                verified_summary="Initial pass requests bounded retry.",
                rejected_references=[],
            )
        )
    qa_seq.append(
        QualityAssuranceLLMOutput(
            overall_status="verified",
            should_retry=False,
            verified_summary="All collected evidence verified.",
            rejected_references=[],
        )
    )
    return {
        PlannerLLMResponse: [
            PlannerLLMResponse(
                interpreted_objective="Compare brand pricing across configured markets",
                product_category="Beverages",
                target_brand_or_product="NordicRoast",
                required_data_types=["competitors", "products", "pricing"],
                search_queries=["NordicRoast"],
                unsupported_requests=[],
                planning_notes="Plan using active sources.",
            )
        ],
        CompetitorDiscoveryLLMOutput: [
            CompetitorDiscoveryLLMOutput(
                assessments=[
                    CompetitorClassificationItem(
                        observed_name="NordicRoast Store",
                        competitor_type="store",
                        confidence_score=0.9,
                        categories=["Beverages"],
                        discovery_rationale="Observed in collected records.",
                        include_as_competitor=True,
                    )
                ],
                discovered_categories=["Beverages"],
                notes="Grounded competitor list.",
            )
        ],
        ProductIntelligenceLLMOutput: [
            ProductIntelligenceLLMOutput(
                summary="Catalog normalized cleanly.",
                key_specifications_found=["roast_level"],
                identifier_coverage_notes="GTIN available.",
                product_highlights=["NordicRoast Espresso"],
            )
        ],
        PricingIntelligenceLLMOutput: [
            PricingIntelligenceLLMOutput(
                summary="USD pricing captured natively.",
                regional_pricing_observations=["US: 18.50 USD"],
                price_change_notes=[],
                currency_notes="Preserved USD.",
            )
        ],
        ProductMatchingLLMOutput: [
            ProductMatchingLLMOutput(evaluations=[], matching_summary="Single primary SKU.")
        ],
        QualityAssuranceLLMOutput: qa_seq,
        MarketAnalysisOutput: [
            MarketAnalysisOutput(
                executive_summary="NordicRoast USD benchmark established.",
                insights=[
                    MarketInsightCandidate(
                        insight_type="pricing",
                        title="Native USD Espresso Benchmark",
                        summary="NordicRoast Espresso is listed at 18.50 USD.",
                        measured_facts=["Observed price 18.50 USD on open_food_facts."],
                        interpretations=["Entry specialty price point."],
                        confidence_score=0.85,
                        countries_covered=["US"],
                    )
                ],
                positioning_gaps=["No EU listing captured"],
                evidence_limitations=["Reviews unavailable from source"],
            )
        ],
    }


async def _seed_execution_with_catalog(
    session: AsyncSession,
    *,
    max_retries: int = 1,
    max_tokens: int = 50000,
    follow_up_interval_hours: int | None = None,
) -> ResearchExecution:
    user = User(
        email=f"graph-{uuid4().hex[:8]}@competex.test",
        full_name="Graph Tester",
        password_hash=hash_password("StrongPass123!"),
        is_active=True,
    )
    session.add(user)
    await session.flush()

    org = Organization(
        name=f"Graph Org {uuid4().hex[:6]}",
        slug=f"graph-{uuid4().hex[:8]}",
        owner_id=user.id,
    )
    session.add(org)
    await session.flush()

    session.add(
        OrganizationMembership(
            organization_id=org.id,
            user_id=user.id,
            role=OrganizationRole.OWNER,
        )
    )
    market = Market(
        code=f"US-{uuid4().hex[:4]}",
        name="United States",
        country_code="US",
        currency_code="USD",
        region="North America",
        is_active=True,
    )
    session.add(market)
    await session.flush()

    comp = Competitor(
        organization_id=org.id,
        market_id=market.id,
        name="NordicRoast Store",
        slug=f"nordicroast-{uuid4().hex[:6]}",
        domain="nordicroast.example.org",
        website_url="https://nordicroast.example.org",
    )
    source = ResearchSource(
        source_key=f"graph_src_{uuid4().hex[:6]}",
        name="Graph Source",
        source_type="api",
        base_url="https://prices.openfoodfacts.org",
        supported_countries=["US"],
        supported_methods=["api"],
        requires_proxy=False,
        is_active=True,
    )
    session.add_all([comp, source])
    await session.flush()

    prod = Product(
        organization_id=org.id,
        market_id=market.id,
        source_id=source.id,
        competitor_id=comp.id,
        external_id=f"nr-{uuid4().hex[:6]}",
        title="NordicRoast Espresso Beans 250g",
        brand="NordicRoast",
        gtin="7312345678901",
        category="Beverages",
        specifications={"roast_level": "medium"},
        product_url="https://nordicroast.example.org/p/espresso",
        source_url="https://prices.openfoodfacts.org/api/v1/prices/nr-1",
        data_quality_status=DataQualityStatus.VALID.value,
        collected_at=datetime.now(UTC),
    )
    session.add(prod)
    await session.flush()

    session.add(
        PriceObservation(
            organization_id=org.id,
            product_id=prod.id,
            market_id=market.id,
            source_id=source.id,
            price_amount=Decimal("18.50"),
            currency_code="USD",
            conversion_status="native",
            source_url=prod.source_url,
            observed_at=datetime.now(UTC),
        )
    )

    execution = ResearchExecution(
        id=uuid4(),
        organization_id=org.id,
        created_by_id=user.id,
        objective="Benchmark NordicRoast coffee pricing in US",
        category="Beverages",
        brand_or_product="NordicRoast",
        target_countries=["US"],
        research_depth="quick",
        target_urls=[],
        status=ResearchExecutionStatus.QUEUED.value,
        langgraph_thread_id=str(uuid4()),
        max_duration_seconds=180,
        max_iterations=16,
        max_collection_tasks=3,
        max_retries=max_retries,
        max_tokens=max_tokens,
        follow_up_interval_hours=follow_up_interval_hours,
    )
    session.add(execution)
    await session.commit()
    return execution


def test_conditional_routing_and_retry_bounds() -> None:
    assert (
        route_after_quality(
            {
                "qa_assessment": {"should_retry": True},
                "retry_tasks": [{"source_key": "open_food_facts"}],
                "retry_count": 1,
                "max_retries": 2,
                "iterations_used": 4,
                "max_iterations": 12,
                "collection_tasks_used": 1,
                "max_collection_tasks": 5,
            }
        )
        == "product"
    )
    # Retry count exceeding max_retries must stop loop and go to market
    assert (
        route_after_quality(
            {
                "qa_assessment": {"should_retry": True},
                "retry_tasks": [{"source_key": "open_food_facts"}],
                "retry_count": 3,
                "max_retries": 2,
                "iterations_used": 4,
                "max_iterations": 12,
                "collection_tasks_used": 1,
                "max_collection_tasks": 5,
            }
        )
        == "market"
    )


@pytest.mark.asyncio
async def test_full_langgraph_workflow_persists_plan_runs_insights_and_followup_schedule(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    execution = await _seed_execution_with_catalog(
        db_session,
        follow_up_interval_hours=24,
    )

    # Skip external network collection so the graph runs deterministically on seeded catalog
    async def _fake_collect(ctx, **kwargs):
        return {
            "job_id": None,
            "status": "succeeded",
            "evidence_records": [],
            "product_ids": [],
            "errors": [],
        }

    monkeypatch.setattr("app.agents.nodes.discovery.create_and_run_collection_job", _fake_collect)
    monkeypatch.setattr("app.agents.nodes.product.create_and_run_collection_job", _fake_collect)
    monkeypatch.setattr(
        "app.agents.tools.source_tools.list_available_sources",
        lambda ctx: asyncio.sleep(
            0,
            result=[
                {
                    "source_id": str(uuid4()),
                    "source_key": "open_food_facts",
                    "name": "Open Food Facts",
                    "source_type": "api",
                    "base_url": "https://prices.openfoodfacts.org",
                    "supported_countries": ["US", "IN"],
                    "supported_methods": ["api"],
                    "requires_proxy": False,
                    "permissions_notes": "Permitted public API",
                    "supports_reviews": False,
                }
            ],
        ),
    )

    session_factory = get_session_factory()
    settings = Settings(agent_worker_enabled=False, agent_checkpoint_enabled=True)
    provider = GraphScriptedProvider(_default_responses())
    manager = ResearchExecutionManager(
        settings=settings,
        session_factory=session_factory,
        job_manager=JobManager(settings=settings, session_factory=session_factory),
        model_provider=provider,
    )
    try:
        await manager.run_execution_now(execution.id)
    finally:
        await manager.stop_worker()

    async with session_factory() as check_session:
        refreshed = (
            await check_session.execute(
                select(ResearchExecution).where(ResearchExecution.id == execution.id)
            )
        ).scalar_one()
        assert refreshed.status == ResearchExecutionStatus.COMPLETED.value
        assert refreshed.progress_percent == 100
        assert refreshed.review_availability_status == "unavailable"
        assert refreshed.next_scheduled_at is not None

        plan = (
            await check_session.execute(
                select(ResearchPlanRecord).where(ResearchPlanRecord.execution_id == execution.id)
            )
        ).scalar_one_or_none()
        assert plan is not None

        runs = (
            (
                await check_session.execute(
                    select(AgentRun).where(AgentRun.execution_id == execution.id)
                )
            )
            .scalars()
            .all()
        )
        run_nodes = {r.node_name for r in runs}
        # All 8 agent nodes (pricing + reviews ran in parallel superstep)
        assert {
            "planner",
            "discovery",
            "product",
            "pricing",
            "reviews",
            "matching",
            "quality",
            "market",
        }.issubset(run_nodes)

        insights = (
            (
                await check_session.execute(
                    select(MarketInsight).where(MarketInsight.execution_id == execution.id)
                )
            )
            .scalars()
            .all()
        )
        assert len(insights) >= 1

        events = (
            (
                await check_session.execute(
                    select(AgentExecutionEvent).where(
                        AgentExecutionEvent.execution_id == execution.id
                    )
                )
            )
            .scalars()
            .all()
        )
        assert len(events) >= 5

        # Test due follow-up scheduler spawns child execution
        refreshed.next_scheduled_at = datetime.now(UTC) - timedelta(minutes=1)
        await check_session.commit()

    spawned = await manager.trigger_due_followups()
    assert spawned == 1


@pytest.mark.asyncio
async def test_postgres_checkpoint_persistence_and_interruption_recovery(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    execution = await _seed_execution_with_catalog(db_session)

    async def _noop_collect(ctx, **kwargs):
        return {
            "job_id": None,
            "status": "succeeded",
            "evidence_records": [],
            "product_ids": [],
            "errors": [],
        }

    monkeypatch.setattr("app.agents.nodes.discovery.create_and_run_collection_job", _noop_collect)
    monkeypatch.setattr("app.agents.nodes.product.create_and_run_collection_job", _noop_collect)

    session_factory = get_session_factory()
    settings = Settings(agent_worker_enabled=False, agent_checkpoint_enabled=True)
    job_manager = JobManager(settings=settings, session_factory=session_factory)

    # First run crashes deliberately at the 'market' node after saving PostgreSQL checkpoints!
    crashing_provider = GraphScriptedProvider(_default_responses(), fail_on_node="market")
    manager_run1 = ResearchExecutionManager(
        settings=settings,
        session_factory=session_factory,
        job_manager=job_manager,
        model_provider=crashing_provider,
    )
    try:
        await manager_run1.run_execution_now(execution.id)
    finally:
        await manager_run1.stop_worker()

    async with session_factory() as session1:
        failed_exec = (
            await session1.execute(
                select(ResearchExecution).where(ResearchExecution.id == execution.id)
            )
        ).scalar_one()
        assert failed_exec.status == ResearchExecutionStatus.FAILED.value
        assert "Simulated crash in node 'market'" in (failed_exec.error_summary or "")

        # Now request resume using a brand-new ResearchExecutionManager & provider
        healthy_provider = GraphScriptedProvider(_default_responses())
        manager_run2 = ResearchExecutionManager(
            settings=settings,
            session_factory=session_factory,
            job_manager=job_manager,
            model_provider=healthy_provider,
        )
        await manager_run2.resume_execution(session1, failed_exec)
        try:
            await manager_run2.run_execution_now(execution.id)
        finally:
            await manager_run2.stop_worker()

    # Checkpointed resume starts from 'market' WITHOUT re-invoking planner or discovery!
    assert "planner" not in healthy_provider.invoked_nodes
    assert "discovery" not in healthy_provider.invoked_nodes
    assert "market" in healthy_provider.invoked_nodes

    async with session_factory() as session2:
        recovered_exec = (
            await session2.execute(
                select(ResearchExecution).where(ResearchExecution.id == execution.id)
            )
        ).scalar_one()
        assert recovered_exec.status == ResearchExecutionStatus.COMPLETED.value
        assert recovered_exec.progress_percent == 100


@pytest.mark.asyncio
async def test_retry_loop_bounded_and_token_budget_enforced(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    execution = await _seed_execution_with_catalog(db_session, max_retries=1)

    async def _noop_collect(ctx, **kwargs):
        return {
            "job_id": None,
            "status": "succeeded",
            "evidence_records": [],
            "product_ids": [],
            "errors": [],
        }

    monkeypatch.setattr("app.agents.nodes.discovery.create_and_run_collection_job", _noop_collect)
    monkeypatch.setattr("app.agents.nodes.product.create_and_run_collection_job", _noop_collect)

    # First QA requests retry -> product -> pricing/reviews -> matching -> quality -> market
    session_factory = get_session_factory()
    settings = Settings(agent_worker_enabled=False, agent_checkpoint_enabled=False)
    job_manager = JobManager(settings=settings, session_factory=session_factory)
    provider = GraphScriptedProvider(_default_responses(qa_retry_first=True))

    manager = ResearchExecutionManager(
        settings=settings,
        session_factory=session_factory,
        job_manager=job_manager,
        model_provider=provider,
    )
    await manager.run_execution_now(execution.id)

    assert provider.invoked_nodes.count("quality") == 2
    assert provider.invoked_nodes.count("market") == 1

    # Also verify token budget stops execution cleanly (effective floor is 1000 tokens)
    budget_exec = await _seed_execution_with_catalog(db_session, max_tokens=1000)
    tight_provider = GraphScriptedProvider(_default_responses(), tokens_per_call=600)
    tight_manager = ResearchExecutionManager(
        settings=settings,
        session_factory=session_factory,
        job_manager=job_manager,
        model_provider=tight_provider,
    )
    await tight_manager.run_execution_now(budget_exec.id)

    async with session_factory() as s:
        res = (
            await s.execute(select(ResearchExecution).where(ResearchExecution.id == budget_exec.id))
        ).scalar_one()
        assert res.status == ResearchExecutionStatus.FAILED.value
        assert "max_tokens" in (res.error_summary or "")


@pytest.mark.asyncio
async def test_cancellation_stops_queued_execution_and_direct_graph_compile(
    db_session: AsyncSession,
) -> None:
    execution = await _seed_execution_with_catalog(db_session)
    session_factory = get_session_factory()
    settings = Settings(agent_worker_enabled=False, agent_checkpoint_enabled=False)
    job_manager = JobManager(settings=settings, session_factory=session_factory)
    manager = ResearchExecutionManager(
        settings=settings,
        session_factory=session_factory,
        job_manager=job_manager,
        model_provider=GraphScriptedProvider(_default_responses()),
    )

    async with session_factory() as s:
        row = (
            await s.execute(select(ResearchExecution).where(ResearchExecution.id == execution.id))
        ).scalar_one()
        cancelled = await manager.cancel_execution(s, row)
        assert cancelled.status == ResearchExecutionStatus.CANCELLED.value

    # Verify build_research_graph compiles cleanly with parallel pricing/reviews edges
    runtime = AgentRuntime(
        tool_ctx=AgentToolContext(
            organization_id=execution.organization_id,
            execution_id=execution.id,
            project_id=None,
            user_id=None,
            session_factory=session_factory,
            job_manager=job_manager,
            settings=settings,
        ),
        model_provider=GraphScriptedProvider(_default_responses()),
    )
    compiled = build_research_graph(lambda _: runtime)
    assert "pricing" in compiled.nodes
    assert "reviews" in compiled.nodes
