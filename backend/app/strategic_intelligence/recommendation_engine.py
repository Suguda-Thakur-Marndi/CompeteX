"""Deterministic Strategic Recommendation Engine synthesizing Modules B–E and Market Gaps."""

from __future__ import annotations

import hashlib
from decimal import Decimal

from app.models.strategic_intelligence import (
    RecommendationCategory,
    RecommendationPriority,
    RecommendationStatus,
    StrategyPosture,
)
from app.strategic_intelligence.confidence import (
    CONFIDENCE_METHODOLOGY,
    compute_evidence_confidence,
)
from app.strategic_intelligence.schemas import (
    CompetitorStrategyProfileOut,
    CustomerNeedsReportOut,
    MarketOpportunitySignalOut,
    PricingStrategyItemOut,
    ProductPositioningOut,
    StrategicRecommendationOut,
)

RECOMMENDATION_METHODOLOGY = (
    "Prioritizes strategic actions deterministically by combining verified disparity magnitude, "
    "evidence confidence tier, and signal category urgency (0–100 priority_score). Strictly "
    "withholds ungrounded ROI, sales volume, or market-share promises."
)


class StrategicRecommendationEngine:
    """Generates prioritized, human-reviewable strategic recommendations from verified modules."""

    def generate(
        self,
        *,
        competitors: list[CompetitorStrategyProfileOut],
        pricing_strategies: list[PricingStrategyItemOut],
        product_positioning: list[ProductPositioningOut],
        customer_needs: CustomerNeedsReportOut,
        market_opportunities: list[MarketOpportunitySignalOut],
        data_quality: dict[str, object] | None = None,
        limit: int = 40,
    ) -> list[StrategicRecommendationOut]:
        """Synthesize prioritized strategic recommendations cleanly without duplication."""
        items: list[StrategicRecommendationOut] = []

        # 1. Pricing strategies (exclude neutral maintain unless history warrants review)
        for ps in pricing_strategies:
            if ps.strategy_type == StrategyPosture.MAINTAIN_CURRENT_PRICING:
                continue
            prio, base_urgency = _map_pricing_priority(ps.strategy_type)
            score = round(min(100.0, base_urgency * (0.55 + 0.45 * ps.confidence.score)), 2)
            facts = [
                f"Product: {ps.product_title}",
                f"Observed price: {ps.current_observed_price} {ps.currency_code}",
            ]
            if ps.comparison_median_price:
                facts.append(
                    f"Validated peer median: {ps.comparison_median_price} {ps.currency_code} "
                    f"({ps.peer_count} peers)"
                )
            if ps.latest_discount_percent:
                facts.append(f"Observed active discount: {ps.latest_discount_percent}%")
            if ps.suggested_price_low and ps.suggested_price_high:
                facts.append(
                    f"Comparable band: {ps.suggested_price_low}-{ps.suggested_price_high} "
                    f"{ps.currency_code}"
                )

            rec_key = _short_key("pricing", ps.product_id, ps.strategy_type.value)
            posture_title = ps.strategy_type.value.replace("_", " ").title()
            items.append(
                StrategicRecommendationOut(
                    recommendation_key=rec_key,
                    category=RecommendationCategory.PRICING,
                    action_type=ps.strategy_type.value,
                    priority=prio,
                    priority_score=score,
                    status=RecommendationStatus.OPEN,
                    title=f"{posture_title}: {ps.product_title[:80]}",
                    summary=ps.rationale,
                    measured_facts=facts,
                    country_code=ps.market_country_code,
                    competitor_id=ps.competitor_id,
                    product_id=ps.product_id,
                    confidence=ps.confidence,
                    evidence_refs=ps.evidence_refs,
                    limitations=ps.limitations,
                    methodology=RECOMMENDATION_METHODOLOGY,
                )
            )

        # 2. Product positioning explicit gaps & unique advantages
        for pos in product_positioning:
            for prec in pos.positioning_recommendations[:4]:
                is_gap = prec.recommendation_type == "address_explicit_feature_gap"
                prio = (
                    RecommendationPriority.HIGH
                    if (is_gap and pos.is_validated_match)
                    else RecommendationPriority.MEDIUM
                )
                base_urg = 78.0 if prio == RecommendationPriority.HIGH else 58.0
                score = round(min(100.0, base_urg * (0.50 + 0.50 * prec.confidence)), 2)
                rec_key = _short_key(
                    "positioning",
                    prec.target_product_id,
                    prec.recommendation_type,
                    prec.attribute_label,
                )
                items.append(
                    StrategicRecommendationOut(
                        recommendation_key=rec_key,
                        category=RecommendationCategory.PRODUCT_POSITIONING,
                        action_type=prec.recommendation_type,
                        priority=prio,
                        priority_score=score,
                        status=RecommendationStatus.OPEN,
                        title=(
                            f"{prec.recommendation_type.replace('_', ' ').title()}: "
                            f"{prec.attribute_label}"
                        ),
                        summary=prec.rationale,
                        measured_facts=[
                            f"Cohort: {pos.title}",
                            f"Equivalence confidence: {pos.equivalence_confidence:.0%}",
                            f"Target SKU: {prec.target_product_title}",
                        ],
                        product_id=prec.target_product_id,
                        confidence=pos.confidence,
                        evidence_refs=pos.evidence_refs,
                        limitations=pos.limitations,
                        methodology=RECOMMENDATION_METHODOLOGY,
                    )
                )

        # 3. Competitor weaknesses & stockout/price threats
        for comp in competitors:
            if comp.weaknesses:
                top_weak = comp.weaknesses[0]
                score = round(min(100.0, 68.0 * (0.55 + 0.45 * comp.confidence.score)), 2)
                rec_key = _short_key("competitor", comp.competitor_id, top_weak.dimension)
                items.append(
                    StrategicRecommendationOut(
                        recommendation_key=rec_key,
                        category=RecommendationCategory.COMPETITOR_RESPONSE,
                        action_type=f"leverage_competitor_{top_weak.dimension}_gap",
                        priority=RecommendationPriority.MEDIUM,
                        priority_score=score,
                        status=RecommendationStatus.OPEN,
                        title=(
                            f"Competitive Opening vs {comp.competitor_name}: "
                            f"{top_weak.dimension.replace('_', ' ').title()}"
                        ),
                        summary=top_weak.claim,
                        measured_facts=[
                            f"Measured: {top_weak.measured_value}",
                            f"Context: {top_weak.comparison_context}",
                        ],
                        country_code=comp.country_code,
                        competitor_id=comp.competitor_id,
                        confidence=comp.confidence,
                        evidence_refs=top_weak.evidence or comp.evidence_refs,
                        limitations=comp.limitations,
                        methodology=RECOMMENDATION_METHODOLOGY,
                    )
                )

        # 4. Customer needs / recurring complaints OR honest insufficient-data coverage action
        if customer_needs.availability_status in ("available", "partial"):
            for need in (customer_needs.recurring_complaints + customer_needs.unmet_needs)[:5]:
                prio = (
                    RecommendationPriority.HIGH
                    if need.complaint_count >= 2
                    else RecommendationPriority.MEDIUM
                )
                base_urg = 80.0 if prio == RecommendationPriority.HIGH else 62.0
                score = round(min(100.0, base_urg * (0.55 + 0.45 * need.confidence.score)), 2)
                rec_key = _short_key("customer", need.category, need.need_type)
                prod_id = (
                    need.affected_products[0]["product_id"] if need.affected_products else None
                )
                items.append(
                    StrategicRecommendationOut(
                        recommendation_key=rec_key,
                        category=RecommendationCategory.CUSTOMER_EXPERIENCE,
                        action_type=f"resolve_{need.category}",
                        priority=prio,
                        priority_score=score,
                        status=RecommendationStatus.OPEN,
                        title=f"Address Verified Customer Need: {need.label}",
                        summary=(
                            f"Observed {need.complaint_count} complaint(s) and "
                            f"{need.feature_request_count} feature request(s) across "
                            f"{need.mention_count} review mentions for {need.label}."
                        ),
                        measured_facts=[
                            f"Complaints: {need.complaint_count} / Pos: {need.positive_count} / "
                            f"Requests: {need.feature_request_count}",
                            f"Sources: {', '.join(need.sources) or 'authorized connectors'}",
                        ],
                        product_id=prod_id,
                        confidence=need.confidence,
                        evidence_refs=need.evidence,
                        limitations=[need.sample_size_limitation],
                        methodology=RECOMMENDATION_METHODOLOGY,
                    )
                )
        else:
            cov_conf = compute_evidence_confidence(
                sample_count=customer_needs.total_verified_reviews,
                target_sample_count=customer_needs.minimum_sample_threshold,
                source_count=len(customer_needs.authorized_sources_checked),
                extra_limitations=[customer_needs.sample_size_limitation],
            )
            items.append(
                StrategicRecommendationOut(
                    recommendation_key=_short_key(
                        "coverage", "reviews", customer_needs.availability_status
                    ),
                    category=RecommendationCategory.DATA_COVERAGE,
                    action_type="expand_authorized_review_sources",
                    priority=RecommendationPriority.LOW,
                    priority_score=38.0,
                    status=RecommendationStatus.OPEN,
                    title="Expand Authorized Review Source Coverage",
                    summary=customer_needs.unavailable_reason
                    or "Customer review observations are below analytical confidence threshold.",
                    measured_facts=[
                        f"Collected written reviews: {customer_needs.text_reviews_count} "
                        f"(min threshold: {customer_needs.minimum_sample_threshold})",
                        (
                            "Authorized sources checked: "
                            + (", ".join(customer_needs.authorized_sources_checked) or "none")
                        ),
                    ],
                    confidence=cov_conf,
                    evidence_refs=[],
                    limitations=customer_needs.limitations,
                    methodology=CONFIDENCE_METHODOLOGY,
                )
            )

        # 5. Market opportunities
        for opp in market_opportunities[:6]:
            score = round(min(100.0, 66.0 * (0.50 + 0.50 * opp.confidence.score)), 2)
            comp_id = (
                opp.competitor_references[0].get("competitor_id") or None
                if opp.competitor_references
                else None
            )
            prod_id = (
                opp.product_references[0].get("product_id") or None
                if opp.product_references
                else None
            )
            items.append(
                StrategicRecommendationOut(
                    recommendation_key=_short_key("market", opp.opportunity_key),
                    category=RecommendationCategory.MARKET_GAP,
                    action_type=opp.opportunity_type,
                    priority=RecommendationPriority.MEDIUM,
                    priority_score=score,
                    status=RecommendationStatus.OPEN,
                    title=opp.title,
                    summary=opp.description,
                    measured_facts=[
                        f"Signal sources: {', '.join(opp.signal_sources)}",
                        f"Freshness: {opp.freshness}",
                    ],
                    country_code=opp.country_code,
                    competitor_id=comp_id,
                    product_id=prod_id,
                    confidence=opp.confidence,
                    evidence_refs=opp.evidence,
                    limitations=opp.limitations,
                    methodology=RECOMMENDATION_METHODOLOGY,
                )
            )

        # Deduplicate by recommendation_key and sort highest priority first
        deduped: dict[str, StrategicRecommendationOut] = {}
        for item in items:
            if (
                item.recommendation_key not in deduped
                or item.priority_score > deduped[item.recommendation_key].priority_score
            ):
                deduped[item.recommendation_key] = item

        ordered = sorted(
            deduped.values(),
            key=lambda r: (-Decimal(str(r.priority_score)), -r.confidence.score, r.title),
        )
        return ordered[:limit]


def _map_pricing_priority(posture: StrategyPosture) -> tuple[RecommendationPriority, float]:
    if posture in (
        StrategyPosture.INVESTIGATE_LARGE_DISCOUNT,
        StrategyPosture.INVESTIGATE_HIGH_COMPETITOR_PRICE,
    ):
        return RecommendationPriority.HIGH, 84.0
    if posture in (
        StrategyPosture.CONSIDER_PRICE_REDUCTION,
        StrategyPosture.REVIEW_REGIONAL_PRICING,
    ):
        return RecommendationPriority.HIGH, 78.0
    if posture in (
        StrategyPosture.INTRODUCE_PROMOTIONAL_CAMPAIGN,
        StrategyPosture.CONSIDER_PRICE_INCREASE,
    ):
        return RecommendationPriority.MEDIUM, 65.0
    return RecommendationPriority.LOW, 40.0


def _short_key(*parts: str) -> str:
    joined = "|".join(p.strip().lower() for p in parts if p)
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()[:28]
