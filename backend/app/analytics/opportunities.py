"""Deterministic Market Gap & Product Opportunity Detection Engine."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.analytics.benchmarking import CompetitorBenchmarkingService
from app.analytics.common import (
    build_validated_match_groups,
    classify_freshness,
    ensure_utc,
)
from app.analytics.fx_provider import BaseExchangeRateProvider
from app.analytics.pricing import PricingAnalyticsService
from app.analytics.reviews import ReviewAnalyticsService
from app.models.market import Market
from app.models.product import Product

OPPORTUNITY_LIMITATIONS_NOTE = (
    "Signals reflect supply-side catalog, pricing, availability, and collected review observations "
    "only; they do NOT measure customer demand, search volume, or unit sales."
)

OPPORTUNITY_METHODOLOGY = (
    "Deterministic rule engine scanning: (1) repeated negative review topics (>=2 mentions), "
    "(2) missing specs relative to matched/category peers, (3) >=15% price dispersion on "
    "validated ProductMatchResult items, (4) stock availability gaps across matched listings, and "
    "(5) regional catalog absences across configured active markets."
)


class OpportunityDetectionEngine:
    """Identifies evidence-backed competitive gaps and product/market opportunities."""

    def __init__(
        self,
        *,
        fx_provider: BaseExchangeRateProvider,
        stale_days: int = 30,
    ) -> None:
        self.fx_provider = fx_provider
        self.stale_days = stale_days
        self.pricing_service = PricingAnalyticsService(
            fx_provider=fx_provider, stale_days=stale_days
        )
        self.review_service = ReviewAnalyticsService()
        self.benchmark_service = CompetitorBenchmarkingService(
            fx_provider=fx_provider, stale_days=stale_days
        )

    async def detect_opportunities(
        self,
        session: AsyncSession,
        *,
        organization_id: UUID,
        country_code: str | None = None,
        opportunity_type: str | None = None,
        target_currency: str | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        norm_country = country_code.strip().upper() if country_code else None
        norm_type = opportunity_type.strip().lower() if opportunity_type else None

        prod_stmt = (
            select(Product)
            .options(
                selectinload(Product.competitor),
                selectinload(Product.market),
                selectinload(Product.source),
            )
            .where(Product.organization_id == organization_id)
        )
        products = list((await session.execute(prod_stmt)).scalars().all())
        markets = list(
            (await session.execute(select(Market).where(Market.is_active.is_(True))))
            .scalars()
            .all()
        )
        match_map = await build_validated_match_groups(session, organization_id)

        pricing_data = await self.pricing_service.compute_pricing_analytics(
            session,
            organization_id=organization_id,
            country_code=norm_country,
            target_currency=target_currency,
            date_from=date_from,
            date_to=date_to,
            limit=200,
            offset=0,
        )
        review_data = await self.review_service.compute_review_analytics(
            session,
            organization_id=organization_id,
            country_code=norm_country,
            date_from=date_from,
            date_to=date_to,
            limit=200,
            offset=0,
        )

        opportunities: list[dict[str, Any]] = []
        prod_by_id = {str(p.id): p for p in products}

        # 1. Repeated negative review topics
        for complaint in review_data.get("repeated_complaints", []):
            ref_products = [
                {"product_id": pid, "title": prod_by_id[pid].title}
                for pid in complaint.get("product_ids", [])
                if pid in prod_by_id
            ]
            latest_ts = max(
                (
                    ensure_utc(prod_by_id[pid].collected_at)
                    for pid in complaint.get("product_ids", [])
                    if pid in prod_by_id
                ),
                default=None,
            )
            opportunities.append(
                {
                    "opportunity_type": "repeated_negative_review",
                    "title": f"Unresolved Customer Friction: {complaint['topic_label']}",
                    "description": (
                        f"{complaint['negative_count']} of {complaint['mention_count']} collected "
                        f"review mentions cited negative sentiment on {complaint['topic_label']}."
                    ),
                    "country_code": norm_country,
                    "confidence_score": min(0.95, 0.55 + 0.08 * complaint["negative_count"]),
                    "data_freshness": classify_freshness(latest_ts, stale_days=self.stale_days),
                    "supporting_observations": complaint.get("sample_excerpts", [])[:3],
                    "competitor_references": [
                        {"competitor_id": cid} for cid in complaint.get("competitor_ids", [])
                    ],
                    "product_references": ref_products,
                    "evidence_urls": complaint.get("source_urls", []),
                    "limitations": [
                        OPPORTUNITY_LIMITATIONS_NOTE,
                        f"Based on {complaint['mention_count']} collected review mention(s).",
                    ],
                    "observed_at": latest_ts.isoformat() if latest_ts else None,
                }
            )

        # 2. Observed competitor price dispersion (>= 15% spread across validated matches)
        for diff in pricing_data.get("competitor_differences", []):
            spread_raw = diff.get("spread_percent")
            if spread_raw is None:
                continue
            spread_pct = Decimal(str(spread_raw))
            if spread_pct < Decimal("15.0"):
                continue
            low_p = prod_by_id.get(diff["lowest_product_id"])
            high_p = prod_by_id.get(diff["highest_product_id"])
            country = (
                low_p.market.country_code
                if low_p and low_p.market
                else (high_p.market.country_code if high_p and high_p.market else None)
            )
            obs_ts = max(
                [
                    t
                    for t in (
                        ensure_utc(low_p.collected_at) if low_p else None,
                        ensure_utc(high_p.collected_at) if high_p else None,
                    )
                    if t is not None
                ],
                default=None,
            )
            opportunities.append(
                {
                    "opportunity_type": "price_dispersion",
                    "title": (
                        f"Competitive Price Gap ({spread_pct}% {diff['currency_code']} Spread)"
                    ),
                    "description": (
                        f"Validated equivalent offerings span from {diff['lowest_price']} "
                        f"{diff['currency_code']} ({diff.get('lowest_competitor') or 'seller'}) "
                        f"to {diff['highest_price']} {diff['currency_code']} "
                        f"({diff.get('highest_competitor') or 'seller'})."
                    ),
                    "country_code": country,
                    "confidence_score": 0.85,
                    "data_freshness": classify_freshness(obs_ts, stale_days=self.stale_days),
                    "supporting_observations": [
                        f"Lowest verified offer: {diff['lowest_price']} {diff['currency_code']}",
                        f"Highest verified offer: {diff['highest_price']} {diff['currency_code']}",
                    ],
                    "competitor_references": [
                        {"competitor_name": c}
                        for c in (diff.get("lowest_competitor"), diff.get("highest_competitor"))
                        if c
                    ],
                    "product_references": [
                        {
                            "product_id": diff["lowest_product_id"],
                            "title": diff["lowest_product_title"],
                        },
                        {
                            "product_id": diff["highest_product_id"],
                            "title": diff["highest_product_title"],
                        },
                    ],
                    "evidence_urls": [
                        u
                        for u in (
                            low_p.source_url if low_p else None,
                            high_p.source_url if high_p else None,
                        )
                        if u
                    ],
                    "limitations": [
                        OPPORTUNITY_LIMITATIONS_NOTE,
                        "Price spread excludes uncaptured shipping fees or local taxes.",
                    ],
                    "observed_at": obs_ts.isoformat() if obs_ts else None,
                }
            )

        # 3. Missing specification & availability gaps across validated match groups
        by_match: dict[str, list[Product]] = defaultdict(list)
        for p in products:
            if p.id in match_map:
                by_match[match_map[p.id]].append(p)

        for match_key, items in by_match.items():
            if len(items) < 2:
                continue
            in_stock_items = [p for p in items if p.availability == "in_stock"]
            out_stock_items = [p for p in items if p.availability == "out_of_stock"]
            if in_stock_items and out_stock_items:
                p_out = out_stock_items[0]
                p_in = in_stock_items[0]
                country = p_out.market.country_code if p_out.market else None
                obs_ts = ensure_utc(p_out.collected_at)
                opportunities.append(
                    {
                        "opportunity_type": "availability_gap",
                        "title": f"Competitor Stockout Window: {p_out.title[:80]}",
                        "description": (
                            f"{p_out.competitor.name if p_out.competitor else 'Competitor'} is "
                            f"out_of_stock while {len(in_stock_items)} peer(s) remain in_stock."
                        ),
                        "country_code": country,
                        "confidence_score": 0.82,
                        "data_freshness": classify_freshness(obs_ts, stale_days=self.stale_days),
                        "supporting_observations": [
                            (
                                "Out of stock: "
                                f"{p_out.competitor.name if p_out.competitor else p_out.title}"
                            ),
                            (
                                "In stock peer: "
                                f"{p_in.competitor.name if p_in.competitor else p_in.title}"
                            ),
                        ],
                        "competitor_references": [
                            {
                                "competitor_id": str(p.competitor_id),
                                "competitor_name": p.competitor.name,
                            }
                            for p in (p_out, p_in)
                            if p.competitor
                        ],
                        "product_references": [
                            {"product_id": str(p.id), "title": p.title} for p in (p_out, p_in)
                        ],
                        "evidence_urls": [p_out.source_url, p_in.source_url],
                        "limitations": [
                            OPPORTUNITY_LIMITATIONS_NOTE,
                            "Stock status reflects point-in-time capture.",
                        ],
                        "observed_at": obs_ts.isoformat() if obs_ts else None,
                    }
                )

            # Missing spec detection within matched equivalence group
            spec_presence: dict[str, list[Product]] = defaultdict(list)
            for p in items:
                for k, v in (p.specifications or {}).items():
                    if v is not None and str(v).strip() != "":
                        spec_presence[k].append(p)
            for spec_k, present_items in spec_presence.items():
                missing_items = [p for p in items if p not in present_items]
                if present_items and missing_items:
                    p_miss = missing_items[0]
                    country = p_miss.market.country_code if p_miss.market else None
                    obs_ts = ensure_utc(p_miss.collected_at)
                    opportunities.append(
                        {
                            "opportunity_type": "missing_product_feature",
                            "title": f"Specification Gap on '{spec_k}' ({match_key[:14]})",
                            "description": (
                                f"Attribute '{spec_k}' appears on {len(present_items)} peer(s) "
                                f"but missing on "
                                f"{p_miss.competitor.name if p_miss.competitor else p_miss.title}."
                            ),
                            "country_code": country,
                            "confidence_score": 0.72,
                            "data_freshness": classify_freshness(
                                obs_ts, stale_days=self.stale_days
                            ),
                            "supporting_observations": [
                                (
                                    f"Published '{spec_k}' example: "
                                    f"{present_items[0].specifications.get(spec_k)}"
                                )
                            ],
                            "competitor_references": [
                                {
                                    "competitor_id": str(p_miss.competitor_id),
                                    "competitor_name": p_miss.competitor.name,
                                }
                            ]
                            if p_miss.competitor
                            else [],
                            "product_references": [
                                {"product_id": str(p_miss.id), "title": p_miss.title},
                                {
                                    "product_id": str(present_items[0].id),
                                    "title": present_items[0].title,
                                },
                            ],
                            "evidence_urls": [p_miss.source_url, present_items[0].source_url],
                            "limitations": [
                                OPPORTUNITY_LIMITATIONS_NOTE,
                                "Attribute may appear in unstructured descriptions outside specs.",
                            ],
                            "observed_at": obs_ts.isoformat() if obs_ts else None,
                        }
                    )

        # 4. Regional catalog coverage gaps across collected market countries
        observed_countries = sorted(
            {p.market.country_code.upper() for p in products if p.market and p.market.country_code}
        )
        if len(observed_countries) >= 2:
            by_brand_countries: dict[str, set[str]] = defaultdict(set)
            brand_products: dict[str, list[Product]] = defaultdict(list)
            for p in products:
                if p.brand and p.market and p.market.country_code:
                    key = p.brand.strip()
                    by_brand_countries[key].add(p.market.country_code.upper())
                    brand_products[key].append(p)
            active_country_codes = (
                sorted({m.country_code.upper() for m in markets}) or observed_countries
            )
            for brand_name, present_countries in sorted(by_brand_countries.items()):
                missing_countries = [c for c in observed_countries if c not in present_countries]
                if not missing_countries:
                    continue
                sample_prod = brand_products[brand_name][0]
                obs_ts = ensure_utc(sample_prod.collected_at)
                opportunities.append(
                    {
                        "opportunity_type": "regional_catalog_gap",
                        "title": (
                            f"Regional Gap for {brand_name} in {', '.join(missing_countries)}"
                        ),
                        "description": (
                            f"{brand_name} listings were collected in {sorted(present_countries)} "
                            f"but absent from collected {missing_countries} market snapshots."
                        ),
                        "country_code": missing_countries[0],
                        "confidence_score": 0.68,
                        "data_freshness": classify_freshness(obs_ts, stale_days=self.stale_days),
                        "supporting_observations": [
                            f"Present countries: {', '.join(sorted(present_countries))}",
                            (
                                f"Missing among observed ({len(active_country_codes)} active): "
                                f"{', '.join(missing_countries)}"
                            ),
                        ],
                        "competitor_references": [
                            {
                                "competitor_id": str(sample_prod.competitor_id),
                                "competitor_name": sample_prod.competitor.name,
                            }
                        ]
                        if sample_prod.competitor
                        else [],
                        "product_references": [
                            {"product_id": str(sample_prod.id), "title": sample_prod.title}
                        ],
                        "evidence_urls": [sample_prod.source_url],
                        "limitations": [
                            OPPORTUNITY_LIMITATIONS_NOTE,
                            "Absence reflects uncollected SKUs in configured sources only.",
                        ],
                        "observed_at": obs_ts.isoformat() if obs_ts else None,
                    }
                )

        filtered = [
            opp
            for opp in opportunities
            if (norm_country is None or opp.get("country_code") in (None, norm_country))
            and (norm_type is None or opp["opportunity_type"] == norm_type)
        ]
        filtered.sort(key=lambda o: -float(o["confidence_score"]))
        total_count = len(filtered)
        return {
            "total_count": total_count,
            "limit": limit,
            "offset": offset,
            "opportunities": filtered[offset : offset + limit],
            "methodology": OPPORTUNITY_METHODOLOGY,
            "limitations": [OPPORTUNITY_LIMITATIONS_NOTE],
        }
