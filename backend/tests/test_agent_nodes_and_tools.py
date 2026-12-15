"""Unit and tool tests for all 8 Phase 3 autonomous research agents and guardrails."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import uuid4

import pytest
from app.agents.llm.provider import BaseModelProvider, ModelCallUsage, StructuredModelResponse
from app.agents.nodes.base import AgentRuntime
from app.agents.nodes.discovery import run_discovery_node
from app.agents.nodes.market import run_market_node
from app.agents.nodes.matching import run_matching_node
from app.agents.nodes.planner import run_planner_node
from app.agents.nodes.pricing import run_pricing_node
from app.agents.nodes.product import run_product_node
from app.agents.nodes.quality import run_quality_node
from app.agents.nodes.reviews import run_reviews_node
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
    ProductMatchLLMItem,
)
from app.agents.schemas.research_plan import PlannerLLMResponse
from app.agents.schemas.review import ReviewLLMAnalysis
from app.agents.state import ResearchState
from app.agents.tools.context import AgentToolContext
from app.agents.tools.market_tools import save_discovered_competitors
from app.agents.tools.pricing_tools import read_historical_prices
from app.agents.tools.product_tools import (
    read_observed_competitor_evidence,
    read_product_observations,
    retrieve_review_observations,
)
from app.core.config import Settings
from app.core.security import hash_password
from app.database.session import get_session_factory
from app.jobs.manager import JobManager
from app.models.agent_research import QAStatus, ResearchExecution
from app.models.competitor import Competitor
from app.models.market import Market
from app.models.membership import OrganizationMembership, OrganizationRole
from app.models.organization import Organization
from app.models.price_observation import PriceObservation
from app.models.product import DataQualityStatus, Product
from app.models.research_source import ResearchSource
from app.models.user import User
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession


class ScriptedModelProvider(BaseModelProvider):
    """Deterministic scripted provider keyed by Pydantic schema class name."""

    def __init__(self, responses: dict[type[BaseModel], BaseModel]) -> None:
        self.responses = responses
        self.calls: list[tuple[str, str]] = []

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
        self.calls.append((node_name, schema.__name__))
        parsed = self.responses[schema]
        return StructuredModelResponse(
            parsed=parsed,
            usage=ModelCallUsage(
                provider="gemini",
                model_name="gemini-2.5-flash",
                prompt_tokens=120,
                completion_tokens=60,
                total_tokens=180,
                estimated_cost_usd=Decimal("0.000100"),
                latency_ms=12,
            ),
        )


async def _seed_org_market_and_execution(
    session: AsyncSession,
    *,
    objective: str = "Compare organic matcha brands across US and IN",
    target_countries: list[str] | None = None,
) -> dict[str, Any]:
    user = User(
        email=f"researcher-{uuid4().hex[:8]}@competex.test",
        full_name="Research Tester",
        password_hash=hash_password("StrongPass123!"),
        is_active=True,
    )
    session.add(user)
    await session.flush()

    org = Organization(
        name=f"Org {uuid4().hex[:6]}", slug=f"org-{uuid4().hex[:8]}", owner_id=user.id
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

    us_market = Market(
        code=f"US-{uuid4().hex[:4]}",
        name="United States",
        country_code="US",
        currency_code="USD",
        region="North America",
        is_active=True,
    )
    in_market = Market(
        code=f"IN-{uuid4().hex[:4]}",
        name="India",
        country_code="IN",
        currency_code="INR",
        region="South Asia",
        is_active=True,
    )
    session.add_all([us_market, in_market])
    await session.flush()

    execution = ResearchExecution(
        id=uuid4(),
        organization_id=org.id,
        created_by_id=user.id,
        objective=objective,
        category="Beverages",
        brand_or_product="Matcha",
        target_countries=target_countries or ["US", "IN"],
        research_depth="standard",
        target_urls=[],
        langgraph_thread_id=str(uuid4()),
    )
    session.add(execution)
    await session.commit()

    return {
        "user": user,
        "org": org,
        "us_market": us_market,
        "in_market": in_market,
        "execution": execution,
    }


def _make_runtime(
    *,
    seeded: dict[str, Any],
    provider: BaseModelProvider,
    settings: Settings | None = None,
) -> AgentRuntime:
    eff_settings = settings or Settings(agent_worker_enabled=False, agent_checkpoint_enabled=False)
    session_factory = get_session_factory()
    job_manager = JobManager(settings=eff_settings, session_factory=session_factory)
    return AgentRuntime(
        tool_ctx=AgentToolContext(
            organization_id=seeded["org"].id,
            execution_id=seeded["execution"].id,
            project_id=None,
            user_id=seeded["user"].id,
            session_factory=session_factory,
            job_manager=job_manager,
            settings=eff_settings,
        ),
        model_provider=provider,
    )


def _base_state(seeded: dict[str, Any], **overrides: Any) -> ResearchState:
    state: ResearchState = {
        "execution_id": str(seeded["execution"].id),
        "organization_id": str(seeded["org"].id),
        "objective": seeded["execution"].objective,
        "category": "Beverages",
        "brand_or_product": "Matcha",
        "target_countries": list(seeded["execution"].target_countries),
        "research_depth": "standard",
        "target_urls": [],
        "max_duration_seconds": 300,
        "max_iterations": 12,
        "max_collection_tasks": 4,
        "max_retries": 2,
        "max_tokens": 50000,
        "max_cost_usd": "2.00",
        "items_per_task": 5,
        "stale_observation_days": 30,
        "iterations_used": 0,
        "collection_tasks_used": 0,
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
        "cost_records": [],
        "collection_job_ids": [],
        "product_ids": [],
        "evidence_refs": [],
        "agent_events": [],
        "errors": [],
        "node_statuses": {},
        "retry_count": 0,
        "retry_tasks": [],
    }
    state.update(overrides)
    return state


@pytest.mark.asyncio
async def test_research_planner_flags_unsupported_country_and_builds_bounded_plan(
    db_session: AsyncSession,
) -> None:
    seeded = await _seed_org_market_and_execution(
        db_session,
        target_countries=["US", "JP"],
    )
    provider = ScriptedModelProvider(
        {
            PlannerLLMResponse: PlannerLLMResponse(
                interpreted_objective="Analyze matcha brand pricing in configured markets",
                product_category="Beverages",
                target_brand_or_product="Matcha",
                required_data_types=["competitors", "products", "pricing"],
                search_queries=["matcha", "organic green tea", "powder"],
                unsupported_requests=[],
                planning_notes="Focus on active configured connectors.",
            )
        }
    )
    runtime = _make_runtime(seeded=seeded, provider=provider)
    out = await run_planner_node(_base_state(seeded), runtime)

    plan = out["research_plan"]
    assert plan["target_countries"] == ["US"]
    assert any("JP" in msg for msg in plan["unsupported_requests"])
    assert any("review" in msg.lower() for msg in plan["unsupported_requests"])
    assert 1 <= len(plan["planned_tasks"]) <= 4
    assert all(task["source_key"] in plan["selected_sources"] for task in plan["planned_tasks"])


@pytest.mark.asyncio
async def test_competitor_discovery_rejects_ungrounded_llm_competitors(
    db_session: AsyncSession,
) -> None:
    seeded = await _seed_org_market_and_execution(db_session)
    us_market: Market = seeded["us_market"]
    org: Organization = seeded["org"]

    comp = Competitor(
        organization_id=org.id,
        market_id=us_market.id,
        name="Real Matcha Co",
        slug=f"real-matcha-{uuid4().hex[:6]}",
        domain="realmatcha.example.org",
        website_url="https://realmatcha.example.org",
    )
    source = ResearchSource(
        source_key=f"test_src_{uuid4().hex[:6]}",
        name="Test Source",
        source_type="api",
        base_url="https://prices.openfoodfacts.org",
        supported_countries=["US", "IN"],
        supported_methods=["api"],
        requires_proxy=False,
        is_active=True,
    )
    db_session.add_all([comp, source])
    await db_session.flush()

    prod = Product(
        organization_id=org.id,
        market_id=us_market.id,
        source_id=source.id,
        competitor_id=comp.id,
        external_id="m-001",
        title="Real Matcha Ceremonial 100g",
        brand="Real Matcha Co",
        category="Beverages",
        gtin="0123456789012",
        product_url="https://realmatcha.example.org/p/1",
        source_url="https://prices.openfoodfacts.org/api/v1/prices/1",
        data_quality_status=DataQualityStatus.VALID.value,
        collected_at=datetime.now(UTC),
    )
    db_session.add(prod)
    await db_session.commit()

    # Include both real observed competitor AND hallucinated LLM competitor name
    provider = ScriptedModelProvider(
        {
            CompetitorDiscoveryLLMOutput: CompetitorDiscoveryLLMOutput(
                assessments=[
                    CompetitorClassificationItem(
                        observed_name="Real Matcha Co",
                        competitor_type="brand",
                        confidence_score=0.92,
                        categories=["Beverages"],
                        discovery_rationale="Observed directly in collected catalog records.",
                        include_as_competitor=True,
                    ),
                    CompetitorClassificationItem(
                        observed_name="Invented Ghost Brand LLC",
                        competitor_type="brand",
                        confidence_score=0.99,
                        categories=["Beverages"],
                        discovery_rationale="Hallucinated by model.",
                        include_as_competitor=True,
                    ),
                ],
                discovered_categories=["Beverages"],
                notes="Strict grounding applied.",
            )
        }
    )
    runtime = _make_runtime(seeded=seeded, provider=provider)
    state = _base_state(
        seeded,
        research_plan={"planned_tasks": []},
        product_ids=[str(prod.id)],
    )
    out = await run_discovery_node(state, runtime)

    discovered = out["discovered_competitors"]
    names = [c["name"] for c in discovered]
    assert "Real Matcha Co" in names
    assert "Invented Ghost Brand LLC" not in names
    assert all(c["evidence_urls"] for c in discovered)


@pytest.mark.asyncio
async def test_product_pricing_and_reviews_nodes_handle_currency_anomalies_and_unavailable_reviews(
    db_session: AsyncSession,
) -> None:
    seeded = await _seed_org_market_and_execution(db_session)
    org: Organization = seeded["org"]
    us_market: Market = seeded["us_market"]
    in_market: Market = seeded["in_market"]

    source = ResearchSource(
        source_key=f"open_food_facts_{uuid4().hex[:5]}",
        name="Open Food Facts",
        source_type="api",
        base_url="https://prices.openfoodfacts.org",
        supported_countries=["US", "IN"],
        supported_methods=["api"],
        requires_proxy=False,
        is_active=True,
    )
    db_session.add(source)
    await db_session.flush()

    now = datetime.now(UTC)
    p_us = Product(
        organization_id=org.id,
        market_id=us_market.id,
        source_id=source.id,
        external_id="us-1",
        title="Matcha Tin 50g",
        brand="KyotoLeaf",
        model_number="KL-50",
        sku="SKU-KL-50-US",
        gtin="4901234567890",
        category="Beverages",
        specifications={"weight_g": 50, "origin": "Uji"},
        product_url="https://example.org/us/matcha",
        source_url="https://prices.openfoodfacts.org/us-1",
        data_quality_status=DataQualityStatus.VALID.value,
        collected_at=now,
        raw_attributes={},
    )
    p_in = Product(
        organization_id=org.id,
        market_id=in_market.id,
        source_id=source.id,
        external_id="in-1",
        title="Matcha Tin 50g India",
        brand="KyotoLeaf",
        model_number="KL-50",
        sku="SKU-KL-50-IN",
        gtin="4901234567890",
        category="Beverages",
        specifications={"weight_g": 50, "origin": "Uji"},
        product_url="https://example.org/in/matcha",
        source_url="https://prices.openfoodfacts.org/in-1",
        data_quality_status=DataQualityStatus.VALID.value,
        collected_at=now,
        raw_attributes={
            "aggregateRating": {"ratingValue": 4.5, "reviewCount": 12},
            "review": [
                {
                    "reviewBody": "Vibrant color and smooth umami taste.",
                    "reviewRating": {"ratingValue": 5},
                    "author": {"name": "Asha"},
                    "datePublished": "2026-10-01",
                }
            ],
        },
    )
    db_session.add_all([p_us, p_in])
    await db_session.flush()
    # Historical price drop in USD (> 20% drop triggers anomaly flag; INR stays native)
    db_session.add_all(
        [
            PriceObservation(
                organization_id=org.id,
                product_id=p_us.id,
                market_id=us_market.id,
                source_id=source.id,
                price_amount=Decimal("20.00"),
                original_price_amount=Decimal("40.00"),
                is_discounted=True,
                currency_code="USD",
                conversion_status="native",
                availability="InStock",
                shipping_info="Free shipping",
                source_url=p_us.source_url,
                observed_at=now,
            ),
            PriceObservation(
                organization_id=org.id,
                product_id=p_us.id,
                market_id=us_market.id,
                source_id=source.id,
                price_amount=Decimal("40.00"),
                currency_code="USD",
                conversion_status="native",
                source_url=p_us.source_url,
                observed_at=now - timedelta(days=5),
            ),
            PriceObservation(
                organization_id=org.id,
                product_id=p_in.id,
                market_id=in_market.id,
                source_id=source.id,
                price_amount=Decimal("1999.00"),
                currency_code="INR",
                conversion_status="native",
                source_url=p_in.source_url,
                observed_at=now,
            ),
        ]
    )
    await db_session.commit()

    provider = ScriptedModelProvider(
        {
            ProductIntelligenceLLMOutput: ProductIntelligenceLLMOutput(
                summary="Extracted SKU, GTIN, and specs for US and IN matcha listings.",
                key_specifications_found=["weight_g", "origin"],
                identifier_coverage_notes="100% GTIN coverage.",
                product_highlights=["KyotoLeaf Matcha Tin 50g"],
            ),
            PricingIntelligenceLLMOutput: PricingIntelligenceLLMOutput(
                summary="USD price dropped 50%; INR listing remains native without hardcoded FX.",
                regional_pricing_observations=[
                    "US: 20.00 USD (discounted from 40.00 USD)",
                    "IN: 1999.00 INR",
                ],
                price_change_notes=["USD price dropped 50.0%"],
                currency_notes="All prices preserved in native currencies USD and INR.",
            ),
            ReviewLLMAnalysis: ReviewLLMAnalysis(
                positive_themes=["Smooth taste", "Vibrant color"],
                negative_themes=[],
                repeated_complaints=[],
                feature_requests=[],
                satisfaction_summary="Single verified Schema.org review rates 5/5.",
            ),
        }
    )
    runtime = _make_runtime(seeded=seeded, provider=provider)

    # 1) Product node reads pre-collected products cleanly
    prod_out = await run_product_node(
        _base_state(
            seeded, research_plan={"planned_tasks": []}, product_ids=[str(p_us.id), str(p_in.id)]
        ),
        runtime,
    )
    assert len(prod_out["product_summaries"]) == 2

    # 2) Pricing node detects the -50% USD anomaly and preserves USD & INR natively
    price_out = await run_pricing_node(
        _base_state(seeded, product_ids=[str(p_us.id), str(p_in.id)]),
        runtime,
    )
    assert sorted(price_out["currencies_observed"]) == ["INR", "USD"]
    assert all(s["conversion_status"] == "native" for s in price_out["pricing_snapshots"])
    assert len(price_out["price_anomalies"]) == 1
    assert price_out["price_anomalies"][0]["direction"] == "decrease"

    # 3) Reviews node on p_us alone MUST report unavailable without invoking LLM
    calls_before = len(provider.calls)
    no_rev_out = await run_reviews_node(
        _base_state(seeded, product_ids=[str(p_us.id)]),
        runtime,
    )
    assert no_rev_out["review_availability_status"] == "unavailable"
    assert no_rev_out["review_intelligence"]["review_count"] == 0
    assert len(provider.calls) == calls_before  # LLM was NOT invoked to invent reviews

    # 4) Reviews node on p_in extracts real Schema.org review and invokes ReviewLLMAnalysis
    has_rev_out = await run_reviews_node(
        _base_state(seeded, product_ids=[str(p_in.id)]),
        runtime,
    )
    assert has_rev_out["review_availability_status"] == "available"
    assert has_rev_out["review_intelligence"]["review_count"] == 1
    assert has_rev_out["review_intelligence"]["observations"][0]["author"] == "Asha"

    # Verify tool direct checks too
    obs = await read_product_observations(runtime.tool_ctx, product_ids=[str(p_us.id)])
    assert obs[0]["gtin"] == "4901234567890"
    prices_read = await read_historical_prices(runtime.tool_ctx, product_ids=[str(p_us.id)])
    assert len(prices_read["anomalies"]) == 1
    assert (await retrieve_review_observations(runtime.tool_ctx, product_ids=[str(p_us.id)]))[
        "available"
    ] is False
    assert isinstance(await read_observed_competitor_evidence(runtime.tool_ctx), list)


@pytest.mark.asyncio
async def test_matching_qa_and_market_nodes_enforce_evidence_and_reject_unsupported_claims(
    db_session: AsyncSession,
) -> None:
    seeded = await _seed_org_market_and_execution(db_session)
    org: Organization = seeded["org"]
    us_market: Market = seeded["us_market"]
    source = ResearchSource(
        source_key=f"src_{uuid4().hex[:6]}",
        name="Source",
        source_type="api",
        base_url="https://example.org",
        supported_countries=["US"],
        supported_methods=["api"],
        requires_proxy=False,
        is_active=True,
    )
    db_session.add(source)
    await db_session.flush()

    # Pair 1: exact GTIN match; Pair 2: similar title only (must NOT become 'matched')
    now = datetime.now(UTC)
    p1 = Product(
        organization_id=org.id,
        market_id=us_market.id,
        source_id=source.id,
        external_id="p1",
        title="AeroBrew Grinder Pro",
        brand="AeroBrew",
        gtin="9990001112223",
        product_url="https://example.org/p1",
        source_url="https://example.org/s1",
        data_quality_status=DataQualityStatus.VALID.value,
        collected_at=now,
    )
    p2 = Product(
        organization_id=org.id,
        market_id=us_market.id,
        source_id=source.id,
        external_id="p2",
        title="AeroBrew Grinder Pro Edition",
        brand="AeroBrew",
        gtin="9990001112223",
        product_url="https://example.org/p2",
        source_url="https://example.org/s2",
        data_quality_status=DataQualityStatus.VALID.value,
        collected_at=now,
    )
    p3 = Product(
        organization_id=org.id,
        market_id=us_market.id,
        source_id=source.id,
        external_id="p3",
        title="AeroBrew Grinder Basic",
        brand="AeroBrew",
        gtin="8880001112224",
        product_url="https://example.org/p3",
        source_url="https://example.org/s3",
        data_quality_status=DataQualityStatus.VALID.value,
        collected_at=now,
    )
    db_session.add_all([p1, p2, p3])
    await db_session.commit()

    # Persist one unattributed competitor so QA writes status update cleanly
    from app.agents.schemas.competitor import CompetitorCandidate

    await save_discovered_competitors(
        _make_runtime(seeded=seeded, provider=ScriptedModelProvider({})).tool_ctx,
        [
            CompetitorCandidate(
                name="AeroBrew",
                competitor_type="brand",
                domain="aerobrew.example.org",
                website_url="https://aerobrew.example.org",
                country_codes=["US"],
                categories=["Appliances"],
                confidence_score=0.9,
                evidence_urls=["https://example.org/s1"],
                source_key=source.source_key,
                discovery_rationale="Verified brand",
            ),
            CompetitorCandidate(
                name="Unverified Ghost",
                competitor_type="brand",
                domain=None,
                website_url="not-a-valid-url",
                country_codes=["US"],
                categories=[],
                confidence_score=0.5,
                evidence_urls=[],
                source_key=source.source_key,
                discovery_rationale="Missing URL",
            ),
        ],
        observed_map={},
    )

    provider = ScriptedModelProvider(
        {
            ProductMatchingLLMOutput: ProductMatchingLLMOutput(
                evaluations=[
                    ProductMatchLLMItem(
                        primary_product_id=str(p1.id),
                        matched_product_id=str(p2.id),
                        match_confidence=0.96,
                        validation_status="matched",
                        differences=[],
                        matching_explanation="Shared GTIN 9990001112223 and brand AeroBrew.",
                    ),
                    ProductMatchLLMItem(
                        primary_product_id=str(p1.id),
                        matched_product_id=str(p3.id),
                        match_confidence=0.90,
                        validation_status="matched",
                        differences=["Different model tier"],
                        matching_explanation="Similar product name.",
                    ),
                ],
                matching_summary="Evaluated cross-listing matches.",
            ),
            QualityAssuranceLLMOutput: QualityAssuranceLLMOutput(
                overall_status="verified",
                should_retry=False,
                verified_summary="Validated attribution and flagged missing evidence.",
                rejected_references=[],
            ),
            MarketAnalysisOutput: MarketAnalysisOutput(
                executive_summary="AeroBrew pricing varies by tier.",
                insights=[
                    MarketInsightCandidate(
                        insight_type="pricing",
                        title="Grounded Price Comparison",
                        summary="AeroBrew offers tiered grinder models.",
                        measured_facts=["Observed 3 SKUs for AeroBrew in US."],
                        interpretations=["Entry tier targets budget buyers."],
                        confidence_score=0.88,
                        countries_covered=["US"],
                        supporting_product_ids=[str(p1.id)],
                        supporting_price_ids=[],
                        evidence_urls=["https://example.org/s1"],
                    ),
                    MarketInsightCandidate(
                        insight_type="assortment",
                        title="Unsupported Market Share Claim",
                        summary="AeroBrew controls 62% market share in US coffee grinders.",
                        measured_facts=["AeroBrew controls 62% market share."],
                        interpretations=[],
                        confidence_score=0.9,
                        countries_covered=["US"],
                    ),
                ],
                positioning_gaps=["Mid-range SKU gap"],
                evidence_limitations=["No customer review data available"],
            ),
        }
    )
    runtime = _make_runtime(seeded=seeded, provider=provider)
    state = _base_state(
        seeded,
        product_ids=[str(p1.id), str(p2.id), str(p3.id)],
        discovered_competitors=[
            {
                "name": "AeroBrew",
                "domain": "aerobrew.example.org",
                "evidence_urls": ["https://example.org/s1"],
            },
            {
                "name": "Unverified Ghost",
                "domain": None,
                "evidence_urls": ["not-http"],
            },
        ],
        product_summaries=[
            {
                "product_id": str(p1.id),
                "external_id": "p1",
                "title": p1.title,
                "brand": "AeroBrew",
                "gtin": "9990001112223",
                "product_url": p1.product_url,
                "source_url": p1.source_url,
                "source_key": source.source_key,
                "collected_at": datetime.now(UTC).isoformat(),
                "data_quality_status": "valid",
            },
            {
                "product_id": str(p2.id),
                "external_id": "p2",
                "title": p2.title,
                "brand": "AeroBrew",
                "gtin": "9990001112223",
                "product_url": p2.product_url,
                "source_url": p2.source_url,
                "source_key": source.source_key,
                "collected_at": (datetime.now(UTC) - timedelta(days=90)).isoformat(),
                "data_quality_status": "valid",
            },
            {
                "product_id": str(p3.id),
                "external_id": "p3",
                "title": p3.title,
                "brand": "AeroBrew",
                "gtin": "8880001112224",
                "product_url": p3.product_url,
                "source_url": p3.source_url,
                "source_key": source.source_key,
                "collected_at": datetime.now(UTC).isoformat(),
                "data_quality_status": "partial",
            },
        ],
        pricing_snapshots=[
            {
                "price_observation_id": str(uuid4()),
                "product_id": str(p1.id),
                "currency_code": "USD",
                "latest_price": "-5.00",
                "source_url": "https://example.org/s1",
            }
        ],
        evidence_refs=[{"source_url": "https://example.org/s1"}],
        review_intelligence={
            "availability_status": "unavailable",
            "authorized_sources_checked": [source.source_key],
        },
    )

    match_out = await run_matching_node(state, runtime)
    matches_by_pair = {
        (m["primary_product_id"], m["matched_product_id"]): m for m in match_out["product_matches"]
    }
    # Pair with matching GTIN remains 'matched'
    assert matches_by_pair[(str(p1.id), str(p2.id))]["validation_status"] == "matched"
    # Pair without shared identifier is downgraded from 'matched' -> 'possible_match'
    assert matches_by_pair[(str(p1.id), str(p3.id))]["validation_status"] == "possible_match"
    assert matches_by_pair[(str(p1.id), str(p3.id))]["match_confidence"] <= 0.65

    state.update(match_out)
    qa_out = await run_quality_node(state, runtime)
    comp_statuses = {c["name"]: c["qa_status"] for c in qa_out["discovered_competitors"]}
    assert comp_statuses["AeroBrew"] == QAStatus.VERIFIED.value
    assert comp_statuses["Unverified Ghost"] == QAStatus.REJECTED.value

    prod_statuses = {p["product_id"]: p["qa_status"] for p in qa_out["product_summaries"]}
    assert prod_statuses[str(p1.id)] == QAStatus.VERIFIED.value
    assert prod_statuses[str(p2.id)] == QAStatus.NEEDS_REVIEW.value  # stale (>30 days)
    assert prod_statuses[str(p3.id)] == QAStatus.INCOMPLETE.value  # partial metadata
    issue_codes = {iss["issue_code"] for iss in qa_out["qa_assessment"]["issues"]}
    assert "NEGATIVE_PRICE" in issue_codes
    assert "MISSING_EVIDENCE_URL" in issue_codes
    assert "STALE_OBSERVATION" in issue_codes

    state.update(qa_out)
    market_out = await run_market_node(state, runtime)
    insights = market_out["market_analysis"]["insights"]
    titles = [i["title"] for i in insights]
    assert "Grounded Price Comparison" in titles
    # Unverified '% market share' claim MUST be stripped
    assert "Unsupported Market Share Claim" not in titles
    # Unavailable reviews generates honest 'review_availability' notice
    assert any(i["insight_type"] == "review_availability" for i in insights)
