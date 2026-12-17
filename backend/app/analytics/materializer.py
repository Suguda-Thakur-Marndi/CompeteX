"""Background materializer persisting Phase 4 analytics tables cleanly."""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.analytics.benchmarking import CompetitorBenchmarkingService
from app.analytics.common import ensure_utc
from app.analytics.comparison import ProductComparisonService
from app.analytics.data_quality import DataQualityFramework
from app.analytics.fx_provider import BaseExchangeRateProvider
from app.analytics.opportunities import OpportunityDetectionEngine
from app.analytics.pricing import PricingAnalyticsService
from app.analytics.reviews import ReviewAnalyticsService
from app.models.analytics import (
    CompetitorBenchmark,
    IntelligenceInsight,
    MarketOpportunity,
    PricingAnalyticsSnapshot,
    ProductFeatureComparison,
    ReviewTopic,
)

logger = logging.getLogger(__name__)


class AnalyticsMaterializer:
    """Computes deterministic Phase 4 analytics and persists materialized snapshots."""

    def __init__(
        self,
        *,
        fx_provider: BaseExchangeRateProvider,
        stale_days: int = 30,
    ) -> None:
        self.fx_provider = fx_provider
        self.stale_days = stale_days
        self.pricing = PricingAnalyticsService(fx_provider=fx_provider, stale_days=stale_days)
        self.benchmarks = CompetitorBenchmarkingService(
            fx_provider=fx_provider, stale_days=stale_days
        )
        self.reviews = ReviewAnalyticsService()
        self.comparisons = ProductComparisonService(fx_provider=fx_provider)
        self.opportunities = OpportunityDetectionEngine(
            fx_provider=fx_provider, stale_days=stale_days
        )
        self.quality = DataQualityFramework(stale_days=stale_days)

    async def refresh_for_organization(
        self,
        session: AsyncSession,
        *,
        organization_id: UUID,
        execution_id: UUID | None = None,
        target_currency: str | None = None,
    ) -> dict[str, int]:
        """Recompute and persist organization Phase 4 analytics tables atomically."""
        now = datetime.now(UTC)

        pricing_res = await self.pricing.compute_pricing_analytics(
            session,
            organization_id=organization_id,
            target_currency=target_currency,
            limit=500,
        )
        bench_res = await self.benchmarks.compute_benchmarks(
            session,
            organization_id=organization_id,
            target_currency=target_currency,
            limit=200,
        )
        review_res = await self.reviews.compute_review_analytics(
            session,
            organization_id=organization_id,
            limit=500,
        )
        comp_res = await self.comparisons.compute_comparisons(
            session,
            organization_id=organization_id,
            target_currency=target_currency,
            limit=100,
        )
        opp_res = await self.opportunities.detect_opportunities(
            session,
            organization_id=organization_id,
            target_currency=target_currency,
            limit=200,
        )
        quality_res = await self.quality.evaluate(
            session,
            organization_id=organization_id,
        )

        # Replace materialized snapshots for this org (preserving raw Phase 2 observations)
        for model_cls in (
            PricingAnalyticsSnapshot,
            CompetitorBenchmark,
            ReviewTopic,
            ProductFeatureComparison,
            MarketOpportunity,
            IntelligenceInsight,
        ):
            await session.execute(
                delete(model_cls).where(model_cls.organization_id == organization_id)
            )

        for item in pricing_res["summaries"]:
            session.add(
                PricingAnalyticsSnapshot(
                    organization_id=organization_id,
                    execution_id=execution_id,
                    product_id=UUID(item["product_id"]),
                    competitor_id=(
                        UUID(item["competitor_id"]) if item.get("competitor_id") else None
                    ),
                    market_id=None,
                    match_group_key=item.get("match_group_key"),
                    country_code=item.get("country_code"),
                    currency_code=item["currency_code"],
                    target_currency=item.get("target_currency"),
                    fx_source=item.get("fx_source"),
                    exchange_rate_used=(
                        Decimal(item["exchange_rate_used"])
                        if item.get("exchange_rate_used")
                        else None
                    ),
                    exchange_rate_timestamp=(
                        datetime.fromisoformat(item["exchange_rate_timestamp"])
                        if item.get("exchange_rate_timestamp")
                        else None
                    ),
                    exchange_rate_date=(
                        date.fromisoformat(item["exchange_rate_date"])
                        if item.get("exchange_rate_date")
                        else None
                    ),
                    fx_rate_type=item.get("fx_rate_type"),
                    fx_provider_key=item.get("fx_provider_key"),
                    current_price=Decimal(item["current_price"]),
                    lowest_price=Decimal(item["lowest_price"]),
                    highest_price=Decimal(item["highest_price"]),
                    average_price=Decimal(item["average_price"]),
                    median_price=Decimal(item["median_price"]),
                    price_range=Decimal(item["price_range"]),
                    original_price=(
                        Decimal(item["original_price"]) if item.get("original_price") else None
                    ),
                    discount_percent=(
                        Decimal(item["discount_percent"]) if item.get("discount_percent") else None
                    ),
                    price_change_percent=(
                        Decimal(item["price_change_percent"])
                        if item.get("price_change_percent")
                        else None
                    ),
                    price_index_value=None,
                    observation_count=item["observation_count"],
                    latest_observed_at=datetime.fromisoformat(item["latest_observed_at"]),
                    data_freshness=item["data_freshness"],
                    methodology=pricing_res["methodology"],
                )
            )

        for b in bench_res["benchmarks"]:
            session.add(
                CompetitorBenchmark(
                    organization_id=organization_id,
                    execution_id=execution_id,
                    competitor_id=UUID(b["competitor_id"]),
                    competitor_name=b["competitor_name"],
                    currency_code=b.get("currency_code"),
                    catalog_breadth=b["catalog_breadth"],
                    categories_count=b["categories_count"],
                    variants_count=b["variants_count"],
                    spec_completeness_ratio=Decimal(b["spec_completeness_ratio"]),
                    avg_price=Decimal(b["avg_price"]) if b.get("avg_price") else None,
                    min_price=Decimal(b["min_price"]) if b.get("min_price") else None,
                    max_price=Decimal(b["max_price"]) if b.get("max_price") else None,
                    price_position_rank=b.get("price_position_rank"),
                    price_position_label=b.get("price_position_label"),
                    avg_rating=Decimal(b["avg_rating"]) if b.get("avg_rating") else None,
                    rating_count=b["rating_count"],
                    availability_rate=(
                        Decimal(b["availability_rate"]) if b.get("availability_rate") else None
                    ),
                    countries_covered=b["countries_covered"],
                    historical_price_changes=b["historical_price_changes"],
                    benchmark_payload={
                        "categories": b["categories"],
                        "specification_keys": b["specification_keys"],
                        "product_ids": b["product_ids"],
                    },
                    latest_observed_at=(
                        datetime.fromisoformat(b["latest_observed_at"])
                        if b.get("latest_observed_at")
                        else None
                    ),
                )
            )

        for t in review_res["topics"]:
            session.add(
                ReviewTopic(
                    organization_id=organization_id,
                    execution_id=execution_id,
                    product_id=(
                        UUID(t["product_ids"][0]) if len(t.get("product_ids") or []) == 1 else None
                    ),
                    competitor_id=(
                        UUID(t["competitor_ids"][0])
                        if len(t.get("competitor_ids") or []) == 1
                        else None
                    ),
                    topic_key=t["topic_key"],
                    topic_label=t["topic_label"],
                    mention_count=t["mention_count"],
                    positive_count=t["positive_count"],
                    neutral_count=t["neutral_count"],
                    negative_count=t["negative_count"],
                    is_feature_request=t["is_feature_request"],
                    is_repeated_complaint=t["is_repeated_complaint"],
                    avg_rating=(
                        Decimal(str(t["avg_rating"])) if t.get("avg_rating") is not None else None
                    ),
                    sample_excerpts=t["sample_excerpts"],
                    source_urls=t["source_urls"],
                )
            )

        for cmp_row in comp_res["comparisons"]:
            session.add(
                ProductFeatureComparison(
                    organization_id=organization_id,
                    execution_id=execution_id,
                    comparison_key=cmp_row["comparison_key"],
                    title=cmp_row["title"],
                    product_ids=[p["product_id"] for p in cmp_row["products"]],
                    shared_attributes=cmp_row["shared_attributes"],
                    differing_attributes=cmp_row["differing_attributes"],
                    missing_attributes_by_product=cmp_row["missing_attributes_by_product"],
                    comparison_rows=cmp_row["attribute_rows"],
                    methodology=comp_res["methodology"],
                )
            )

        for opp in opp_res["opportunities"]:
            session.add(
                MarketOpportunity(
                    organization_id=organization_id,
                    execution_id=execution_id,
                    opportunity_type=opp["opportunity_type"],
                    title=opp["title"],
                    description=opp["description"],
                    country_code=opp.get("country_code"),
                    confidence_score=Decimal(str(round(float(opp["confidence_score"]), 3))),
                    data_freshness=opp["data_freshness"],
                    supporting_observations=opp["supporting_observations"],
                    competitor_references=opp["competitor_references"],
                    product_references=opp["product_references"],
                    evidence_urls=opp["evidence_urls"],
                    limitations=opp["limitations"],
                    observed_at=(
                        ensure_utc(datetime.fromisoformat(opp["observed_at"]))
                        if opp.get("observed_at")
                        else None
                    ),
                )
            )

        # Deterministic IntelligenceInsight summary anchored directly in measured metrics
        insights_created = _build_deterministic_insights(
            organization_id=organization_id,
            execution_id=execution_id,
            pricing_res=pricing_res,
            bench_res=bench_res,
            review_res=review_res,
            opp_res=opp_res,
            quality_res=quality_res,
            now=now,
        )
        for ins in insights_created:
            session.add(ins)

        await session.commit()
        return {
            "pricing_snapshots": len(pricing_res["summaries"]),
            "competitor_benchmarks": len(bench_res["benchmarks"]),
            "review_topics": len(review_res["topics"]),
            "product_comparisons": len(comp_res["comparisons"]),
            "market_opportunities": len(opp_res["opportunities"]),
            "intelligence_insights": len(insights_created),
        }


