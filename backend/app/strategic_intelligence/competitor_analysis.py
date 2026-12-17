"""Module B: Evidence-backed Competitor Strengths, Weaknesses, and Data Gaps."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.analytics.benchmarking import CompetitorBenchmarkingService
from app.analytics.common import ensure_utc
from app.analytics.fx_provider import BaseExchangeRateProvider
from app.analytics.pricing import PricingAnalyticsService
from app.analytics.reviews import ReviewAnalyticsService
from app.models.monitoring import DetectedChange
from app.models.product import Product
from app.strategic_intelligence.confidence import compute_evidence_confidence
from app.strategic_intelligence.evidence import (
    dedup_evidence,
    make_change_evidence,
    make_product_evidence,
)
from app.strategic_intelligence.schemas import (
    CompetitorIndicatorItem,
    CompetitorStrategyProfileOut,
    EvidenceItem,
    UnobservedIndicatorItem,
)

COMPETITOR_ANALYSIS_METHODOLOGY = (
    "Evaluates observed catalog breadth, category spread, FX-normalized pricing position within "
    "validated ProductMatchResult groups, discount incidence, availability rate, spec depth, "
    "source-scoped customer reviews, shipping attributes, and recent verified monitoring changes. "
    "Missing data records are segregated into unobserved_indicators and NEVER penalize competitors."
)


class CompetitorStrategyAnalyzer:
    """Builds transparent competitor profiles distinguishing verified deficits from data gaps."""

    def __init__(
        self,
        *,
        fx_provider: BaseExchangeRateProvider,
        stale_days: int = 30,
    ) -> None:
        self.fx_provider = fx_provider
        self.stale_days = stale_days
        self.benchmark_service = CompetitorBenchmarkingService(
            fx_provider=fx_provider, stale_days=stale_days
        )
        self.pricing_service = PricingAnalyticsService(
            fx_provider=fx_provider, stale_days=stale_days
        )
        self.review_service = ReviewAnalyticsService()

    async def analyze(
        self,
        session: AsyncSession,
        *,
        organization_id: UUID,
        products: list[Product],
        country_code: str | None = None,
        target_currency: str | None = None,
        window_days: int = 30,
        precomputed_benchmarks: dict[str, Any] | None = None,
        precomputed_pricing: dict[str, Any] | None = None,
        precomputed_reviews: dict[str, Any] | None = None,
        recent_changes: list[DetectedChange] | None = None,
    ) -> list[CompetitorStrategyProfileOut]:
        """Analyze every competitor with observed telemetry without inferring market share."""
        norm_country = country_code.strip().upper() if country_code else None
        norm_curr = target_currency.strip().upper() if target_currency else None

        bench_data = precomputed_benchmarks or await self.benchmark_service.compute_benchmarks(
            session,
            organization_id=organization_id,
            country_code=norm_country,
            target_currency=norm_curr,
            limit=200,
        )
        pricing_data = precomputed_pricing or await self.pricing_service.compute_pricing_analytics(
            session,
            organization_id=organization_id,
            country_code=norm_country,
            target_currency=norm_curr,
            limit=500,
        )
        review_data = precomputed_reviews or await self.review_service.compute_review_analytics(
            session,
            organization_id=organization_id,
            country_code=norm_country,
            limit=500,
        )

        if recent_changes is None:
            since = datetime.now(UTC) - timedelta(days=max(1, window_days))
            chg_stmt = select(DetectedChange).where(
                DetectedChange.organization_id == organization_id,
                DetectedChange.verification_status == "verified",
                DetectedChange.detected_at >= since,
            )
            recent_changes = list((await session.execute(chg_stmt)).scalars().all())

        products_by_comp: dict[str, list[Product]] = defaultdict(list)
        product_by_id: dict[str, Product] = {}
        for prod in products:
            product_by_id[str(prod.id)] = prod
            if prod.competitor_id is not None:
                products_by_comp[str(prod.competitor_id)].append(prod)

        changes_by_comp: dict[str, list[DetectedChange]] = defaultdict(list)
        for chg in recent_changes:
            if chg.competitor_id is not None:
                changes_by_comp[str(chg.competitor_id)].append(chg)

        # Index validated pricing summaries & match differentials by competitor_id
        summaries_by_comp: dict[str, list[dict[str, Any]]] = defaultdict(list)
        summary_by_product: dict[str, dict[str, Any]] = {}
        for item in pricing_data.get("summaries", []):
            pid = item.get("product_id")
            if pid:
                summary_by_product[pid] = item
            cid = item.get("competitor_id")
            if cid:
                summaries_by_comp[cid].append(item)

        comp_diffs_by_comp = _index_validated_price_positions(
            pricing_data.get("competitor_differences", []),
            summary_by_product=summary_by_product,
        )
        reviews_by_comp: dict[str, dict[str, Any]] = {}
        for row in review_data.get("competitor_comparisons", []):
            cid = row.get("competitor_id")
            if cid:
                reviews_by_comp[cid] = row

        complaints_by_comp: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for topic in review_data.get("repeated_complaints", []):
            for cid in topic.get("competitor_ids", []):
                complaints_by_comp[cid].append(topic)

        all_breadths = [
            int(b.get("catalog_breadth") or 0) for b in bench_data.get("benchmarks", [])
        ]
        median_breadth = sorted(all_breadths)[len(all_breadths) // 2] if all_breadths else 0

        profiles: list[CompetitorStrategyProfileOut] = []
        for bench in bench_data.get("benchmarks", []):
            comp_id = str(bench["competitor_id"])
            comp_name = str(bench["competitor_name"])
            comp_prods = products_by_comp.get(comp_id, [])
            comp_changes = changes_by_comp.get(comp_id, [])
            comp_prices = summaries_by_comp.get(comp_id, [])
            comp_review = reviews_by_comp.get(comp_id)
            comp_complaints = complaints_by_comp.get(comp_id, [])

            strengths: list[CompetitorIndicatorItem] = []
            weaknesses: list[CompetitorIndicatorItem] = []
            unobserved: list[UnobservedIndicatorItem] = []
            evidence: list[EvidenceItem] = []
            limitations: list[str] = [
                "Metrics reflect observed listings from configured sources only; catalog scope "
                "does not measure total company revenue, sales volume, or market share.",
            ]

            for p in comp_prods[:6]:
                evidence.append(make_product_evidence(p))
            for c in comp_changes[:4]:
                evidence.append(make_change_evidence(c))

            breadth = int(bench.get("catalog_breadth") or 0)
            categories_count = int(bench.get("categories_count") or 0)

            # 1. Catalog breadth: broader than peer median & >= 3 SKUs, NEVER a weakness if small
            if breadth == 0:
                unobserved.append(
                    UnobservedIndicatorItem(
                        dimension="catalog_coverage",
                        reason="no_products_observed",
                        note=(
                            "No active product listings were collected for this competitor "
                            "in the selected scope."
                        ),
                    )
                )
            elif breadth >= 3 and (breadth >= median_breadth or categories_count >= 2):
                strengths.append(
                    CompetitorIndicatorItem(
                        dimension="catalog_coverage",
                        claim=(
                            f"Broad observed assortment ({breadth} SKU(s) across "
                            f"{categories_count} category(ies))."
                        ),
                        measured_value=f"{breadth} SKUs / {categories_count} categories",
                        comparison_context=f"Observed peer median breadth: {median_breadth} SKU(s)",
                        evidence=dedup_evidence(
                            [make_product_evidence(p) for p in comp_prods[:3]], limit=3
                        ),
                        caveat="Observed sample only; does not imply overall retail scale.",
                    )
                )

            # 2. Validated pricing position (strictly within ProductMatchResult peers)
            pos_info = comp_diffs_by_comp.get(comp_id)
            if pos_info and pos_info["compared_items"] > 0:
                avg_spread = pos_info["avg_above_min_pct"]
                if pos_info["lowest_wins"] >= 1 and avg_spread <= Decimal("5.0"):
                    strengths.append(
                        CompetitorIndicatorItem(
                            dimension="price_competitiveness",
                            claim=(
                                f"Lowest observed price on {pos_info['lowest_wins']} "
                                "validated matched product(s)."
                            ),
                            measured_value=(
                                f"{pos_info['lowest_wins']}/{pos_info['compared_items']} "
                                "matched wins"
                            ),
                            comparison_context=(
                                "Compared strictly across verified ProductMatchResult peers "
                                "in comparable currency"
                            ),
                            evidence=dedup_evidence(pos_info["evidence"], limit=3),
                        )
                    )
                elif avg_spread >= Decimal("12.0") and pos_info["highest_count"] >= 1:
                    weaknesses.append(
                        CompetitorIndicatorItem(
                            dimension="price_competitiveness",
                            claim=(
                                f"Priced {avg_spread}% above lowest validated peer on "
                                f"{pos_info['highest_count']} matched SKU(s)."
                            ),
                            measured_value=f"+{avg_spread}% vs lowest matched peer",
                            comparison_context=(
                                "Validated ProductMatchResult comparison in comparable currency"
                            ),
                            evidence=dedup_evidence(pos_info["evidence"], limit=3),
                        )
                    )
            else:
                unobserved.append(
                    UnobservedIndicatorItem(
                        dimension="price_competitiveness",
                        reason="no_validated_matched_price_peers",
                        note=(
                            "Competitor products lack validated multi-competitor price matches; "
                            "cross-competitor price posture is withheld."
                        ),
                    )
                )

            # 3. Discount incidence
            discounted_count = sum(
                1 for item in comp_prices if item.get("discount_percent") is not None
            )
            if comp_prices and discounted_count > 0:
                pct = round((discounted_count / len(comp_prices)) * 100, 1)
                if pct >= 30.0:
                    strengths.append(
                        CompetitorIndicatorItem(
                            dimension="promotional_activity",
                            claim=(
                                f"Active discounting observed on {discounted_count}/"
                                f"{len(comp_prices)} priced items ({pct}%)."
                            ),
                            measured_value=f"{pct}% discounted SKUs",
                            comparison_context=(
                                "Measured from persisted original_price_amount vs current price"
                            ),
                            evidence=dedup_evidence(
                                [make_product_evidence(p) for p in comp_prods[:2]], limit=2
                            ),
                        )
                    )
            elif not comp_prices:
                unobserved.append(
                    UnobservedIndicatorItem(
                        dimension="pricing_and_discounts",
                        reason="missing_price_observations",
                        note=(
                            "No price observations recorded; price and discount position "
                            "cannot be evaluated."
                        ),
                    )
                )

            # 4. Availability (missing availability is NOT a weakness)
            avail_raw = bench.get("availability_rate")
            avail_known = sum(1 for p in comp_prods if p.availability)
            if avail_raw is None or avail_known == 0:
                unobserved.append(
                    UnobservedIndicatorItem(
                        dimension="availability",
                        reason="availability_not_reported",
                        note="Collected records did not declare stock availability attributes.",
                    )
                )
            else:
                avail_rate = Decimal(avail_raw)
                if avail_rate >= Decimal("0.90") and avail_known >= 2:
                    strengths.append(
                        CompetitorIndicatorItem(
                            dimension="availability",
                            claim=(
                                f"High observed in-stock rate ({round(avail_rate * 100, 1)}% "
                                f"across {avail_known} reported items)."
                            ),
                            measured_value=f"{round(avail_rate * 100, 1)}% in stock",
                            comparison_context=(
                                "Measured only over listings explicitly reporting availability"
                            ),
                            evidence=dedup_evidence(
                                [make_product_evidence(p) for p in comp_prods[:2]], limit=2
                            ),
                        )
                    )
                elif avail_rate < Decimal("0.70") and avail_known >= 2:
                    weaknesses.append(
                        CompetitorIndicatorItem(
                            dimension="availability",
                            claim=(
                                f"Frequent stock unavailability ({round(avail_rate * 100, 1)}% "
                                f"in stock across {avail_known} reported items)."
                            ),
                            measured_value=f"{round(avail_rate * 100, 1)}% in stock",
                            comparison_context=(
                                "Observed out-of-stock states explicitly reported by source"
                            ),
                            evidence=dedup_evidence(
                                [make_product_evidence(p) for p in comp_prods[:2]], limit=2
                            ),
                        )
                    )

            # 5. Customer review quality & complaints (with explicit scale/source context)
            if comp_review and int(comp_review.get("review_count") or 0) >= 3:
                rc = int(comp_review["review_count"])
                avg_r = comp_review.get("average_rating")
                if avg_r is not None and float(avg_r) >= 4.2 and not comp_complaints:
                    src_label = bench.get("source_key") or "verified source"
                    strengths.append(
                        CompetitorIndicatorItem(
                            dimension="customer_reviews",
                            claim=(
                                f"Strong verified review score ({avg_r}/5 across {rc} "
                                "collected reviews)."
                            ),
                            measured_value=f"{avg_r}/5 ({rc} reviews)",
                            comparison_context=f"Source-scoped 5-point scale ({src_label})",
                            evidence=dedup_evidence(
                                [make_product_evidence(p) for p in comp_prods[:2]], limit=2
                            ),
                            caveat=(
                                "Reflects collected reviews only; does not represent all buyers."
                            ),
                        )
                    )
                elif (avg_r is not None and float(avg_r) <= 3.3) or comp_complaints:
                    complaint_labels = ", ".join(c["topic_label"] for c in comp_complaints[:3])
                    claim_text = (
                        f"Repeated negative feedback in: {complaint_labels}."
                        if comp_complaints
                        else (
                            f"Lower average verified rating ({avg_r}/5 across {rc} "
                            "collected reviews)."
                        )
                    )
                    weaknesses.append(
                        CompetitorIndicatorItem(
                            dimension="customer_reviews",
                            claim=claim_text,
                            measured_value=(
                                f"avg {avg_r}/5; {len(comp_complaints)} repeated complaint(s)"
                            ),
                            comparison_context=(
                                "Derived strictly from authorized 5-point review observations"
                            ),
                            evidence=dedup_evidence(
                                [make_product_evidence(p) for p in comp_prods[:2]], limit=2
                            ),
                            caveat="Review sample reflects collected observations only.",
                        )
                    )
            else:
                unobserved.append(
                    UnobservedIndicatorItem(
                        dimension="customer_reviews",
                        reason="insufficient_authorized_reviews",
                        note=(
                            "Fewer than 3 authorized customer reviews were collected; "
                            "review strength/weakness omitted."
                        ),
                    )
                )

            # 6. Shipping transparency when explicitly collected
            shipping_items = [p for p in comp_prods if _extract_shipping_text(p) is not None]
            if shipping_items:
                strengths.append(
                    CompetitorIndicatorItem(
                        dimension="shipping_disclosure",
                        claim=(
                            f"Explicit shipping terms disclosed on {len(shipping_items)}/"
                            f"{len(comp_prods)} product(s)."
                        ),
                        measured_value=_extract_shipping_text(shipping_items[0]) or "Disclosed",
                        comparison_context="Observed directly in product shipping metadata",
                        evidence=[make_product_evidence(shipping_items[0])],
                    )
                )
            elif comp_prods:
                unobserved.append(
                    UnobservedIndicatorItem(
                        dimension="shipping_terms",
                        reason="shipping_metadata_not_observed",
                        note=(
                            "Shipping cost/delivery terms were not structured by the "
                            "source connector."
                        ),
                    )
                )

            # 7. Specification completeness (missing specs is unobserved, never a business weakness)
            spec_ratio = Decimal(bench.get("spec_completeness_ratio") or "0")
            if breadth > 0 and spec_ratio >= Decimal("0.80"):
                strengths.append(
                    CompetitorIndicatorItem(
                        dimension="catalog_metadata_quality",
                        claim=(
                            "High structured specification completeness "
                            f"({round(spec_ratio * 100, 1)}%)."
                        ),
                        measured_value=f"{round(spec_ratio * 100, 1)}% core fields",
                        comparison_context=(
                            "Brand, model/SKU, GTIN, category, and specification attributes"
                        ),
                        evidence=dedup_evidence(
                            [make_product_evidence(p) for p in comp_prods[:2]], limit=2
                        ),
                    )
                )
            elif breadth > 0 and spec_ratio < Decimal("0.40"):
                unobserved.append(
                    UnobservedIndicatorItem(
                        dimension="specifications",
                        reason="sparse_source_metadata",
                        note=(
                            f"Only {round(spec_ratio * 100, 1)}% of structured spec fields were "
                            "present in source records; missing specs do not prove defects."
                        ),
                    )
                )

            source_keys = {
                p.source.source_key for p in comp_prods if p.source and p.source.source_key
            }
            timestamps = [ensure_utc(p.collected_at) for p in comp_prods]
            if unobserved:
                limitations.append(
                    f"{len(unobserved)} indicator dimension(s) lacked sufficient source "
                    "observations and were excluded from weakness scoring."
                )

            conf = compute_evidence_confidence(
                sample_count=len(comp_prods) + len(comp_prices),
                target_sample_count=5,
                match_confidence=Decimal("0.90") if pos_info else None,
                observed_timestamps=timestamps,
                source_count=max(1, len(source_keys)) if comp_prods else 0,
                stale_days=self.stale_days,
                extra_limitations=limitations,
            )

            latest_ts = max((t for t in timestamps if t is not None), default=None)
            profiles.append(
                CompetitorStrategyProfileOut(
                    competitor_id=comp_id,
                    competitor_name=comp_name,
                    domain=bench.get("domain"),
                    website_url=bench.get("website_url"),
                    source_key=bench.get("source_key"),
                    country_code=norm_country
                    or (bench["countries_covered"][0] if bench.get("countries_covered") else None),
                    target_currency=norm_curr or bench.get("currency_code"),
                    strengths=strengths,
                    weaknesses=weaknesses,
                    unobserved_indicators=unobserved,
                    metrics_summary={
                        "catalog_breadth": breadth,
                        "categories_count": categories_count,
                        "variants_count": bench.get("variants_count", 0),
                        "spec_completeness_ratio": bench.get("spec_completeness_ratio"),
                        "currency_code": bench.get("currency_code"),
                        "avg_price": bench.get("avg_price"),
                        "price_position_label": bench.get("price_position_label"),
                        "availability_rate": bench.get("availability_rate"),
                        "avg_rating": bench.get("avg_rating"),
                        "rating_count": bench.get("rating_count", 0),
                        "countries_covered": bench.get("countries_covered", []),
                        "historical_price_changes": bench.get("historical_price_changes", 0),
                    },
                    recent_change_count=len(comp_changes),
                    confidence=conf,
                    evidence_refs=dedup_evidence(evidence, limit=10),
                    limitations=list(dict.fromkeys(conf.limiting_factors)),
                    methodology=COMPETITOR_ANALYSIS_METHODOLOGY,
                    latest_observed_at=latest_ts,
                )
            )

        return profiles


def _extract_shipping_text(product: Product) -> str | None:
    specs = product.specifications if isinstance(product.specifications, dict) else {}
    raw = product.raw_attributes if isinstance(product.raw_attributes, dict) else {}
    for candidate in (
        specs.get("shipping"),
        specs.get("shipping_info"),
        specs.get("delivery"),
        raw.get("shippingDetails"),
        raw.get("shipping"),
    ):
        if isinstance(candidate, str) and candidate.strip():
            return candidate.strip()[:160]
        if isinstance(candidate, dict) and candidate:
            return ", ".join(f"{k}: {v}" for k, v in list(candidate.items())[:3])[:160]
    return None


def _index_validated_price_positions(
    comp_diffs: list[dict[str, Any]],
    *,
    summary_by_product: dict[str, dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    """Aggregate matched peer price rank per competitor strictly inside validated match groups."""
    by_comp: dict[str, dict[str, Any]] = {}
    for diff in comp_diffs:
        low_pid = diff.get("lowest_product_id")
        high_pid = diff.get("highest_product_id")
        low_sum = summary_by_product.get(low_pid or "")
        high_sum = summary_by_product.get(high_pid or "")
        if low_sum and low_sum.get("competitor_id"):
            cid = str(low_sum["competitor_id"])
            entry = by_comp.setdefault(
                cid,
                {
                    "compared_items": 0,
                    "lowest_wins": 0,
                    "highest_count": 0,
                    "spreads": [],
                    "evidence": [],
                },
            )
            entry["compared_items"] += 1
            entry["lowest_wins"] += 1
            entry["spreads"].append(Decimal("0"))
            entry["evidence"].append(
                EvidenceItem(
                    entity_type="product",
                    entity_id=str(low_pid),
                    label=f"Lowest matched price: {low_sum.get('product_title', '')[:60]}",
                    source_url=low_sum.get("source_url"),
                )
            )
        if high_sum and high_sum.get("competitor_id"):
            cid = str(high_sum["competitor_id"])
            entry = by_comp.setdefault(
                cid,
                {
                    "compared_items": 0,
                    "lowest_wins": 0,
                    "highest_count": 0,
                    "spreads": [],
                    "evidence": [],
                },
            )
            entry["compared_items"] += 1
            entry["highest_count"] += 1
            spread_pct = Decimal(str(diff.get("spread_percent") or "0"))
            entry["spreads"].append(spread_pct)
            entry["evidence"].append(
                EvidenceItem(
                    entity_type="product",
                    entity_id=str(high_pid),
                    label=(
                        f"Highest matched price (+{spread_pct}%): "
                        f"{high_sum.get('product_title', '')[:50]}"
                    ),
                    source_url=high_sum.get("source_url"),
                )
            )

    for entry in by_comp.values():
        spreads = entry["spreads"]
        entry["avg_above_min_pct"] = (
            (sum(spreads, Decimal("0")) / Decimal(len(spreads))).quantize(Decimal("0.01"))
            if spreads
            else Decimal("0.00")
        )
    return by_comp
