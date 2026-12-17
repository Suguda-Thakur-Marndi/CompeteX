"""Top-level deterministic orchestrator for Phase 6 Strategic Intelligence."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.agents.llm.provider import BaseModelProvider
from app.analytics.benchmarking import CompetitorBenchmarkingService
from app.analytics.common import ensure_utc
from app.analytics.data_quality import DataQualityFramework
from app.analytics.fx_provider import BaseExchangeRateProvider
from app.analytics.pricing import PricingAnalyticsService
from app.analytics.reviews import ReviewAnalyticsService
from app.core.config import Settings
from app.models.monitoring import DetectedChange
from app.models.product import Product
from app.strategic_intelligence.competitor_analysis import CompetitorStrategyAnalyzer
from app.strategic_intelligence.confidence import compute_evidence_confidence
from app.strategic_intelligence.customer_opportunity import CustomerNeedsAnalyzer
from app.strategic_intelligence.interpreter import StrategicInterpreter
from app.strategic_intelligence.market_opportunity import MarketOpportunitySynthesizer
from app.strategic_intelligence.pricing_strategy import PricingStrategyAnalyzer
from app.strategic_intelligence.product_positioning import ProductPositioningAnalyzer
from app.strategic_intelligence.recommendation_engine import StrategicRecommendationEngine
from app.strategic_intelligence.schemas import StrategicSynthesisBundle

STRATEGIC_ENGINE_METHODOLOGY = (
    "Verified Data -> Deterministic Phase 4 Analytics + Phase 5 Monitoring Signals -> "
    "Modules B-E (Competitors, Pricing, Tri-State Positioning, Customer Needs) -> "
    "Evidence-Weighted Recommendation Engine -> Bounded AI Narrative."
)


class StrategicIntelligenceEngine:
    """Executes deterministic competitive strategy synthesis with optional AI interpretation."""

    def __init__(
        self,
        *,
        settings: Settings,
        fx_provider: BaseExchangeRateProvider,
        model_provider: BaseModelProvider | None = None,
    ) -> None:
        self.settings = settings
        self.fx_provider = fx_provider
        self.stale_days = settings.analytics_stale_days

        self.pricing_service = PricingAnalyticsService(
            fx_provider=fx_provider, stale_days=self.stale_days
        )
        self.benchmark_service = CompetitorBenchmarkingService(
            fx_provider=fx_provider, stale_days=self.stale_days
        )
        self.review_service = ReviewAnalyticsService()
        self.quality_framework = DataQualityFramework(stale_days=self.stale_days)

        self.competitor_analyzer = CompetitorStrategyAnalyzer(
            fx_provider=fx_provider, stale_days=self.stale_days
        )
        self.pricing_analyzer = PricingStrategyAnalyzer(
            fx_provider=fx_provider, stale_days=self.stale_days
        )
        self.positioning_analyzer = ProductPositioningAnalyzer(stale_days=self.stale_days)
        self.customer_analyzer = CustomerNeedsAnalyzer(
            min_reviews_threshold=settings.strategic_min_reviews_threshold,
            stale_days=self.stale_days,
        )
        self.market_synthesizer = MarketOpportunitySynthesizer(
            fx_provider=fx_provider, stale_days=self.stale_days
        )
        self.recommendation_engine = StrategicRecommendationEngine()
        self.interpreter = StrategicInterpreter(settings=settings, model_provider=model_provider)

    async def synthesize(
        self,
        session: AsyncSession,
        *,
        organization_id: UUID,
        country_code: str | None = None,
        target_currency: str | None = None,
        window_days: int | None = None,
        include_ai_interpretation: bool = True,
    ) -> StrategicSynthesisBundle:
        """Compute full Phase 6 synthesis bundle cleanly in one coordinated pass."""
        eff_window = window_days or self.settings.strategic_default_window_days
        norm_country = country_code.strip().upper() if country_code else None
        norm_curr = target_currency.strip().upper() if target_currency else None
        now = datetime.now(UTC)
        since = now - timedelta(days=max(1, eff_window))

        prod_stmt = (
            select(Product)
            .options(
                selectinload(Product.competitor),
                selectinload(Product.market),
                selectinload(Product.source),
                selectinload(Product.variants),
            )
            .where(Product.organization_id == organization_id)
        )
        products = list((await session.execute(prod_stmt)).scalars().all())
        if norm_country:
            products = [
                p
                for p in products
                if p.market and p.market.country_code.strip().upper() == norm_country
            ]

        chg_stmt = select(DetectedChange).where(
            DetectedChange.organization_id == organization_id,
            DetectedChange.verification_status == "verified",
            DetectedChange.detected_at >= since,
        )
        recent_changes = list((await session.execute(chg_stmt)).scalars().all())

        # Shared Phase 4 computations executed once cleanly
        pricing_data = await self.pricing_service.compute_pricing_analytics(
            session,
            organization_id=organization_id,
            country_code=norm_country,
            target_currency=norm_curr,
            limit=500,
        )
        bench_data = await self.benchmark_service.compute_benchmarks(
            session,
            organization_id=organization_id,
            country_code=norm_country,
            target_currency=norm_curr,
            limit=200,
        )
        review_data = await self.review_service.compute_review_analytics(
            session,
            organization_id=organization_id,
            country_code=norm_country,
            limit=500,
        )
        quality_data = await self.quality_framework.evaluate(
            session,
            organization_id=organization_id,
        )

        competitors = await self.competitor_analyzer.analyze(
            session,
            organization_id=organization_id,
            products=products,
            country_code=norm_country,
            target_currency=norm_curr,
            window_days=eff_window,
            precomputed_benchmarks=bench_data,
            precomputed_pricing=pricing_data,
            precomputed_reviews=review_data,
            recent_changes=recent_changes,
        )

        pricing_strategies = await self.pricing_analyzer.analyze(
            session,
            organization_id=organization_id,
            products=products,
            country_code=norm_country,
            target_currency=norm_curr,
            window_days=eff_window,
            precomputed_pricing=pricing_data,
            recent_changes=recent_changes,
        )

        customer_needs = await self.customer_analyzer.analyze(
            session,
            organization_id=organization_id,
            products=products,
            country_code=norm_country,
            precomputed_reviews=review_data,
        )

        product_positioning = await self.positioning_analyzer.analyze(
            session,
            organization_id=organization_id,
            products=products,
            customer_needs=customer_needs,
        )

        market_opportunities = await self.market_synthesizer.synthesize(
            session,
            organization_id=organization_id,
            country_code=norm_country,
            target_currency=norm_curr,
            window_days=eff_window,
            recent_changes=recent_changes,
        )

        recommendations = self.recommendation_engine.generate(
            competitors=competitors,
            pricing_strategies=pricing_strategies,
            product_positioning=product_positioning,
            customer_needs=customer_needs,
            market_opportunities=market_opportunities,
            data_quality=quality_data,
        )

        interpretation = await self.interpreter.interpret(
            competitors=competitors,
            pricing_strategies=pricing_strategies,
            product_positioning=product_positioning,
            customer_needs=customer_needs,
            market_opportunities=market_opportunities,
            recommendations=recommendations,
            use_ai=include_ai_interpretation,
        )

        if interpretation.customer_needs_narrative:
            customer_needs.narrative_summary = interpretation.customer_needs_narrative
            customer_needs.summary_source = "ai_grounded_summary"

        for rec in recommendations:
            if rec.recommendation_key in interpretation.rationales_by_key:
                rec.ai_rationale = interpretation.rationales_by_key[rec.recommendation_key]

        # Overall confidence reflects observed sample, trust score, and verified matches
        source_ids = {p.source_id for p in products}
        obs_counts: dict[str, Any] = quality_data.get("observation_counts") or {}
        validated_matches = int(obs_counts.get("product_matches_validated") or 0)
        conflicts = int(
            (quality_data.get("conflicting_sources") or {}).get("conflicting_gtin_count") or 0
        )

        global_limitations: list[str] = [
            "All strategic recommendations represent decision support derived from collected "
            "observations; no market share, sales volume, or profitability is inferred.",
        ]
        if customer_needs.availability_status in ("unavailable", "insufficient_data"):
            global_limitations.append(
                f"Customer review needs status: {customer_needs.availability_status} "
                f"({customer_needs.unavailable_reason})."
            )
        if interpretation.fallback_note:
            global_limitations.append(interpretation.fallback_note)
        for q_lim in quality_data.get("limitations") or []:
            if q_lim not in global_limitations:
                global_limitations.append(str(q_lim))

        overall_conf = compute_evidence_confidence(
            sample_count=len(products) + len(pricing_strategies),
            target_sample_count=8,
            match_confidence=Decimal("0.88") if validated_matches > 0 else None,
            observed_timestamps=[ensure_utc(p.collected_at) for p in products],
            source_count=len(source_ids),
            has_conflicts=conflicts > 0,
            stale_days=self.stale_days,
            extra_limitations=global_limitations,
            now=now,
        )

        return StrategicSynthesisBundle(
            organization_id=organization_id,
            country_code=norm_country,
            target_currency=norm_curr,
            window_days=eff_window,
            generated_at=now,
            executive_summary=interpretation.executive_summary,
            ai_used=interpretation.ai_used,
            ai_provider=interpretation.ai_provider,
            ai_model=interpretation.ai_model,
            overall_confidence=overall_conf,
            competitor_profiles=competitors,
            pricing_strategies=pricing_strategies,
            product_positioning=product_positioning,
            customer_needs=customer_needs,
            market_opportunities=market_opportunities,
            recommendations=recommendations,
            data_quality=quality_data,
            limitations=list(dict.fromkeys(overall_conf.limiting_factors)),
            methodology=STRATEGIC_ENGINE_METHODOLOGY,
        )
