"""Deterministic Competitive Pricing Analytics and Historical Basket Index engine."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import asc, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.analytics.common import (
    build_validated_match_groups,
    classify_freshness,
    decimal_mean,
    decimal_median,
    ensure_utc,
)
from app.analytics.currency_conversion import (
    FallbackPolicy,
    apply_exchange_rate_quote,
)
from app.analytics.fx_provider import BaseExchangeRateProvider, ExchangeRateQuote
from app.models.price_observation import PriceObservation
from app.models.product import Product

PRICING_METHODOLOGY = (
    "All price statistics (min, max, mean, median, range, discount %, movement %) are computed "
    "deterministically in Decimal over append-only PriceObservations separated by native "
    "currency unless converted via Frankfurter API v2 / configured FX with historical "
    "date-matched observation_date provenance (no silent substitution of today's rate). "
    "Cross-competitor and cross-country diffs compare ONLY products linked by validated "
    "ProductMatchResult equivalence records (GTIN/SKU/model-verified). Missing prices are counted "
    "separately from zero-valued observations."
)

INDEX_METHODOLOGY = (
    "Historical Pricing Index (Base = 100.0000): equal-weight basket index where products with "
    "a non-zero baseline price p_{i,0} contribute daily normalized ratio "
    "100 * (p_{i,t} / p_{i,0}) in target currency using date-matched historical FX rates (or "
    "dominant single native currency). Zero-price and FX-unavailable points are excluded cleanly."
)


class PricingAnalyticsService:
    """Computes pricing summaries, discount metrics, match differentials, and historical indices."""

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

    async def compute_pricing_analytics(
        self,
        session: AsyncSession,
        *,
        organization_id: UUID,
        country_code: str | None = None,
        target_currency: str | None = None,
        competitor_id: UUID | None = None,
        product_id: UUID | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        norm_country = country_code.strip().upper() if country_code else None
        norm_target_curr = target_currency.strip().upper() if target_currency else None
        dt_from = ensure_utc(date_from)
        dt_to = ensure_utc(date_to)

        prod_stmt = (
            select(Product)
            .options(selectinload(Product.competitor), selectinload(Product.market))
            .where(Product.organization_id == organization_id)
        )
        if competitor_id is not None:
            prod_stmt = prod_stmt.where(Product.competitor_id == competitor_id)
        if product_id is not None:
            prod_stmt = prod_stmt.where(Product.id == product_id)
        products = list((await session.execute(prod_stmt)).scalars().all())
        if norm_country:
            products = [
                p
                for p in products
                if p.market and p.market.country_code.strip().upper() == norm_country
            ]
        product_map = {p.id: p for p in products}

        obs_stmt = (
            select(PriceObservation)
            .options(
                selectinload(PriceObservation.product).selectinload(Product.competitor),
                selectinload(PriceObservation.market),
            )
            .where(PriceObservation.organization_id == organization_id)
            .order_by(asc(PriceObservation.observed_at), asc(PriceObservation.created_at))
        )
        if product_id is not None:
            obs_stmt = obs_stmt.where(PriceObservation.product_id == product_id)
        if dt_from is not None:
            obs_stmt = obs_stmt.where(PriceObservation.observed_at >= dt_from)
        if dt_to is not None:
            obs_stmt = obs_stmt.where(PriceObservation.observed_at <= dt_to)

        raw_obs = list((await session.execute(obs_stmt)).scalars().all())
        filtered_obs = [
            obs
            for obs in raw_obs
            if (
                norm_country is None
                or (obs.market and obs.market.country_code.upper() == norm_country)
            )
            and (
                competitor_id is None
                or (obs.product and obs.product.competitor_id == competitor_id)
            )
        ]

        match_groups = await build_validated_match_groups(session, organization_id)
        fx_cache: dict[tuple[str, str, date | None], ExchangeRateQuote] = {}
        today_utc = datetime.now(UTC).date()

        async def _get_fx(
            src_curr: str, obs_dt: datetime | None
        ) -> tuple[ExchangeRateQuote | None, date | None]:
            if not norm_target_curr:
                return None, None
            obs_utc = ensure_utc(obs_dt)
            req_date: date | None = (
                obs_utc.date() if (obs_utc is not None and obs_utc.date() < today_utc) else None
            )
            key = (src_curr, norm_target_curr, req_date)
            if key not in fx_cache:
                fx_cache[key] = await self.fx_provider.get_rate(
                    from_currency=src_curr,
                    to_currency=norm_target_curr,
                    observation_date=req_date,
                    fallback_policy=self.fallback_policy,
                )
            return fx_cache[key], req_date

        grouped_obs: dict[tuple[UUID, str], list[PriceObservation]] = defaultdict(list)
        zero_price_count = 0
        unverified_price_count = 0
        observed_product_ids: set[UUID] = set()
        for obs in filtered_obs:
            observed_product_ids.add(obs.product_id)
            if obs.price_amount == Decimal("0"):
                zero_price_count += 1
            if obs.data_quality_status != "valid":
                unverified_price_count += 1
            grouped_obs[(obs.product_id, obs.currency_code.upper())].append(obs)

        missing_price_products = [
            {
                "product_id": str(p.id),
                "title": p.title,
                "brand": p.brand,
                "country_code": p.market.country_code if p.market else None,
            }
            for p in products
            if p.id not in observed_product_ids
        ]

        all_summaries: list[dict[str, Any]] = []
        for (pid, curr), series in grouped_obs.items():
            latest = series[-1]
            earliest = series[0]
            prod = latest.product or product_map.get(pid)
            amounts = [item.price_amount for item in series]
            lowest = min(amounts).quantize(Decimal("0.0001"))
            highest = max(amounts).quantize(Decimal("0.0001"))
            current = latest.price_amount.quantize(Decimal("0.0001"))
            avg = decimal_mean(amounts)
            med = decimal_median(amounts)
            price_range = (highest - lowest).quantize(Decimal("0.0001"))

            discount_pct: Decimal | None = None
            if (
                latest.original_price_amount is not None
                and latest.original_price_amount > Decimal("0")
                and current <= latest.original_price_amount
            ):
                discount_pct = (
                    ((latest.original_price_amount - current) / latest.original_price_amount)
                    * Decimal("100")
                ).quantize(Decimal("0.01"))

            movement_pct: Decimal | None = None
            movement_amt: Decimal | None = None
            if len(series) >= 2 and earliest.price_amount > Decimal("0"):
                movement_amt = (current - earliest.price_amount).quantize(Decimal("0.0001"))
                movement_pct = ((movement_amt / earliest.price_amount) * Decimal("100")).quantize(
                    Decimal("0.01")
                )

            fx_quote, fx_req_date = await _get_fx(curr, latest.observed_at)
            converted_current: str | None = None
            converted_display: str | None = None
            conversion_status = "native"
            fx_source: str | None = None
            fx_rate: str | None = None
            fx_ts: str | None = None
            fx_date: str | None = None
            fx_rate_type: str | None = None
            fx_provider_key: str | None = None
            fx_fallback_applied = False
            fx_unavailable_reason: str | None = None
            if fx_quote is not None and norm_target_curr:
                conv = apply_exchange_rate_quote(
                    amount=current,
                    from_currency=curr,
                    to_currency=norm_target_curr,
                    quote=fx_quote,
                    requested_date=fx_req_date,
                    fallback_policy=self.fallback_policy,
                )
                conversion_status = conv.conversion_status
                fx_source = conv.fx_source
                fx_rate_type = conv.rate_type
                fx_provider_key = conv.provider_key
                fx_fallback_applied = conv.fallback_applied
                fx_date = conv.observation_date.isoformat() if conv.observation_date else None
                fx_ts = conv.rate_timestamp.isoformat() if conv.rate_timestamp else None
                if conv.converted_amount_analytics is not None and conv.exchange_rate is not None:
                    converted_current = str(conv.converted_amount_analytics)
                    converted_display = (
                        str(conv.converted_amount) if conv.converted_amount is not None else None
                    )
                    fx_rate = str(conv.exchange_rate)
                else:
                    fx_unavailable_reason = conv.unavailable_reason

            all_summaries.append(
                {
                    "product_id": str(pid),
                    "product_title": prod.title if prod else str(pid),
                    "brand": prod.brand if prod else None,
                    "competitor_id": (
                        str(prod.competitor_id) if prod and prod.competitor_id else None
                    ),
                    "competitor_name": (prod.competitor.name if prod and prod.competitor else None),
                    "country_code": latest.market.country_code if latest.market else None,
                    "currency_code": curr,
                    "match_group_key": match_groups.get(pid),
                    "current_price": str(current),
                    "lowest_price": str(lowest),
                    "highest_price": str(highest),
                    "average_price": str(avg),
                    "median_price": str(med),
                    "price_range": str(price_range),
                    "original_price": (
                        str(latest.original_price_amount.quantize(Decimal("0.0001")))
                        if latest.original_price_amount is not None
                        else None
                    ),
                    "discount_percent": str(discount_pct) if discount_pct is not None else None,
                    "price_change_amount": str(movement_amt) if movement_amt is not None else None,
                    "price_change_percent": str(movement_pct) if movement_pct is not None else None,
                    "is_zero_price": current == Decimal("0"),
                    "observation_count": len(series),
                    "availability": latest.availability,
                    "latest_observed_at": ensure_utc(latest.observed_at).isoformat(),  # type: ignore[union-attr]
                    "data_freshness": classify_freshness(
                        latest.observed_at, stale_days=self.stale_days
                    ),
                    "target_currency": norm_target_curr,
                    "converted_current_price": converted_current,
                    "converted_display_price": converted_display,
                    "conversion_status": conversion_status,
                    "fx_source": fx_source,
                    "exchange_rate_used": fx_rate,
                    "exchange_rate_timestamp": fx_ts,
                    "exchange_rate_date": fx_date,
                    "fx_rate_type": fx_rate_type,
                    "fx_provider_key": fx_provider_key,
                    "fx_fallback_applied": fx_fallback_applied,
                    "fx_unavailable_reason": fx_unavailable_reason,
                    "data_quality_status": latest.data_quality_status,
                    "is_verified_market_price": latest.data_quality_status == "valid",
                    "source_url": latest.source_url,
                }
            )

        all_summaries.sort(key=lambda item: (item["product_title"], item["currency_code"]))
        total_summaries = len(all_summaries)
        paged_summaries = all_summaries[offset : offset + limit]

        # Validated cross-competitor & cross-country comparisons strictly inside match groups
        match_differentials = self._compute_validated_match_differentials(
            all_summaries,
            target_currency=norm_target_curr,
        )

        return {
            "total_count": total_summaries,
            "limit": limit,
            "offset": offset,
            "target_currency": norm_target_curr,
            "zero_price_observations_count": zero_price_count,
            "unverified_price_observations_count": unverified_price_count,
            "missing_price_products_count": len(missing_price_products),
            "missing_price_products": missing_price_products[:25],
            "fx_quotes_used": [_serialize_fx_quote(q) for q in fx_cache.values()],
            "summaries": paged_summaries,
            "competitor_differences": match_differentials["competitor_differences"],
            "country_differences": match_differentials["country_differences"],
            "methodology": PRICING_METHODOLOGY,
        }

    def _compute_validated_match_differentials(
        self,
        summaries: list[dict[str, Any]],
        *,
        target_currency: str | None,
    ) -> dict[str, list[dict[str, Any]]]:
        by_match: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for item in summaries:
            mg = item.get("match_group_key")
            if mg:
                by_match[mg].append(item)

        competitor_diffs: list[dict[str, Any]] = []
        country_diffs: list[dict[str, Any]] = []

        for match_key, items in by_match.items():
            # Comparable numeric prices: converted to target_currency or native single currency
            comparable_buckets: dict[str, list[tuple[dict[str, Any], Decimal]]] = defaultdict(list)
            for item in items:
                if target_currency and item.get("converted_current_price") is not None:
                    comparable_buckets[target_currency].append(
                        (item, Decimal(item["converted_current_price"]))
                    )
                elif not target_currency:
                    comparable_buckets[item["currency_code"]].append(
                        (item, Decimal(item["current_price"]))
                    )

            for curr, pairs in comparable_buckets.items():
                if len(pairs) < 2:
                    continue
                pairs_sorted = sorted(pairs, key=lambda pair: pair[1])
                low_item, low_val = pairs_sorted[0]
                high_item, high_val = pairs_sorted[-1]
                spread = (high_val - low_val).quantize(Decimal("0.0001"))
                spread_pct = (
                    ((spread / low_val) * Decimal("100")).quantize(Decimal("0.01"))
                    if low_val > Decimal("0")
                    else None
                )

                distinct_competitors = {
                    it.get("competitor_name") or it["product_id"] for it, _ in pairs
                }
                if len(distinct_competitors) >= 2:
                    competitor_diffs.append(
                        {
                            "match_group_key": match_key,
                            "currency_code": curr,
                            "lowest_product_id": low_item["product_id"],
                            "lowest_product_title": low_item["product_title"],
                            "lowest_competitor": low_item.get("competitor_name"),
                            "lowest_price": str(low_val),
                            "highest_product_id": high_item["product_id"],
                            "highest_product_title": high_item["product_title"],
                            "highest_competitor": high_item.get("competitor_name"),
                            "highest_price": str(high_val),
                            "spread_amount": str(spread),
                            "spread_percent": str(spread_pct) if spread_pct is not None else None,
                            "compared_count": len(pairs),
                        }
                    )

                distinct_countries = {
                    it.get("country_code") for it, _ in pairs if it.get("country_code")
                }
                if len(distinct_countries) >= 2:
                    country_diffs.append(
                        {
                            "match_group_key": match_key,
                            "currency_code": curr,
                            "countries": sorted(distinct_countries),
                            "lowest_country": low_item.get("country_code"),
                            "lowest_price": str(low_val),
                            "highest_country": high_item.get("country_code"),
                            "highest_price": str(high_val),
                            "spread_amount": str(spread),
                            "spread_percent": str(spread_pct) if spread_pct is not None else None,
                        }
                    )

        return {
            "competitor_differences": competitor_diffs,
            "country_differences": country_diffs,
        }

    async def compute_pricing_history(
        self,
        session: AsyncSession,
        *,
        organization_id: UUID,
        product_id: UUID | None = None,
        country_code: str | None = None,
        target_currency: str | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        limit: int = 200,
        offset: int = 0,
    ) -> dict[str, Any]:
        norm_country = country_code.strip().upper() if country_code else None
        norm_target_curr = target_currency.strip().upper() if target_currency else None
        dt_from = ensure_utc(date_from)
        dt_to = ensure_utc(date_to)

        stmt = (
            select(PriceObservation)
            .options(
                selectinload(PriceObservation.product).selectinload(Product.competitor),
                selectinload(PriceObservation.market),
            )
            .where(PriceObservation.organization_id == organization_id)
            .order_by(asc(PriceObservation.observed_at), asc(PriceObservation.created_at))
        )
        if product_id is not None:
            stmt = stmt.where(PriceObservation.product_id == product_id)
        if dt_from is not None:
            stmt = stmt.where(PriceObservation.observed_at >= dt_from)
        if dt_to is not None:
            stmt = stmt.where(PriceObservation.observed_at <= dt_to)

        rows = list((await session.execute(stmt)).scalars().all())
        if norm_country:
            rows = [
                row
                for row in rows
                if row.market and row.market.country_code.strip().upper() == norm_country
            ]

        fx_cache: dict[tuple[str, str, date | None], ExchangeRateQuote] = {}
        today_utc = datetime.now(UTC).date()
        series: list[dict[str, Any]] = []
        # For pricing index: group by (product_id, currency) and track comparable points
        index_points_by_day: dict[str, dict[str, list[Decimal]]] = defaultdict(
            lambda: defaultdict(list)
        )
        baselines_by_prod_curr: dict[tuple[UUID, str], Decimal] = {}

        for row in rows:
            curr = row.currency_code.upper()
            obs_utc = ensure_utc(row.observed_at)
            assert obs_utc is not None
            day_key = obs_utc.strftime("%Y-%m-%d")

            converted_amount: Decimal | None = None
            converted_display_amount: str | None = None
            conversion_status = row.conversion_status
            fx_source: str | None = None
            fx_rate: str | None = None
            fx_ts: str | None = None
            fx_date: str | None = None
            fx_rate_type: str | None = None
            fx_provider_key: str | None = None
            fx_fallback_applied = False
            fx_unavailable_reason: str | None = None

            if norm_target_curr:
                req_date: date | None = obs_utc.date() if obs_utc.date() < today_utc else None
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
                    amount=row.price_amount,
                    from_currency=curr,
                    to_currency=norm_target_curr,
                    quote=quote,
                    requested_date=req_date,
                    fallback_policy=self.fallback_policy,
                )
                conversion_status = conv.conversion_status
                fx_source = conv.fx_source
                fx_rate_type = conv.rate_type
                fx_provider_key = conv.provider_key
                fx_fallback_applied = conv.fallback_applied
                fx_date = conv.observation_date.isoformat() if conv.observation_date else None
                fx_ts = conv.rate_timestamp.isoformat() if conv.rate_timestamp else None
                if conv.converted_amount_analytics is not None and conv.exchange_rate is not None:
                    converted_amount = conv.converted_amount_analytics
                    converted_display_amount = (
                        str(conv.converted_amount) if conv.converted_amount is not None else None
                    )
                    fx_rate = str(conv.exchange_rate)
                else:
                    fx_unavailable_reason = conv.unavailable_reason

            # Accumulate basket index series strictly using valid positive numeric amounts
            eff_curr = (
                norm_target_curr
                if converted_amount is not None
                else (curr if not norm_target_curr else None)
            )
            eff_price = (
                converted_amount
                if converted_amount is not None
                else (row.price_amount if not norm_target_curr else None)
            )
            if eff_curr and eff_price is not None and eff_price > Decimal("0"):
                bkey = (row.product_id, eff_curr)
                if bkey not in baselines_by_prod_curr:
                    baselines_by_prod_curr[bkey] = eff_price
                ratio = (eff_price / baselines_by_prod_curr[bkey]) * Decimal("100")
                index_points_by_day[eff_curr][day_key].append(ratio)

            series.append(
                {
                    "price_observation_id": str(row.id),
                    "product_id": str(row.product_id),
                    "product_title": row.product.title if row.product else str(row.product_id),
                    "competitor_name": (
                        row.product.competitor.name
                        if row.product and row.product.competitor
                        else None
                    ),
                    "country_code": row.market.country_code if row.market else None,
                    "currency_code": curr,
                    "price_amount": str(row.price_amount.quantize(Decimal("0.0001"))),
                    "original_price_amount": (
                        str(row.original_price_amount.quantize(Decimal("0.0001")))
                        if row.original_price_amount is not None
                        else None
                    ),
                    "is_discounted": row.is_discounted,
                    "target_currency": norm_target_curr,
                    "converted_price_amount": (
                        str(converted_amount) if converted_amount is not None else None
                    ),
                    "converted_display_amount": converted_display_amount,
                    "conversion_status": conversion_status,
                    "fx_source": fx_source,
                    "exchange_rate_used": fx_rate,
                    "exchange_rate_timestamp": fx_ts,
                    "exchange_rate_date": fx_date,
                    "fx_rate_type": fx_rate_type,
                    "fx_provider_key": fx_provider_key,
                    "fx_fallback_applied": fx_fallback_applied,
                    "fx_unavailable_reason": fx_unavailable_reason,
                    "observed_at": obs_utc.isoformat(),
                    "source_url": row.source_url,
                }
            )

        pricing_index: list[dict[str, Any]] = []
        for idx_curr, day_map in sorted(index_points_by_day.items()):
            for day_str, ratios in sorted(day_map.items()):
                idx_val = decimal_mean(ratios)
                pricing_index.append(
                    {
                        "date": day_str,
                        "currency_code": idx_curr,
                        "index_value": str(idx_val),
                        "constituents_count": len(ratios),
                    }
                )

        total_count = len(series)
        return {
            "total_count": total_count,
            "limit": limit,
            "offset": offset,
            "target_currency": norm_target_curr,
            "fx_quotes_used": [_serialize_fx_quote(q) for q in fx_cache.values()],
            "observations": series[offset : offset + limit],
            "pricing_index": pricing_index,
            "methodology": INDEX_METHODOLOGY,
        }


def _serialize_fx_quote(q: ExchangeRateQuote) -> dict[str, Any]:
    return {
        "from_currency": q.base_currency,
        "to_currency": q.quote_currency,
        "rate": str(q.rate) if q.rate is not None else None,
        "fx_source": q.fx_source,
        "rate_timestamp": q.rate_timestamp.isoformat() if q.rate_timestamp else None,
        "observation_date": q.observation_date.isoformat() if q.observation_date else None,
        "provider_key": q.provider_key,
        "rate_type": q.rate_type,
        "api_version": q.api_version,
        "provider_attribution": (
            list(q.provider_attribution) if q.provider_attribution is not None else None
        ),
        "fallback_applied": q.fallback_applied,
        "fallback_reason": q.fallback_reason,
        "is_available": q.is_available,
        "unavailable_reason": q.unavailable_reason,
    }