def _build_deterministic_insights(
    *,
    organization_id: UUID,
    execution_id: UUID | None,
    pricing_res: dict[str, Any],
    bench_res: dict[str, Any],
    review_res: dict[str, Any],
    opp_res: dict[str, Any],
    quality_res: dict[str, Any],
    now: datetime,
) -> list[IntelligenceInsight]:
    created: list[IntelligenceInsight] = []

    if bench_res["benchmarks"]:
        top_b = bench_res["benchmarks"][0]
        created.append(
            IntelligenceInsight(
                organization_id=organization_id,
                execution_id=execution_id,
                insight_type="positioning",
                title=f"Competitor Catalog Benchmark: {top_b['competitor_name']}",
                summary=(
                    f"{top_b['competitor_name']} has {top_b['catalog_breadth']} product(s) "
                    f"across {top_b['categories_count']} category group(s)."
                ),
                measured_facts=[
                    f"Catalog breadth: {top_b['catalog_breadth']} product(s)",
                    f"Variants recorded: {top_b['variants_count']}",
                    f"Countries observed: {', '.join(top_b['countries_covered']) or 'unspecified'}",
                ],
                interpretations=[
                    "Reflects source coverage; higher SKU count never implies higher sales."
                ],
                supporting_evidence_refs=[
                    {"product_id": pid} for pid in top_b.get("product_ids", [])[:5]
                ],
                confidence_score=Decimal("0.850"),
                data_limitations=bench_res["limitations"],
                countries_covered=top_b["countries_covered"],
                generated_at=now,
                quality_status="verified",
            )
        )

    if pricing_res["competitor_differences"]:
        diff = pricing_res["competitor_differences"][0]
        created.append(
            IntelligenceInsight(
                organization_id=organization_id,
                execution_id=execution_id,
                insight_type="pricing_strategy",
                title=f"Verified Price Spread: {diff['spread_percent']}% ({diff['currency_code']})",
                summary=(
                    f"Matched offerings span {diff['lowest_price']} to {diff['highest_price']} "
                    f"{diff['currency_code']}."
                ),
                measured_facts=[
                    (
                        f"Lowest price: {diff['lowest_price']} {diff['currency_code']} "
                        f"({diff.get('lowest_competitor') or 'seller'})"
                    ),
                    (
                        f"Highest price: {diff['highest_price']} {diff['currency_code']} "
                        f"({diff.get('highest_competitor') or 'seller'})"
                    ),
                ],
                interpretations=[
                    "Price dispersion across identical GTIN/SKU matches reflects "
                    "observed margin or promotional positioning differences."
                ],
                supporting_evidence_refs=[
                    {"product_id": diff["lowest_product_id"]},
                    {"product_id": diff["highest_product_id"]},
                ],
                confidence_score=Decimal("0.880"),
                data_limitations=[
                    "Computed strictly over validated matches; uncollected shipping may apply."
                ],
                countries_covered=[],
                generated_at=now,
                quality_status="verified",
            )
        )

    if review_res["total_reviews"] > 0:
        created.append(
            IntelligenceInsight(
                organization_id=organization_id,
                execution_id=execution_id,
                insight_type="complaint_summary",
                title=f"Customer Feedback Telemetry ({review_res['total_reviews']} reviews)",
                summary=(
                    f"Sentiment: {review_res['sentiment_distribution']['positive']} positive, "
                    f"{review_res['sentiment_distribution']['neutral']} neutral, "
                    f"{review_res['sentiment_distribution']['negative']} negative."
                ),
                measured_facts=[
                    f"Total observations: {review_res['total_reviews']}",
                    (
                        f"Average rating: {review_res['average_rating']}"
                        if review_res["average_rating"] is not None
                        else "Average rating: n/a"
                    ),
                ],
                interpretations=[
                    "Repeated negative topic counts signal priority product or support issues."
                ],
                supporting_evidence_refs=[],
                confidence_score=Decimal("0.800"),
                data_limitations=review_res["limitations"],
                countries_covered=[],
                generated_at=now,
                quality_status="verified",
            )
        )

    if opp_res["opportunities"]:
        top_opp = opp_res["opportunities"][0]
        created.append(
            IntelligenceInsight(
                organization_id=organization_id,
                execution_id=execution_id,
                insight_type="opportunity",
                title=top_opp["title"],
                summary=top_opp["description"],
                measured_facts=top_opp["supporting_observations"] or [top_opp["description"]],
                interpretations=[
                    "Candidate market positioning opportunity derived from deterministic gap rules."
                ],
                supporting_evidence_refs=top_opp["product_references"][:5],
                confidence_score=Decimal(str(round(float(top_opp["confidence_score"]), 3))),
                data_limitations=top_opp["limitations"],
                countries_covered=[top_opp["country_code"]] if top_opp.get("country_code") else [],
                generated_at=now,
                quality_status="verified",
            )
        )

    # Always publish a transparent data quality & coverage audit insight when any products exist
    if quality_res["observation_counts"]["products"] > 0:
        created.append(
            IntelligenceInsight(
                organization_id=organization_id,
                execution_id=execution_id,
                insight_type="quality_summary",
                title=f"Data Quality Tier: {quality_res['trust_tier'].upper()}",
                summary=(
                    f"Composite trust score {quality_res['overall_trust_score']} across "
                    f"{quality_res['observation_counts']['products']} product(s) and "
                    f"{quality_res['observation_counts']['price_observations']} price obs."
                ),
                measured_facts=[
                    f"Freshness breakdown: {quality_res['freshness_breakdown']}",
                    (
                        "Missing specifications: "
                        f"{quality_res['missing_information']['missing_specifications']}"
                    ),
                ],
                interpretations=[
                    "Use trust components to prioritize source enrichment before pricing decisions."
                ],
                supporting_evidence_refs=[],
                confidence_score=Decimal("0.950"),
                data_limitations=quality_res["limitations"],
                countries_covered=[],
                generated_at=now,
                quality_status="verified",
            )
        )

    return created
