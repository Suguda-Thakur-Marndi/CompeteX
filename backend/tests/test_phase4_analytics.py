"""Comprehensive Phase 4 tests for deterministic analytics, FX, quality, and market insights."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import uuid4

import httpx
import pytest
from app.agents.llm.provider import BaseModelProvider, ModelCallUsage, StructuredModelResponse
from app.agents.nodes.base import AgentRuntime
from app.agents.nodes.market import run_market_node
from app.agents.schemas.insight import MarketAnalysisOutput, MarketInsightCandidate
from app.agents.tools.context import AgentToolContext
from app.analytics.benchmarking import CompetitorBenchmarkingService
from app.analytics.comparison import ProductComparisonService
from app.analytics.data_quality import DataQualityFramework
from app.analytics.fx_provider import (
    ConfiguredExchangeRateProvider,
    DisabledExchangeRateProvider,
    FrankfurterExchangeRateProvider,
)
from app.analytics.materializer import AnalyticsMaterializer
from app.analytics.opportunities import OpportunityDetectionEngine
from app.analytics.pricing import PricingAnalyticsService
from app.analytics.reviews import ReviewAnalyticsService
from app.core.config import Settings
from app.core.security import hash_password
from app.database.session import get_session_factory
from app.jobs.manager import JobManager
from app.models.agent_research import (
    MarketInsight,
    MatchValidationStatus,
    ProductMatchResult,
    QAStatus,
    ResearchExecution,
)
from app.models.analytics import (
    CompetitorBenchmark,
    IntelligenceInsight,
    MarketOpportunity,
    PricingAnalyticsSnapshot,
    ProductFeatureComparison,
    ReviewTopic,
)
from app.models.collection_job import CollectionJob, CollectionJobStatus
from app.models.competitor import Competitor
from app.models.market import Market
from app.models.membership import OrganizationMembership, OrganizationRole
from app.models.organization import Organization
from app.models.price_observation import PriceObservation
from app.models.product import DataQualityStatus, Product, ProductVariant
from app.models.research_source import ResearchSource
from app.models.user import User
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


class _MarketScriptProvider(BaseModelProvider):
    """Deterministic structured LLM stub returning evidence-backed insights."""

    def __init__(self, response: MarketAnalysisOutput) -> None:
        self._response = response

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
        schema: type[BaseModel],
        system_prompt: str,
        user_prompt: str,
        node_name: str,
        temperature: float | None = None,
        provider_override: str | None = None,
        model_override: str | None = None,
    ) -> StructuredModelResponse[Any]:
        assert schema is MarketAnalysisOutput
        return StructuredModelResponse(
            parsed=self._response,
            usage=ModelCallUsage(
                provider="gemini",
                model_name="gemini-2.5-flash",
                prompt_tokens=150,
                completion_tokens=90,
                total_tokens=240,
                estimated_cost_usd=Decimal("0.000120"),
                latency_ms=15,
            ),
        )


async def _seed_analytics_dataset(session: AsyncSession) -> dict[str, Any]:
    """Create deterministic multi-country, multi-competitor Phase 4 dataset."""
    now = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)

    user = User(
        email=f"analyst-{uuid4().hex[:8]}@competex.test",
        full_name="Analytics Lead",
        password_hash=hash_password("StrongPassword123!"),
        is_active=True,
    )
    session.add(user)
    await session.flush()

    org = Organization(
        name=f"Analytics Org {uuid4().hex[:5]}",
        slug=f"analytics-{uuid4().hex[:8]}",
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

    us_market = Market(
        code=f"US-{uuid4().hex[:4]}",
        name="United States",
        country_code="US",
        currency_code="USD",
        region="North America",
        is_active=True,
    )
    de_market = Market(
        code=f"DE-{uuid4().hex[:4]}",
        name="Germany",
        country_code="DE",
        currency_code="EUR",
        region="Europe",
        is_active=True,
    )
    session.add_all([us_market, de_market])

    source_jsonld = ResearchSource(
        source_key=f"permitted_jsonld-{uuid4().hex[:6]}",
        name="Permitted JSON-LD",
        source_type="feed",
        base_url="https://example.com",
        is_active=True,
    )
    source_feed = ResearchSource(
        source_key=f"merchant_feed-{uuid4().hex[:6]}",
        name="Merchant Feed",
        source_type="feed",
        base_url="https://feeds.example.com",
        is_active=True,
    )
    session.add_all([source_jsonld, source_feed])
    await session.flush()

    comp_alpha = Competitor(
        organization_id=org.id,
        market_id=us_market.id,
        name="Alpha Gear",
        slug="alpha-gear",
        domain="alphagear.example",
        website_url="https://alphagear.example",
        source_key=source_jsonld.source_key,
    )
    comp_beta = Competitor(
        organization_id=org.id,
        market_id=de_market.id,
        name="Beta Audio",
        slug="beta-audio",
        domain="betaaudio.example",
        website_url="https://betaaudio.example",
        source_key=source_feed.source_key,
    )
    session.add_all([comp_alpha, comp_beta])
    await session.flush()

    # Validated matched pair across Alpha (US/USD) and Beta (DE/EUR)
    prod_alpha = Product(
        organization_id=org.id,
        competitor_id=comp_alpha.id,
        market_id=us_market.id,
        source_id=source_jsonld.id,
        external_id="alpha-h1",
        title="AeroBuds Pro ANC",
        brand="AeroSound",
        model_number="AB-PRO-2026",
        sku="SKU-ALPHA-1",
        gtin="0123456789012",
        category="Headphones",
        specifications={"battery_hours": "30", "bluetooth": "5.4", "weight_g": "52"},
        availability="in_stock",
        product_url="https://alphagear.example/products/aerobuds-pro",
        source_url="https://alphagear.example/products/aerobuds-pro",
        data_quality_status=DataQualityStatus.VALID.value,
        collected_at=now - timedelta(days=1),
        raw_attributes={
            "aggregateRating": {"ratingValue": 4.2, "reviewCount": 3},
            "features": ["Active Noise Cancellation", "USB-C Fast Charge"],
            "warranty": "24 months limited warranty",
            "review": [
                {
                    "reviewRating": {"ratingValue": 2},
                    "reviewBody": (
                        "Battery drains fast during travel and packaging box arrived damaged."
                    ),
                    "datePublished": "2026-12-10",
                    "author": {"name": "Alex"},
                },
                {
                    "reviewRating": {"ratingValue": 2},
                    "reviewBody": ("Poor battery runtime; wish they add wireless charging case."),
                    "datePublished": "2026-12-11",
                    "author": {"name": "Priya"},
                },
                {
                    "reviewRating": {"ratingValue": 5},
                    "reviewBody": "Sturdy metal build quality and fast courier delivery.",
                    "datePublished": "2026-12-12",
                    "author": {"name": "Sam"},
                },
            ],
        },
    )
    prod_beta = Product(
        organization_id=org.id,
        competitor_id=comp_beta.id,
        market_id=de_market.id,
        source_id=source_feed.id,
        external_id="beta-h1",
        title="AeroBuds Pro ANC EU",
        brand="AeroSound",
        model_number="AB-PRO-2026",
        sku="SKU-BETA-1",
        gtin="0123456789012",
        category="Headphones",
        # Deliberately missing weight_g to test missing spec gap & comparison flagging
        specifications={"battery_hours": "32", "bluetooth": "5.4"},
        availability="out_of_stock",
        product_url="https://betaaudio.example/products/aerobuds-pro",
        source_url="https://betaaudio.example/products/aerobuds-pro",
        data_quality_status=DataQualityStatus.VALID.value,
        collected_at=now - timedelta(days=1),
        raw_attributes={
            "aggregateRating": {"ratingValue": 4.5, "reviewCount": 12},
            "review": [
                {
                    "reviewRating": {"ratingValue": 4},
                    "reviewBody": "Great value price and helpful customer support for replacement.",
                    "datePublished": "2026-12-12",
                    "author": {"name": "Lukas"},
                },
                {
                    "reviewRating": {"ratingValue": 3},
                    "reviewBody": "Average durability and performance is acceptable.",
                    "datePublished": "2026-12-13",
                    "author": {"name": "Nina"},
                },
            ],
        },
    )
    # Unrelated US product with missing price + no specs + stale collected_at + conflicting GTIN
    prod_unrelated = Product(
        organization_id=org.id,
        competitor_id=comp_alpha.id,
        market_id=us_market.id,
        source_id=source_jsonld.id,
        external_id="alpha-stand",
        title="Aluminum Headphone Stand",
        brand="StandCraft",
        sku="STAND-01",
        gtin="0123456789012",  # Intentional brand conflict vs AeroSound
        category="Accessories",
        specifications={},
        availability="in_stock",
        product_url="https://alphagear.example/products/stand",
        source_url="https://alphagear.example/products/stand",
        data_quality_status=DataQualityStatus.PARTIAL.value,
        collected_at=now - timedelta(days=45),  # Stale > 30 days
        raw_attributes={},
    )
    session.add_all([prod_alpha, prod_beta, prod_unrelated])
    await session.flush()

    session.add(
        ProductVariant(
            product_id=prod_alpha.id,
            title="Obsidian Black",
            sku="SKU-ALPHA-1-BLK",
            gtin="0123456789012",
            availability="in_stock",
            attributes={"color": "Black"},
        )
    )

    execution = ResearchExecution(
        id=uuid4(),
        organization_id=org.id,
        created_by_id=user.id,
        objective="Evaluate wireless ANC headphones pricing and feedback",
        category="Headphones",
        brand_or_product="AeroBuds",
        target_countries=["US", "DE"],
        research_depth="standard",
        target_urls=[],
        langgraph_thread_id=str(uuid4()),
    )
    session.add(execution)
    await session.flush()

    session.add(
        ProductMatchResult(
            organization_id=org.id,
            execution_id=execution.id,
            primary_product_id=prod_alpha.id,
            matched_product_id=prod_beta.id,
            match_confidence=Decimal("0.960"),
            validation_status=MatchValidationStatus.MATCHED.value,
            qa_status=QAStatus.VERIFIED.value,
            matched_identifiers=["gtin:0123456789012", "model:AB-PRO-2026"],
            differences=["weight_g missing on Beta"],
            matching_explanation="Exact GTIN and model number match.",
        )
    )

    # Price observations for Alpha across 3 days (100 -> 110 -> 80 with original 100) + 0-price obs
    obs1 = PriceObservation(
        organization_id=org.id,
        product_id=prod_alpha.id,
        market_id=us_market.id,
        source_id=source_jsonld.id,
        price_amount=Decimal("100.0000"),
        original_price_amount=Decimal("100.0000"),
        currency_code="USD",
        is_discounted=False,
        availability="in_stock",
        source_url="https://alphagear.example/products/aerobuds-pro",
        observed_at=now - timedelta(days=3),
    )
    obs2 = PriceObservation(
        organization_id=org.id,
        product_id=prod_alpha.id,
        market_id=us_market.id,
        source_id=source_jsonld.id,
        price_amount=Decimal("110.0000"),
        currency_code="USD",
        is_discounted=False,
        availability="in_stock",
        source_url="https://alphagear.example/products/aerobuds-pro",
        observed_at=now - timedelta(days=2),
    )
    obs3 = PriceObservation(
        organization_id=org.id,
        product_id=prod_alpha.id,
        market_id=us_market.id,
        source_id=source_jsonld.id,
        price_amount=Decimal("80.0000"),
        original_price_amount=Decimal("100.0000"),
        currency_code="USD",
        is_discounted=True,
        availability="in_stock",
        source_url="https://alphagear.example/products/aerobuds-pro",
        observed_at=now - timedelta(days=1),
    )
    # Beta observed in EUR at 100 EUR -> with 1 EUR = 1.25 USD -> 125.00 USD (> 56% spread!)
    obs_beta = PriceObservation(
        organization_id=org.id,
        product_id=prod_beta.id,
        market_id=de_market.id,
        source_id=source_feed.id,
        price_amount=Decimal("100.0000"),
        original_price_amount=Decimal("120.0000"),
        currency_code="EUR",
        is_discounted=True,
        availability="out_of_stock",
        source_url="https://betaaudio.example/products/aerobuds-pro",
        observed_at=now - timedelta(days=1),
    )
    # Zero price observation for stand (tests distinct zero-price vs missing-price accounting)
    obs_zero = PriceObservation(
        organization_id=org.id,
        product_id=prod_unrelated.id,
        market_id=us_market.id,
        source_id=source_jsonld.id,
        price_amount=Decimal("0.0000"),
        currency_code="USD",
        is_discounted=False,
        availability="in_stock",
        source_url="https://alphagear.example/products/stand",
        observed_at=now - timedelta(days=45),
    )
    # Add another product with NO price observations at all
    prod_no_price = Product(
        organization_id=org.id,
        competitor_id=comp_alpha.id,
        market_id=us_market.id,
        source_id=source_jsonld.id,
        external_id="alpha-case",
        title="Carry Case No Price",
        brand="AeroSound",
        category="Accessories",
        specifications={"material": "EVA"},
        availability="in_stock",
        product_url="https://alphagear.example/products/case",
        source_url="https://alphagear.example/products/case",
        data_quality_status=DataQualityStatus.PARTIAL.value,
        collected_at=now - timedelta(days=1),
        raw_attributes={},
    )
    session.add_all([prod_no_price, obs1, obs2, obs3, obs_beta, obs_zero])

    session.add(
        CollectionJob(
            organization_id=org.id,
            market_id=us_market.id,
            source_id=source_jsonld.id,
            status=CollectionJobStatus.COMPLETED.value,
            attempts=1,
            items_discovered=3,
            items_extracted=3,
            prices_recorded=4,
        )
    )
    await session.commit()

    return {
        "user": user,
        "org": org,
        "us_market": us_market,
        "de_market": de_market,
        "comp_alpha": comp_alpha,
        "comp_beta": comp_beta,
        "prod_alpha": prod_alpha,
        "prod_beta": prod_beta,
        "prod_unrelated": prod_unrelated,
        "prod_no_price": prod_no_price,
        "execution": execution,
    }


def _configured_fx() -> ConfiguredExchangeRateProvider:
    return ConfiguredExchangeRateProvider(
        json.dumps(
            {
                "source": "Configured Test ECB Rates",
                "timestamp": "2026-12-14T10:00:00Z",
                "base": "USD",
                "rates": {"USD": "1.0", "EUR": "0.80"},
            }
        )
    )


@pytest.mark.asyncio
async def test_pricing_analytics_fx_and_historical_index(db_session: AsyncSession) -> None:
    seeded = await _seed_analytics_dataset(db_session)
    org_id = seeded["org"].id

    svc = PricingAnalyticsService(fx_provider=_configured_fx(), stale_days=30)
    res = await svc.compute_pricing_analytics(
        db_session,
        organization_id=org_id,
        target_currency="USD",
    )

    assert res["zero_price_observations_count"] == 1
    assert res["missing_price_products_count"] == 1
    assert res["missing_price_products"][0]["product_id"] == str(seeded["prod_no_price"].id)
    assert len(res["fx_quotes_used"]) >= 1
    assert any(q["fx_source"] == "Configured Test ECB Rates" for q in res["fx_quotes_used"])

    alpha_sum = next(s for s in res["summaries"] if s["product_id"] == str(seeded["prod_alpha"].id))
    assert alpha_sum["current_price"] == "80.0000"
    assert alpha_sum["lowest_price"] == "80.0000"
    assert alpha_sum["highest_price"] == "110.0000"
    # [100, 110, 80] -> mean 96.6667, median 100.0000, range 30.0000
    assert alpha_sum["average_price"] == "96.6667"
    assert alpha_sum["median_price"] == "100.0000"
    assert alpha_sum["price_range"] == "30.0000"
    assert alpha_sum["discount_percent"] == "20.00"
    assert alpha_sum["price_change_amount"] == "-20.0000"
    assert alpha_sum["price_change_percent"] == "-20.00"

    beta_sum = next(s for s in res["summaries"] if s["product_id"] == str(seeded["prod_beta"].id))
    # 100 EUR / 0.80 = 125.0000 USD
    assert beta_sum["converted_current_price"] == "125.0000"
    assert beta_sum["conversion_status"] == "converted"
    assert beta_sum["fx_source"] == "Configured Test ECB Rates"

    # Match differentials must ONLY compare Alpha <-> Beta, never prod_unrelated or prod_no_price
    assert len(res["competitor_differences"]) == 1
    diff = res["competitor_differences"][0]
    assert diff["currency_code"] == "USD"
    assert diff["lowest_price"] == "80.0000"
    assert diff["highest_price"] == "125.0000"
    assert diff["spread_percent"] == "56.25"
    assert len(res["country_differences"]) == 1
    assert set(res["country_differences"][0]["countries"]) == {"DE", "US"}

    # Historical index Base 100 check
    hist = await svc.compute_pricing_history(
        db_session,
        organization_id=org_id,
        target_currency="USD",
    )
    assert len(hist["pricing_index"]) >= 3
    first_idx = hist["pricing_index"][0]
    assert first_idx["index_value"] == "100.0000"

    # Verify disabled FX returns conversion_status="unavailable" with zero hardcoded rates
    disabled_svc = PricingAnalyticsService(fx_provider=DisabledExchangeRateProvider())
    no_fx = await disabled_svc.compute_pricing_analytics(
        db_session,
        organization_id=org_id,
        target_currency="USD",
    )
    beta_no_fx = next(
        s for s in no_fx["summaries"] if s["product_id"] == str(seeded["prod_beta"].id)
    )
    assert beta_no_fx["converted_current_price"] is None
    assert beta_no_fx["conversion_status"] == "unavailable"


@pytest.mark.asyncio
async def test_frankfurter_fx_provider_mock_and_error_fallback() -> None:
    def _ok_handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/rate/EUR/USD")
        return httpx.Response(
            200,
            json={"date": "2026-12-14", "base": "EUR", "quote": "USD", "rate": 1.085},
        )

    provider = FrankfurterExchangeRateProvider(
        transport=httpx.MockTransport(_ok_handler),
        max_retries=0,
    )
    quote = await provider.get_rate(from_currency="EUR", to_currency="USD")
    assert quote.is_available is True
    assert quote.rate == Decimal("1.08500000")
    assert quote.fx_source == "Frankfurter API v2 (Blended)"
    assert quote.rate_type == "blended"
    assert quote.api_version == "v2"
    assert quote.rate_timestamp == datetime(2026, 12, 14, 16, 0, tzinfo=UTC)

    failing = FrankfurterExchangeRateProvider(
        transport=httpx.MockTransport(lambda _req: httpx.Response(503)),
        max_retries=0,
    )
    bad = await failing.get_rate(from_currency="EUR", to_currency="USD")
    assert bad.is_available is False
    assert bad.rate is None


@pytest.mark.asyncio
async def test_competitor_benchmarking_and_non_inference(db_session: AsyncSession) -> None:
    seeded = await _seed_analytics_dataset(db_session)
    svc = CompetitorBenchmarkingService(fx_provider=_configured_fx(), stale_days=30)

    res = await svc.compute_benchmarks(
        db_session,
        organization_id=seeded["org"].id,
        target_currency="USD",
    )
    assert res["total_count"] == 2
    assert "not inferred" in " ".join(res["limitations"]).lower()

    alpha = next(b for b in res["benchmarks"] if b["competitor_name"] == "Alpha Gear")
    beta = next(b for b in res["benchmarks"] if b["competitor_name"] == "Beta Audio")

    assert alpha["catalog_breadth"] == 3
    assert alpha["variants_count"] == 1
    assert alpha["price_position_label"] == "lowest_observed"
    assert alpha["historical_price_changes"] == 2
    assert beta["catalog_breadth"] == 1
    assert beta["availability_rate"] == "0.0000"
    assert beta["price_position_label"] == "highest_observed"


@pytest.mark.asyncio
async def test_review_analytics_topics_unavailable_and_partial(db_session: AsyncSession) -> None:
    seeded = await _seed_analytics_dataset(db_session)
    org_id = seeded["org"].id
    svc = ReviewAnalyticsService()

    # Full review analytics over Alpha & Beta reviews
    res = await svc.compute_review_analytics(db_session, organization_id=org_id)
    assert res["availability_status"] == "available"
    assert res["total_reviews"] == 5
    topic_keys = {t["topic_key"] for t in res["topics"]}
    assert {
        "battery_life",
        "packaging",
        "build_quality",
        "delivery",
        "pricing",
        "customer_support",
        "durability",
        "performance",
    }.issubset(topic_keys)
    assert any(t["topic_key"] == "battery_life" for t in res["repeated_complaints"])
    assert len(res["feature_requests"]) == 1
    assert res["rating_distribution"]["2"] == 2
    assert len(res["sentiment_trends"]) >= 2
    assert len(res["competitor_comparisons"]) == 2

    # Product without reviews or ratings -> unavailable
    no_rev = await svc.compute_review_analytics(
        db_session,
        organization_id=org_id,
        product_id=seeded["prod_unrelated"].id,
    )
    assert no_rev["availability_status"] == "unavailable"
    assert no_rev["total_reviews"] == 0
    assert no_rev["unavailable_reason"] is not None

    # Product with ONLY aggregateRating -> partial
    partial_prod = Product(
        organization_id=org_id,
        market_id=seeded["us_market"].id,
        source_id=seeded["prod_alpha"].source_id,
        external_id="agg-only",
        title="Aggregate Rating Only Item",
        product_url="https://alphagear.example/agg-only",
        source_url="https://alphagear.example/agg-only",
        collected_at=datetime.now(UTC),
        raw_attributes={"aggregateRating": {"ratingValue": 4.4, "reviewCount": 19}},
    )
    db_session.add(partial_prod)
    await db_session.commit()

    partial_res = await svc.compute_review_analytics(
        db_session,
        organization_id=org_id,
        product_id=partial_prod.id,
    )
    assert partial_res["availability_status"] == "partial"
    assert partial_res["total_reviews"] == 1


@pytest.mark.asyncio
async def test_product_comparison_and_missing_flag(db_session: AsyncSession) -> None:
    seeded = await _seed_analytics_dataset(db_session)
    svc = ProductComparisonService(fx_provider=_configured_fx())

    res = await svc.compute_comparisons(
        db_session,
        organization_id=seeded["org"].id,
        target_currency="USD",
    )
    assert res["total_count"] == 1
    cmp_row = res["comparisons"][0]
    assert cmp_row["comparison_basis"] == "validated_match"
    beta_id = str(seeded["prod_beta"].id)
    assert "weight_g" in cmp_row["missing_attributes_by_product"][beta_id]

    weight_row = next(r for r in cmp_row["attribute_rows"] if r["label"] == "weight_g")
    assert weight_row["values_by_product"][beta_id] == "missing"

    warranty_row = next(r for r in cmp_row["attribute_rows"] if r["label"] == "Warranty")
    assert warranty_row["values_by_product"][str(seeded["prod_alpha"].id)] == (
        "24 months limited warranty"
    )
    assert warranty_row["values_by_product"][beta_id] == "missing"


@pytest.mark.asyncio
async def test_opportunity_detection_data_quality_and_materializer(
    db_session: AsyncSession,
) -> None:
    seeded = await _seed_analytics_dataset(db_session)
    org_id = seeded["org"].id
    fx = _configured_fx()

    opp_engine = OpportunityDetectionEngine(fx_provider=fx, stale_days=30)
    opp_res = await opp_engine.detect_opportunities(
        db_session,
        organization_id=org_id,
        target_currency="USD",
    )
    types = {o["opportunity_type"] for o in opp_res["opportunities"]}
    assert {
        "repeated_negative_review",
        "price_dispersion",
        "availability_gap",
        "missing_product_feature",
        "regional_catalog_gap",
    }.issubset(types)
    for opp in opp_res["opportunities"]:
        assert opp["supporting_observations"]
        assert any("do not measure customer demand" in lim.lower() for lim in opp["limitations"])

    dq_res = await DataQualityFramework(stale_days=30).evaluate(
        db_session,
        organization_id=org_id,
    )
    assert dq_res["freshness_breakdown"]["stale"] >= 1
    assert dq_res["missing_information"]["missing_price"] == 1
    assert dq_res["missing_information"]["missing_specifications"] >= 1
    assert dq_res["conflicting_sources"]["conflicting_gtin_count"] == 1
    assert "0123456789012" in dq_res["conflicting_sources"]["conflicting_gtins"]

    # Materialize into PostgreSQL Phase 4 tables & verify idempotent refresh
    materializer = AnalyticsMaterializer(fx_provider=fx, stale_days=30)
    counts = await materializer.refresh_for_organization(
        db_session,
        organization_id=org_id,
        execution_id=seeded["execution"].id,
        target_currency="USD",
    )
    assert counts["pricing_snapshots"] >= 2
    assert counts["competitor_benchmarks"] == 2
    assert counts["review_topics"] >= 5
    assert counts["product_comparisons"] == 1
    assert counts["market_opportunities"] >= 4
    assert counts["intelligence_insights"] >= 3

    # Verify rows persisted cleanly across tables
    for model_cls in (
        PricingAnalyticsSnapshot,
        CompetitorBenchmark,
        ReviewTopic,
        ProductFeatureComparison,
        MarketOpportunity,
        IntelligenceInsight,
    ):
        rows = (
            (await db_session.execute(select(model_cls).where(model_cls.organization_id == org_id)))
            .scalars()
            .all()
        )
        assert len(rows) >= 1


@pytest.mark.asyncio
async def test_market_analysis_agent_uses_phase4_intelligence_and_saves_evidence(
    db_session: AsyncSession,
) -> None:
    seeded = await _seed_analytics_dataset(db_session)
    org_id = seeded["org"].id
    execution_id = seeded["execution"].id
    alpha = seeded["prod_alpha"]
    beta = seeded["prod_beta"]

    llm_output = MarketAnalysisOutput(
        executive_summary="AeroBuds Pro shows 56% matched price dispersion across US and DE.",
        insights=[
            MarketInsightCandidate(
                insight_type="pricing_strategy",
                title="Cross-Market Matched Price Gap",
                summary="Matched US listing is below DE converted listing.",
                measured_facts=[
                    "Alpha Gear US latest price is 80.0000 USD; Beta Audio DE is 100.0000 EUR.",
                ],
                interpretations=[
                    "Lower US discounted price may strengthen competitive positioning.",
                ],
                supporting_product_ids=[str(alpha.id), str(beta.id)],
                supporting_price_ids=[],
                evidence_urls=[alpha.source_url, beta.source_url],
                confidence_score=0.87,
                data_limitations=[
                    "Observed prices omit shipping taxes and represent sampled listings only.",
                ],
                countries_covered=["US", "DE"],
                qa_status="verified",
            )
        ],
    )
    settings = Settings(
        agent_worker_enabled=False,
        agent_checkpoint_enabled=False,
        fx_provider_mode="configured",
        fx_rates_json=json.dumps(
            {
                "source": "Test FX",
                "timestamp": "2026-12-14T10:00:00Z",
                "base": "USD",
                "rates": {"USD": "1.0", "EUR": "0.80"},
            }
        ),
    )
    sf = get_session_factory()
    runtime = AgentRuntime(
        tool_ctx=AgentToolContext(
            organization_id=org_id,
            execution_id=execution_id,
            project_id=None,
            user_id=seeded["user"].id,
            session_factory=sf,
            job_manager=JobManager(settings=settings, session_factory=sf),
            settings=settings,
        ),
        model_provider=_MarketScriptProvider(llm_output),
    )
    state = {
        "organization_id": str(org_id),
        "execution_id": str(execution_id),
        "target_countries": ["US", "DE"],
        "max_duration_seconds": 300,
        "max_iterations": 12,
        "iterations_used": 0,
        "total_tokens": 0,
        "max_tokens": 50000,
        "max_cost_usd": "2.00",
        "cost_records": [],
        "discovered_competitors": [
            {"name": "Alpha Gear", "qa_status": QAStatus.VERIFIED.value},
            {"name": "Beta Audio", "qa_status": QAStatus.VERIFIED.value},
        ],
        "product_summaries": [
            {
                "product_id": str(alpha.id),
                "title": alpha.title,
                "qa_status": QAStatus.VERIFIED.value,
            },
            {
                "product_id": str(beta.id),
                "title": beta.title,
                "qa_status": QAStatus.VERIFIED.value,
            },
        ],
        "product_matches": [],
        "pricing_snapshots": [],
        "review_intelligence": {"availability_status": "available"},
        "qa_assessment": {"overall_status": "verified"},
        "evidence_refs": [{"source_url": alpha.source_url}, {"source_url": beta.source_url}],
    }

    result = await run_market_node(state, runtime)  # type: ignore[arg-type]
    assert len(result["market_analysis"]["insights"]) == 1
    persisted = (
        (
            await db_session.execute(
                select(MarketInsight).where(MarketInsight.execution_id == execution_id)
            )
        )
        .scalars()
        .all()
    )
    assert len(persisted) == 1
    assert persisted[0].evidence_urls == [alpha.source_url, beta.source_url]
    assert persisted[0].data_limitations
    assert persisted[0].generated_at is not None
