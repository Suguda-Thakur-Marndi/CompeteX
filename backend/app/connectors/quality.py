"""Deterministic global data quality and multi-dimensional market/source coverage intelligence."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.analytics.common import classify_freshness, ensure_utc
from app.analytics.data_quality import DataQualityFramework
from app.connectors.contracts import AvailabilityState
from app.models.competitor import Competitor
from app.models.connector import (
    ConnectorConfiguration,
    ConnectorSyncRun,
    ReviewObservation,
    SourcePolicy,
)
from app.models.market import Market
from app.models.price_observation import PriceObservation
from app.models.product import Product
from app.models.research_source import ResearchSource


def _q(val: Decimal) -> float:
    return float(val.quantize(Decimal("0.0001")))


def _determine_availability(
    *,
    has_products: bool,
    has_prices: bool,
    has_fresh: bool,
    has_permission_blocked: bool,
    stale_ratio: Decimal,
    total_count: int,
) -> tuple[AvailabilityState, list[str]]:
    reasons: list[str] = []
    if total_count == 0:
        if has_permission_blocked:
            reasons.append(
                "Collection blocked pending provider authorization or Source Policy approval."
            )
            return AvailabilityState.PERMISSION_REQUIRED, reasons
        reasons.append("No verified products or observations collected yet.")
        return AvailabilityState.UNAVAILABLE, reasons

    if not has_prices:
        reasons.append("Products exist without verified market price observations.")
    if stale_ratio > Decimal("0.5"):
        reasons.append("More than 50% of observed records exceed the configured freshness window.")
        if not has_fresh:
            return AvailabilityState.STALE, reasons
    if has_permission_blocked:
        reasons.append(
            "At least one configured provider awaits Source Policy permission or credentials."
        )
    if total_count < 3 or not has_prices:
        reasons.append("Limited sample size or partial field coverage.")
        return AvailabilityState.PARTIALLY_AVAILABLE, reasons
    return AvailabilityState.AVAILABLE, reasons


class GlobalDataQualityService:
    """Measures granular coverage, completeness, freshness, and reliability across Phase 8."""

    def __init__(self, *, stale_days: int = 30) -> None:
        self.stale_days = stale_days
        self._framework = DataQualityFramework(stale_days=stale_days)

    async def evaluate_coverage(
        self,
        session: AsyncSession,
        *,
        organization_id: UUID,
    ) -> dict[str, Any]:
        """Compute deterministic market, source, category, and global data quality metrics."""
        dq_base = await self._framework.evaluate(session, organization_id=organization_id)

        markets = list(
            (await session.execute(select(Market).where(Market.is_active.is_(True))))
            .scalars()
            .all()
        )
        sources = list((await session.execute(select(ResearchSource))).scalars().all())
        source_by_id = {s.id: s for s in sources}
        configs = list(
            (
                await session.execute(
                    select(ConnectorConfiguration).where(
                        ConnectorConfiguration.organization_id == organization_id
                    )
                )
            )
            .scalars()
            .all()
        )
        policies = list(
            (
                await session.execute(
                    select(SourcePolicy).where(SourcePolicy.organization_id == organization_id)
                )
            )
            .scalars()
            .all()
        )
        policy_by_cfg = {p.configuration_id: p for p in policies if p.configuration_id}

        products = list(
            (
                await session.execute(
                    select(Product).where(Product.organization_id == organization_id)
                )
            )
            .scalars()
            .all()
        )
        prices = list(
            (
                await session.execute(
                    select(PriceObservation).where(
                        PriceObservation.organization_id == organization_id
                    )
                )
            )
            .scalars()
            .all()
        )
        reviews = list(
            (
                await session.execute(
                    select(ReviewObservation).where(
                        ReviewObservation.organization_id == organization_id
                    )
                )
            )
            .scalars()
            .all()
        )
        competitors = list(
            (
                await session.execute(
                    select(Competitor).where(Competitor.organization_id == organization_id)
                )
            )
            .scalars()
            .all()
        )
        sync_runs = list(
            (
                await session.execute(
                    select(ConnectorSyncRun).where(
                        ConnectorSyncRun.organization_id == organization_id
                    )
                )
            )
            .scalars()
            .all()
        )

        # Duplicate identifier ratio across organization products
        gtins = [p.gtin.strip() for p in products if p.gtin and p.gtin.strip()]
        dup_rate = (
            (Decimal(len(gtins) - len(set(gtins))) / Decimal(len(gtins))) if gtins else Decimal("0")
        )

        # Sync failure rate
        terminal_runs = [
            r for r in sync_runs if r.status in ("completed", "partially_completed", "failed")
        ]
        failed_runs = sum(1 for r in terminal_runs if r.status == "failed")
        sync_failure_rate = (
            (Decimal(failed_runs) / Decimal(len(terminal_runs))) if terminal_runs else Decimal("0")
        )

        price_by_prod: dict[UUID, list[PriceObservation]] = defaultdict(list)
        for obs in prices:
            price_by_prod[obs.product_id].append(obs)

        rev_by_prod: dict[UUID, list[ReviewObservation]] = defaultdict(list)
        for r in reviews:
            if r.product_id:
                rev_by_prod[r.product_id].append(r)

        perm_blocked_any = any(
            (cfg.id in policy_by_cfg and not policy_by_cfg[cfg.id].permission_granted)
            or cfg.lifecycle_state in ("PERMISSION_REQUIRED", "AUTHENTICATION_REQUIRED")
            for cfg in configs
        )

        # Market coverage breakdown
        market_rows: list[dict[str, Any]] = []
        for m in markets:
            m_prods = [p for p in products if p.market_id == m.id]
            m_prices = [obs for obs in prices if obs.market_id == m.id]
            m_fresh = sum(
                1
                for p in m_prods
                if classify_freshness(p.collected_at, stale_days=self.stale_days) == "fresh"
            )
            m_stale = sum(
                1
                for p in m_prods
                if classify_freshness(p.collected_at, stale_days=self.stale_days) == "stale"
            )
            stale_ratio = (Decimal(m_stale) / Decimal(len(m_prods))) if m_prods else Decimal("0")
            avail, reasons = _determine_availability(
                has_products=bool(m_prods),
                has_prices=bool(m_prices),
                has_fresh=m_fresh > 0,
                has_permission_blocked=perm_blocked_any,
                stale_ratio=stale_ratio,
                total_count=len(m_prods),
            )
            enabled_connectors = sorted(
                {
                    cfg.connector_key
                    for cfg in configs
                    if cfg.enabled and (cfg.market_id is None or cfg.market_id == m.id)
                }
            )
            latest_ts: datetime | None = None
            for p in m_prods:
                dt = ensure_utc(p.collected_at)
                if dt and (latest_ts is None or dt > latest_ts):
                    latest_ts = dt

            market_rows.append(
                {
                    "market_id": str(m.id),
                    "country_code": m.country_code,
                    "country_name": m.name,
                    "primary_currency": m.currency_code,
                    "supported_languages": list(
                        getattr(m, "supported_languages", ["en"]) or ["en"]
                    ),
                    "timezone": m.timezone,
                    "availability_state": avail.value,
                    "product_count": len(m_prods),
                    "price_count": len(m_prices),
                    "competitor_count": len({c.id for c in competitors if c.market_id == m.id}),
                    "review_count": sum(len(rev_by_prod.get(p.id, [])) for p in m_prods),
                    "enabled_connectors": enabled_connectors,
                    "fresh_ratio": _q(
                        Decimal(m_fresh) / Decimal(len(m_prods)) if m_prods else Decimal("0")
                    ),
                    "last_observed_at": latest_ts.isoformat() if latest_ts else None,
                    "explanations": reasons,
                }
            )

        # Provider / Source breakdown
        source_rows: list[dict[str, Any]] = []
        prods_by_src: dict[UUID, list[Product]] = defaultdict(list)
        for p in products:
            prods_by_src[p.source_id].append(p)
        prices_by_src: dict[UUID, list[PriceObservation]] = defaultdict(list)
        for obs in prices:
            prices_by_src[obs.source_id].append(obs)
        revs_by_src: dict[UUID, list[ReviewObservation]] = defaultdict(list)
        for rev in reviews:
            if rev.source_id:
                revs_by_src[rev.source_id].append(rev)

        for src in sources:
            sp = prods_by_src.get(src.id, [])
            spr = prices_by_src.get(src.id, [])
            srev = revs_by_src.get(src.id, [])
            fresh_cnt = sum(
                1
                for p in sp
                if classify_freshness(p.collected_at, stale_days=self.stale_days) == "fresh"
            )
            stale_cnt = sum(
                1
                for p in sp
                if classify_freshness(p.collected_at, stale_days=self.stale_days) == "stale"
            )
            stale_ratio = (Decimal(stale_cnt) / Decimal(len(sp))) if sp else Decimal("0")
            avail, reasons = _determine_availability(
                has_products=bool(sp),
                has_prices=bool(spr),
                has_fresh=fresh_cnt > 0,
                has_permission_blocked=False,
                stale_ratio=stale_ratio,
                total_count=len(sp),
            )
            source_rows.append(
                {
                    "source_id": str(src.id),
                    "source_key": src.source_key,
                    "name": src.name,
                    "source_type": src.source_type,
                    "supported_countries": list(src.supported_countries),
                    "availability_state": avail.value,
                    "product_count": len(sp),
                    "price_count": len(spr),
                    "review_count": len(srev),
                    "fresh_count": fresh_cnt,
                    "stale_count": stale_cnt,
                    "last_collected_at": (
                        ensure_utc(src.last_collected_at).isoformat()
                        if src.last_collected_at
                        else None
                    ),
                    "explanations": reasons,
                }
            )

        # Product category breakdown
        by_cat: dict[str, list[Product]] = defaultdict(list)
        for p in products:
            cat = (p.category or "uncategorized").strip()
            by_cat[cat].append(p)
        category_rows = []
        for cat, cat_prods in sorted(by_cat.items()):
            cat_prices = sum(len(price_by_prod.get(p.id, [])) for p in cat_prods)
            cat_reviews = sum(len(rev_by_prod.get(p.id, [])) for p in cat_prods)
            with_id = sum(1 for p in cat_prods if p.gtin or p.sku or p.model_number)
            category_rows.append(
                {
                    "category": cat,
                    "product_count": len(cat_prods),
                    "price_count": cat_prices,
                    "review_count": cat_reviews,
                    "identifier_completeness": _q(
                        Decimal(with_id) / Decimal(len(cat_prods)) if cat_prods else Decimal("0")
                    ),
                }
            )

        # Product completeness rows
        product_rows = []
        for p in products[:100]:
            p_prices = price_by_prod.get(p.id, [])
            p_revs = rev_by_prod.get(p.id, [])
            missing_fields = []
            if not p.brand:
                missing_fields.append("brand")
            if not (p.gtin or p.sku or p.model_number):
                missing_fields.append("identifier")
            if not (p.specifications or {}):
                missing_fields.append("specifications")
            if not p_prices:
                missing_fields.append("price_observation")
            if not p_revs:
                missing_fields.append("reviews")
            src_obj = source_by_id.get(p.source_id)
            product_rows.append(
                {
                    "product_id": str(p.id),
                    "title": p.title,
                    "source_key": src_obj.source_key if src_obj else None,
                    "freshness": classify_freshness(p.collected_at, stale_days=self.stale_days),
                    "has_price": bool(p_prices),
                    "review_count": len(p_revs),
                    "missing_fields": missing_fields,
                }
            )

        # Global composite summary + honest missing-data list
        missing_info = dq_base.get("missing_information") or {}
        fresh_brk = dq_base.get("freshness_breakdown") or {}
        has_any_reviews = len(reviews) > 0 or int(missing_info.get("missing_reviews", 0)) < len(
            products
        )
        global_state = (
            AvailabilityState.UNAVAILABLE
            if not products
            else (
                AvailabilityState.PARTIALLY_AVAILABLE
                if not has_any_reviews or int(fresh_brk.get("stale", 0)) > 0
                else AvailabilityState.AVAILABLE
            )
        )
        float_components = {k: float(v) for k, v in (dq_base.get("components") or {}).items()}

        return {
            "organization_id": str(organization_id),
            "global_availability_state": global_state.value,
            "summary": {
                "products_count": len(products),
                "competitors_count": len(competitors),
                "prices_count": len(prices),
                "reviews_count": len(reviews),
                "duplicate_gtin_rate": _q(dup_rate),
                "sync_failure_rate": _q(sync_failure_rate),
                "trust_score": float(dq_base.get("overall_trust_score") or 0.0),
                "trust_components": float_components,
                "methodology": dq_base["methodology"],
                "freshness": fresh_brk,
                "missing_fields_audit": missing_info,
                "missing_data_explanations": dq_base["limitations"],
            },
            "markets": market_rows,
            "sources": source_rows,
            "categories": category_rows,
            "products": product_rows,
            "merchants": [
                {
                    "competitor_id": str(c.id),
                    "name": c.name,
                    "domain": c.domain,
                    "source_key": c.source_key,
                    "product_count": sum(1 for p in products if p.competitor_id == c.id),
                }
                for c in competitors[:100]
            ],
        }
