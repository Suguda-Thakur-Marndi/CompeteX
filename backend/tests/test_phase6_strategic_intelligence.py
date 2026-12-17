"""Deterministic unit tests for Phase 6 strategic intelligence modules and AI guards."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from io import BytesIO
from typing import Any
from uuid import uuid4

import pytest
from app.agents.llm.provider import (
    BaseModelProvider,
    ModelCallUsage,
    ModelProviderError,
    StructuredModelResponse,
)
from app.core.config import Settings
from app.models.price_observation import PriceObservation
from app.models.product import Product
from app.models.research_source import ResearchSource
from app.models.strategic_intelligence import (
    ConfidenceTier,
    FeaturePresenceState,
    RecommendationPriority,
    StrategyPosture,
)
from app.strategic_intelligence.confidence import compute_evidence_confidence
from app.strategic_intelligence.customer_opportunity import CustomerNeedsAnalyzer
from app.strategic_intelligence.evidence import redact_pii
from app.strategic_intelligence.interpreter import (
    StrategicBriefLLMOutput,
    StrategicInterpreter,
)
from app.strategic_intelligence.pdf_renderer import ExecutivePdfRenderer
from app.strategic_intelligence.pricing_strategy import (
    _compute_trend,
    _compute_volatility,
    _select_strategy_posture,
)
from app.strategic_intelligence.product_positioning import _resolve_product_tri_state
from app.strategic_intelligence.recommendation_engine import StrategicRecommendationEngine
from app.strategic_intelligence.report_generator import ExecutiveReportGenerator
from app.strategic_intelligence.schemas import (
    CompetitorIndicatorItem,
    CompetitorStrategyProfileOut,
    CustomerNeedsReportOut,
    EvidenceItem,
    ExecutiveReportOut,
    MarketOpportunitySignalOut,
    PricingStrategyItemOut,
    ProductPositioningOut,
    StrategicSynthesisBundle,
    UnobservedIndicatorItem,
)
from pydantic import BaseModel
from pypdf import PdfReader


class _StubModelProvider(BaseModelProvider):
    """Test double either returning structured output or raising ModelProviderError."""

    def __init__(
        self,
        *,
        output: StrategicBriefLLMOutput | None = None,
        error: ModelProviderError | None = None,
    ) -> None:
        self._output = output
        self._error = error

    def resolve_provider_and_model(
        self,
        *,
        provider_override: str | None = None,
        model_override: str | None = None,
    ) -> tuple[str, str]:
        return (provider_override or "openai", model_override or "gpt-4o-mini")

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
        assert schema is StrategicBriefLLMOutput
        if self._error is not None:
            raise self._error
        assert self._output is not None
        return StructuredModelResponse(
            parsed=self._output,
            usage=ModelCallUsage(
                provider="openai",
                model_name="gpt-4o-mini",
                prompt_tokens=100,
                completion_tokens=40,
                total_tokens=140,
                estimated_cost_usd=Decimal("0.000100"),
                latency_ms=42,
            ),
        )


def test_pricing_volatility_trend_and_posture_selection() -> None:
    cv, vol_status = _compute_volatility([Decimal("100.00"), Decimal("100.00"), Decimal("101.00")])
    assert cv is not None and vol_status == "stable"

    trend_pct, direction = _compute_trend([Decimal("100.00"), Decimal("120.00")])
    assert trend_pct == Decimal("20.00")
    assert direction == "rising"

    # Large discount triggers investigation before autonomous price cut
    posture_disc, _ = _select_strategy_posture(
        current_amt=Decimal("70.00"),
        currency="USD",
        peer_count=3,
        peer_min=Decimal("70.00"),
        peer_med=Decimal("95.00"),
        peer_max=Decimal("105.00"),
        latest_disc=Decimal("30.00"),
        trend_pct=Decimal("-10.00"),
        regional_spread=None,
        peer_disc_high=False,
        has_recent_discount_event=False,
        availability="in_stock",
    )
    assert posture_disc == StrategyPosture.INVESTIGATE_LARGE_DISCOUNT

    # Overpriced vs validated peer median >= 10%
    posture_over, _ = _select_strategy_posture(
        current_amt=Decimal("130.00"),
        currency="USD",
        peer_count=3,
        peer_min=Decimal("100.00"),
        peer_med=Decimal("110.00"),
        peer_max=Decimal("130.00"),
        latest_disc=None,
        trend_pct=Decimal("0.00"),
        regional_spread=None,
        peer_disc_high=False,
        has_recent_discount_event=False,
        availability="in_stock",
    )
    assert posture_over == StrategyPosture.CONSIDER_PRICE_REDUCTION

    # Underpriced vs validated peer median <= -12%
    posture_under, _ = _select_strategy_posture(
        current_amt=Decimal("80.00"),
        currency="USD",
        peer_count=3,
        peer_min=Decimal("80.00"),
        peer_med=Decimal("100.00"),
        peer_max=Decimal("110.00"),
        latest_disc=None,
        trend_pct=Decimal("2.00"),
        regional_spread=None,
        peer_disc_high=False,
        has_recent_discount_event=False,
        availability="in_stock",
    )
    assert posture_under == StrategyPosture.CONSIDER_PRICE_INCREASE


def test_tri_state_attribute_classification_never_treats_omitted_as_absent() -> None:
    now = datetime.now(UTC)
    src = ResearchSource(
        id=uuid4(),
        source_key="shopify_json",
        name="Shopify",
        source_type="api",
        base_url="https://store.example",
        supported_countries=["US"],
        is_active=True,
    )
    prod = Product(
        id=uuid4(),
        organization_id=uuid4(),
        source_id=src.id,
        external_id="sku-1",
        title="Studio Monitor Headphones",
        product_url="https://store.example/p1",
        source_url="https://store.example/p1",
        collected_at=now,
        specifications={
            "warranty": "2 Years",
            "bluetooth": False,
            "materials": "Aluminum",
            "explicitly_absent_features": ["Wireless Charging Case"],
        },
        raw_attributes={},
    )
    resolved = _resolve_product_tri_state(
        prod,
        warranty="2 Years",
        rating_val=None,  # Rating omitted in source metadata!
    )
    assert resolved["core:warranty"].state == FeaturePresenceState.PRESENT
    assert resolved["spec:bluetooth"].state == FeaturePresenceState.EXPLICITLY_ABSENT
    assert (
        resolved["feature:wireless charging case"].state == FeaturePresenceState.EXPLICITLY_ABSENT
    )
    # Omitted rating must remain UNKNOWN_NOT_OBSERVED, NEVER EXPLICITLY_ABSENT
    assert resolved["core:rating"].state == FeaturePresenceState.UNKNOWN_NOT_OBSERVED
    assert resolved["core:availability"].state == FeaturePresenceState.UNKNOWN_NOT_OBSERVED


def test_pii_redaction_and_confidence_missing_data_handling() -> None:
    cleaned = redact_pii(
        "Contact jane.doe@example.com or +1 415 555 0199 regarding sk-1234567890secret"
    )
    assert "jane.doe@example.com" not in cleaned
    assert "415 555 0199" not in cleaned
    assert "sk-1234567890secret" not in cleaned

    low_conf = compute_evidence_confidence(
        sample_count=1,
        target_sample_count=5,
        match_confidence=None,
        observed_timestamps=[datetime.now(UTC) - timedelta(days=45)],
        source_count=1,
        stale_days=30,
    )
    assert low_conf.tier in (ConfidenceTier.LOW, ConfidenceTier.INSUFFICIENT)
    assert any("exceed" in factor for factor in low_conf.limiting_factors)


@pytest.mark.asyncio
async def test_customer_needs_prioritizes_recurring_complaint_over_unmet_need() -> None:
    now = datetime.now(UTC).isoformat()
    analyzer = CustomerNeedsAnalyzer(min_reviews_threshold=3)
    report = await analyzer.analyze(
        None,  # type: ignore[arg-type]
        organization_id=uuid4(),
        products=[],
        precomputed_reviews={
            "total_reviews": 3,
            "authorized_sources_checked": ["shopify_json"],
            "observations": [
                {
                    "product_id": "p1",
                    "product_title": "Mic A",
                    "review_text": "Battery drains fast, wish it held charge longer.",
                    "sentiment": "negative",
                    "source_key": "shopify_json",
                    "published_at": now,
                },
                {
                    "product_id": "p1",
                    "product_title": "Mic A",
                    "review_text": "Battery life died after two hours.",
                    "sentiment": "negative",
                    "source_key": "shopify_json",
                    "published_at": now,
                },
                {
                    "product_id": "p1",
                    "product_title": "Mic A",
                    "review_text": "Packaging box was slightly torn, wish seal was stronger.",
                    "sentiment": "negative",
                    "source_key": "shopify_json",
                    "published_at": now,
                },
            ],
        },
    )
    assert report.availability_status == "available"
    assert any(item.category == "battery_life" for item in report.recurring_complaints)
    assert any(item.category == "packaging" for item in report.unmet_needs)


@pytest.mark.asyncio
async def test_interpreter_rejects_market_share_hallucination_and_falls_back_on_error() -> None:
    settings = Settings(jwt_secret_key="test-jwt-secret-key-at-least-32-chars")
    conf = compute_evidence_confidence(
        sample_count=3,
        observed_timestamps=[datetime.now(UTC)],
        source_count=2,
    )
    comp = CompetitorStrategyProfileOut(
        competitor_id=str(uuid4()),
        competitor_name="Audio Rival",
        unobserved_indicators=[
            UnobservedIndicatorItem(
                dimension="shipping_terms",
                reason="missing",
                note="Excluded from scoring",
            )
        ],
        confidence=conf,
        methodology="Module B",
    )
    needs = CustomerNeedsReportOut(
        availability_status="insufficient_data",
        unavailable_reason="Only 1 written review observed.",
        minimum_sample_threshold=3,
        total_verified_reviews=1,
        text_reviews_count=1,
        sample_size_limitation="1 review observed.",
        methodology="Module E",
    )
    recs = StrategicRecommendationEngine().generate(
        competitors=[comp],
        pricing_strategies=[],
        product_positioning=[],
        customer_needs=needs,
        market_opportunities=[],
    )
    assert any(r.action_type == "expand_authorized_review_sources" for r in recs)

    # Case 1: LLM fabricates market share claim -> interpreter strips fabricated narrative
    hallucinating_provider = _StubModelProvider(
        output=StrategicBriefLLMOutput(
            executive_summary="Competitor holds 42% market share with estimated revenue of $10M.",
            customer_needs_narrative="Buyers love everything.",
            recommendation_rationales=[],
        )
    )
    interp = StrategicInterpreter(settings=settings, model_provider=hallucinating_provider)
    outcome = await interp.interpret(
        competitors=[comp],
        pricing_strategies=[],
        product_positioning=[],
        customer_needs=needs,
        market_opportunities=[],
        recommendations=recs,
        use_ai=True,
    )
    assert "42% market share" not in outcome.executive_summary
    assert outcome.customer_needs_narrative is None  # Blocked when customer_needs insufficient

    # Case 2: Model provider error -> clean deterministic fallback
    failing_provider = _StubModelProvider(
        error=ModelProviderError("Quota exceeded", code="MODEL_QUOTA", status_code=429)
    )
    interp_fail = StrategicInterpreter(settings=settings, model_provider=failing_provider)
    outcome_fail = await interp_fail.interpret(
        competitors=[comp],
        pricing_strategies=[],
        product_positioning=[],
        customer_needs=needs,
        market_opportunities=[],
        recommendations=recs,
        use_ai=True,
    )
    assert outcome_fail.ai_used is False
    assert outcome_fail.fallback_note is not None
    assert "Evaluated 1 competitor profile(s)" in outcome_fail.executive_summary


def test_executive_report_generator_escapes_html_and_emits_evidence() -> None:
    now = datetime.now(UTC)
    conf = compute_evidence_confidence(sample_count=4, observed_timestamps=[now], source_count=2)
    needs = CustomerNeedsReportOut(
        availability_status="unavailable",
        unavailable_reason="No reviews",
        minimum_sample_threshold=3,
        total_verified_reviews=0,
        text_reviews_count=0,
        sample_size_limitation="0 reviews.",
        methodology="Module E",
    )
    bundle = StrategicSynthesisBundle(
        organization_id=uuid4(),
        country_code="US",
        target_currency="USD",
        window_days=30,
        generated_at=now,
        executive_summary="Brief with <script>alert(1)</script> safety check.",
        overall_confidence=conf,
        customer_needs=needs,
        limitations=["Sample limit applied."],
        methodology="Deterministic",
    )
    gen = ExecutiveReportGenerator()
    built = gen.build(bundle, title="Executive Brief <US>")
    assert "# Executive Brief <US>" in built["markdown_content"]
    html_out = gen.render_html(
        title=built["title"],
        markdown_content=built["markdown_content"],
        executive_summary=bundle.executive_summary,
    )
    assert "<script>" not in html_out
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html_out
    # Avoid unused import warning checks cleanly
    _ = PriceObservation
    _ = PricingStrategyItemOut
    _ = ProductPositioningOut
    _ = RecommendationPriority


def test_executive_pdf_renderer_generates_openable_multi_section_pdf() -> None:
    now = datetime.now(UTC)
    conf = compute_evidence_confidence(sample_count=5, observed_timestamps=[now], source_count=2)
    comp = CompetitorStrategyProfileOut(
        competitor_id=str(uuid4()),
        competitor_name="Veloce Gear & Co",
        strengths=[
            CompetitorIndicatorItem(
                dimension="price_competitiveness",
                claim="Lowest verified matched price across US listings.",
                measured_value="1/1 wins",
                comparison_context="GTIN match",
            )
        ],
        unobserved_indicators=[
            UnobservedIndicatorItem(
                dimension="shipping_terms",
                reason="missing",
                note="Shipping metadata not provided.",
            )
        ],
        confidence=conf,
        methodology="Module B",
    )
    ps = PricingStrategyItemOut(
        product_id=str(uuid4()),
        product_title="Studio Condenser <USB-C>",
        competitor_id=comp.competitor_id,
        competitor_name=comp.competitor_name,
        strategy_type=StrategyPosture.CONSIDER_PRICE_REDUCTION,
        current_observed_price="165.0000",
        comparison_median_price="125.0000",
        peer_count=2,
        currency_code="USD",
        suggested_price_low="115.0000",
        suggested_price_high="125.0000",
        volatility_status="stable",
        trend_direction="rising",
        historical_window_days=30,
        rationale="Priced above validated peer median.",
        confidence=conf,
        evidence_refs=[
            EvidenceItem(
                entity_type="price_observation",
                entity_id="obs-1",
                label="Observed 165.00 USD",
                source_url="https://veloce.example/mic",
            )
        ],
        methodology="Module C",
    )
    needs = CustomerNeedsReportOut(
        availability_status="insufficient_data",
        unavailable_reason="Only 1 written review collected (threshold: 3).",
        minimum_sample_threshold=3,
        total_verified_reviews=1,
        text_reviews_count=1,
        sample_size_limitation="Sample of 1 review does not represent all customers.",
        methodology="Module E",
    )
    opp = MarketOpportunitySignalOut(
        opportunity_key="opp-1",
        opportunity_type="price_dispersion",
        title="Cross-Competitor Price Spread",
        description="Verified matched listings diverge by 32%.",
        country_code="US",
        freshness="fresh",
        signal_sources=["phase4_opportunity_engine"],
        confidence=conf,
        limitations=["Supply-side signal only."],
    )
    recs = StrategicRecommendationEngine().generate(
        competitors=[comp],
        pricing_strategies=[ps],
        product_positioning=[],
        customer_needs=needs,
        market_opportunities=[opp],
    )
    bundle = StrategicSynthesisBundle(
        organization_id=uuid4(),
        country_code="US",
        target_currency="USD",
        window_days=30,
        generated_at=now,
        executive_summary="Evaluated Veloce Gear & Co across matched USB-C audio SKUs.",
        overall_confidence=conf,
        competitor_profiles=[comp],
        pricing_strategies=[ps],
        customer_needs=needs,
        market_opportunities=[opp],
        recommendations=recs,
        data_quality={"overall_trust_score": "0.8600", "trust_tier": "high"},
        limitations=["Reflects collected US observations only."],
        methodology="Deterministic Phase 6 Engine",
    )
    built = ExecutiveReportGenerator().build(bundle, title="Q1 Executive Brief <US & Global>")
    report_out = ExecutiveReportOut(
        id=uuid4(),
        organization_id=bundle.organization_id,
        title=built["title"],
        report_type=built["report_type"],
        country_code="US",
        target_currency="USD",
        window_days=30,
        executive_summary=bundle.executive_summary,
        ai_enhanced=False,
        overall_confidence=conf.score,
        sections=built["sections"],
        markdown_content=built["markdown_content"],
        evidence_refs=[EvidenceItem.model_validate(e) for e in built["evidence_refs"]],
        limitations=bundle.limitations,
        methodology=bundle.methodology,
        generated_at=now,
    )

    pdf_bytes = ExecutivePdfRenderer().render(report_out)
    assert pdf_bytes.startswith(b"%PDF-")

    reader = PdfReader(BytesIO(pdf_bytes))
    assert len(reader.pages) >= 1
    extracted = "\n".join((page.extract_text() or "") for page in reader.pages)
    assert "Q1 Executive Brief <US & Global>" in extracted
    assert "Executive Summary" in extracted
    assert "Competitor Strengths & Weaknesses" in extracted
    assert "Pricing Intelligence" in extracted
    assert "Product Positioning" in extracted
    assert "Customer Needs" in extracted
    assert "Strategic Recommendations" in extracted
    assert "Verified Evidence References" in extracted
    assert "https://veloce.example/mic" in extracted
    assert f"Page 1 of {len(reader.pages)}" in extracted
