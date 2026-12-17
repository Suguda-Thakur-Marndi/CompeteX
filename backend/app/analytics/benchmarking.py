"""Deterministic Competitor Benchmarking engine built strictly from collected data."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.analytics.common import (
    classify_freshness,
    decimal_mean,
    ensure_utc,
    extract_product_rating,
)
from app.analytics.currency_conversion import FallbackPolicy, apply_exchange_rate_quote
from app.analytics.fx_provider import BaseExchangeRateProvider, ExchangeRateQuote
from app.models.competitor import Competitor
from app.models.price_observation import PriceObservation
from app.models.product import Product

BENCHMARK_METHODOLOGY = (
    "Competitor benchmarks aggregate only persisted Competitor, Product, ProductVariant, "
    "PriceObservation, and Schema.org rating records within the organization. Price positioning "
    "ranks are computed strictly within comparable currency cohorts (native single currency or "
    "FX-converted target currency). Catalog counts never imply revenue, sales volume, or share."
)


class CompetitorBenchmarkingService:
    """Compares competitors across breadth, variants, specs, pricing, ratings, and regions."""

    def __init__(
        self,
        *,
        fx_provider: BaseExchangeRateProvider,
        stale_days: int = 30,
        fallback_policy: FallbackPolicy = "strict",
    ) -> None:
        self.fx_provider = fx_provider
        self.stale_days = stale_days
        self.fallback_policy: FallbackPolicy = fallback_policy

    async def compute_benchmarks(
        self,
        session: AsyncSession,
        *,
        organization_id: UUID,
        country_code: str | None = None,
        target_currency: str | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        norm_country = country_code.strip().upper() if country_code else None
        norm_target_curr = target_currency.strip().upper() if target_currency else None
        dt_from = ensure_utc(date_from)
        dt_to = ensure_utc(date_to)

        comp_stmt = select(Competitor).where(Competitor.organization_id == organization_id)
        competitors = list((await session.execute(comp_stmt)).scalars().all())

        prod_stmt = (
            select(Product)
            .options(
                selectinload(Product.variants),
                selectinload(Product.market),
                selectinload(Product.competitor),
            )
            .where(Product.organization_id == organization_id)
        )
        all_products = list((await session.execute(prod_stmt)).scalars().all())
        if norm_country:
            all_products = [
                p
                for p in all_products
                if p.market and p.market.country_code.strip().upper() == norm_country
            ]

        price_stmt = (
            select(PriceObservation)
            .options(selectinload(PriceObservation.market))
            .where(PriceObservation.organization_id == organization_id)
            .order_by(PriceObservation.observed_at.asc())
        )
        if dt_from is not None:
            price_stmt = price_stmt.where(PriceObservation.observed_at >= dt_from)
        if dt_to is not None:
            price_stmt = price_stmt.where(PriceObservation.observed_at <= dt_to)
        all_prices = list((await session.execute(price_stmt)).scalars().all())
        if norm_country:
            all_prices = [
                obs
                for obs in all_prices
                if obs.market and obs.market.country_code.strip().upper() == norm_country
            ]

        prices_by_product: dict[UUID, list[PriceObservation]] = defaultdict(list)
        for obs in all_prices:
            prices_by_product[obs.product_id].append(obs)

        products_by_comp: dict[UUID, list[Product]] = defaultdict(list)
        for prod in all_products:
            if prod.competitor_id is not None:
                products_by_comp[prod.competitor_id].append(prod)

        fx_cache: dict[tuple[str, str, date | None], ExchangeRateQuote] = {}
        today_utc = datetime.now(UTC).date()

        async def _convert_price(
            amount: Decimal, src_curr: str, obs_dt: datetime | None
        ) -> tuple[Decimal | None, str]:
            curr = src_curr.upper()
            if not norm_target_curr:
                return amount, curr
            if curr == norm_target_curr:
                return amount, norm_target_curr
            obs_utc = ensure_utc(obs_dt)
            req_date: date | None = (
                obs_utc.date() if (obs_utc is not None and obs_utc.date() < today_utc) else None
            )
            key = (curr, norm_target_curr, req_date)
            if key not in fx_cache:
                fx_cache[key] = await self.fx_provider.get_rate(
                    from_currency=curr,
                    to_currency=norm_target_curr,
                    observation_date=req_date,
                    fallback_policy=self.fallback_policy,
                )
            quote = fx_cache[key]
            conv = apply_exchange_rate_quote(
                amount=amount,
                from_currency=curr,
                to_currency=norm_target_curr,
                quote=quote,
                requested_date=req_date,
                fallback_policy=self.fallback_policy,
            )
            if conv.converted_amount_analytics is not None:
                return conv.converted_amount_analytics, norm_target_curr
            return None, curr

        benchmarks: list[dict[str, Any]] = []
        for comp in competitors:
            comp_products = products_by_comp.get(comp.id, [])
            if norm_country and not comp_products:
                continue

            categories = {
                p.category.strip() for p in comp_products if p.category and p.category.strip()
            }
            countries = {
                p.market.country_code.upper()
                for p in comp_products
                if p.market and p.market.country_code
            }
            variants_count = sum(len(p.variants or []) for p in comp_products)

            completeness_scores: list[Decimal] = []
            spec_keys: set[str] = set()
            ratings: list[Decimal] = []
            total_rating_count = 0
            in_stock_count = 0
            avail_known_count = 0
            latest_obs_ts: datetime | None = None
            historical_changes = 0

            price_values_by_curr: dict[str, list[Decimal]] = defaultdict(list)

            for p in comp_products:
                col_ts = ensure_utc(p.collected_at)
                if col_ts and (latest_obs_ts is None or col_ts > latest_obs_ts):
                    latest_obs_ts = col_ts

                specs = p.specifications if isinstance(p.specifications, dict) else {}
                spec_keys.update(str(k) for k in specs)
                # Spec completeness across brand, model/sku, gtin, category, specifications
                filled = sum(
                    1
                    for v in (p.brand, p.model_number or p.sku, p.gtin, p.category, specs or None)
                    if v
                )
                completeness_scores.append(
                    (Decimal(filled) / Decimal("5")).quantize(Decimal("0.0001"))
                )

                if p.availability:
                    avail_known_count += 1
                    if p.availability == "in_stock":
                        in_stock_count += 1

                r_val, r_cnt = extract_product_rating(p)
                if r_val is not None:
                    ratings.append(r_val)
                    total_rating_count += r_cnt or 1

                p_series = prices_by_product.get(p.id, [])
                if p_series:
                    latest_price = p_series[-1]
                    lp_ts = ensure_utc(latest_price.observed_at)
                    if lp_ts and (latest_obs_ts is None or lp_ts > latest_obs_ts):
                        latest_obs_ts = lp_ts
                    conv_amt, eff_curr = await _convert_price(
                        latest_price.price_amount,
                        latest_price.currency_code,
                        latest_price.observed_at,
                    )
                    if conv_amt is not None:
                        price_values_by_curr[eff_curr].append(conv_amt)

                    distinct_amounts = {obs.price_amount for obs in p_series}
                    if len(distinct_amounts) > 1:
                        historical_changes += len(distinct_amounts) - 1

            # Choose dominant comparable currency bucket for positioning summary
            dominant_curr: str | None = None
            dominant_prices: list[Decimal] = []
            if price_values_by_curr:
                dominant_curr, dominant_prices = max(
                    price_values_by_curr.items(),
                    key=lambda kv: len(kv[1]),
                )

            avg_price = decimal_mean(dominant_prices) if dominant_prices else None
            min_price = (
                min(dominant_prices).quantize(Decimal("0.0001")) if dominant_prices else None
            )
            max_price = (
                max(dominant_prices).quantize(Decimal("0.0001")) if dominant_prices else None
            )
            avg_rating = (
                (sum(ratings, Decimal("0")) / Decimal(len(ratings))).quantize(Decimal("0.01"))
                if ratings
                else None
            )
            avail_rate = (
                (Decimal(in_stock_count) / Decimal(avail_known_count)).quantize(Decimal("0.0001"))
                if avail_known_count > 0
                else None
            )
            spec_ratio = (
                decimal_mean(completeness_scores) if completeness_scores else Decimal("0.0000")
            )

            benchmarks.append(
                {
                    "competitor_id": str(comp.id),
                    "competitor_name": comp.name,
                    "domain": comp.domain,
                    "website_url": comp.website_url,
                    "source_key": comp.source_key,
                    "catalog_breadth": len(comp_products),
                    "categories_count": len(categories),
                    "categories": sorted(categories),
                    "variants_count": variants_count,
                    "spec_completeness_ratio": str(spec_ratio),
                    "specification_keys": sorted(spec_keys),
                    "currency_code": dominant_curr,
                    "avg_price": str(avg_price) if avg_price is not None else None,
                    "min_price": str(min_price) if min_price is not None else None,
                    "max_price": str(max_price) if max_price is not None else None,
                    "price_position_rank": None,
                    "price_position_label": None,
                    "avg_rating": str(avg_rating) if avg_rating is not None else None,
                    "rating_count": total_rating_count,
                    "availability_rate": str(avail_rate) if avail_rate is not None else None,
                    "countries_covered": sorted(countries),
                    "historical_price_changes": historical_changes,
                    "latest_observed_at": latest_obs_ts.isoformat() if latest_obs_ts else None,
                    "data_freshness": classify_freshness(latest_obs_ts, stale_days=self.stale_days),
                    "product_ids": [str(p.id) for p in comp_products],
                }
            )

        # Rank price positioning strictly within comparable currency cohorts
        by_curr: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for row in benchmarks:
            if row["currency_code"] and row["avg_price"] is not None:
                by_curr[row["currency_code"]].append(row)

        for _, group in by_curr.items():
            ordered = sorted(group, key=lambda r: Decimal(r["avg_price"]))
            n = len(ordered)
            for idx, item in enumerate(ordered):
                item["price_position_rank"] = idx + 1
                if n == 1:
                    item["price_position_label"] = "single_competitor"
                elif idx == 0:
                    item["price_position_label"] = "lowest_observed"
                elif idx == n - 1:
                    item["price_position_label"] = "highest_observed"
                else:
                    item["price_position_label"] = "mid_range"

        benchmarks.sort(key=lambda r: (-r["catalog_breadth"], r["competitor_name"]))
        total_count = len(benchmarks)
        return {
            "total_count": total_count,
            "limit": limit,
            "offset": offset,
            "target_currency": norm_target_curr,
            "fx_quotes_used": [
                {
                    "from_currency": q.base_currency,
                    "to_currency": q.quote_currency,
                    "rate": str(q.rate) if q.rate is not None else None,
                    "fx_source": q.fx_source,
                    "rate_timestamp": q.rate_timestamp.isoformat() if q.rate_timestamp else None,
                    "observation_date": (
                        q.observation_date.isoformat() if q.observation_date else None
                    ),
                    "provider_key": q.provider_key,
                    "rate_type": q.rate_type,
                    "api_version": q.api_version,
                    "fallback_applied": q.fallback_applied,
                    "is_available": q.is_available,
                    "unavailable_reason": q.unavailable_reason,
                }
                for q in fx_cache.values()
            ],
            "benchmarks": benchmarks[offset : offset + limit],
            "methodology": BENCHMARK_METHODOLOGY,
            "limitations": [
                "Catalog breadth and price averages reflect collected source records only; "
                "revenue, sales volume, and market share are not inferred."
            ],
        }
