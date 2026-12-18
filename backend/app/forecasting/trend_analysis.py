"""Descriptive and trend intelligence for competitor pricing, discounts, and availability."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import asc, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.analytics.common import build_validated_match_groups, classify_freshness
from app.forecasting.data_preparation import TimeSeriesDataPreparer
from app.models.forecasting import ForecastEligibility
from app.models.price_observation import PriceObservation
from app.models.product import DataQualityStatus, Product


class MarketTrendAnalyzer:
    """Computes evidence-backed competitor, discount, and availability trends cleanly."""

    def __init__(self, *, stale_days: int = 30) -> None:
        self.stale_days = stale_days

    async def get_price_trends(
        self,
        session: AsyncSession,
        *,
        organization_id: UUID,
        window_days: int = 90,
        limit: int = 25,
    ) -> dict[str, Any]:
        preparer = TimeSeriesDataPreparer(stale_days=self.stale_days)
        prods = list(
            (
                await session.execute(
                    select(Product)
                    .options(selectinload(Product.competitor), selectinload(Product.market))
                    .where(Product.organization_id == organization_id)
                    .limit(limit)
                )
            )
            .scalars()
            .all()
        )
        items: list[dict[str, Any]] = []
        for prod in prods:
            series = await preparer.prepare_series(
                session,
                organization_id=organization_id,
                product_id=prod.id,
                window_days=window_days,
            )
            if series is None or not series.daily_series:
                continue
            prices = [p.price for p in series.daily_series]
            first_p, last_p = prices[0], prices[-1]
            pct = (
                ((last_p - first_p) / first_p * 100.0)
                if (len(prices) >= 2 and first_p > 1e-6)
                else 0.0
            )
            direction = (
                "insufficient_span"
                if len(prices) < 3
                else ("upward" if pct >= 3.0 else ("downward" if pct <= -3.0 else "stable"))
            )
            mean_p = sum(prices) / len(prices)
            vol = (
                (sum((x - mean_p) ** 2 for x in prices) / (len(prices) - 1)) ** 0.5 / mean_p * 100.0
                if len(prices) >= 2 and mean_p > 1e-6
                else None
            )
            elig = preparer.assess_eligibility(series)
            items.append(
                {
                    "product_id": str(prod.id),
                    "product_title": prod.title,
                    "competitor_name": prod.competitor.name if prod.competitor else None,
                    "country_code": prod.market.country_code if prod.market else None,
                    "currency_code": series.currency_code,
                    "latest_price": str(series.daily_series[-1].price_decimal),
                    "period_change_pct": round(pct, 2) if len(prices) >= 2 else None,
                    "direction": direction,
                    "volatility_pct": round(vol, 2) if vol is not None else None,
                    "distinct_days": len(series.daily_series),
                    "observation_count": len(series.valid_points),
                    "eligibility_status": elig.overall_status.value,
                    "data_freshness": series.data_freshness,
                }
            )
        return {
            "items": items,
            "methodology": (
                "Chronological price changes computed strictly within identical native currency "
                "using valid positive observations; single-day or <=2-day histories report "
                "insufficient_span rather than extrapolating directional trends."
            ),
        }

    async def get_competitor_trends(
        self,
        session: AsyncSession,
        *,
        organization_id: UUID,
        window_days: int = 90,
    ) -> dict[str, Any]:
        match_groups = await build_validated_match_groups(session, organization_id=organization_id)
        now = datetime.now(UTC)
        since = now - timedelta(days=max(1, window_days))

        obs_rows = list(
            (
                await session.execute(
                    select(PriceObservation)
                    .options(
                        selectinload(PriceObservation.product).selectinload(Product.competitor)
                    )
                    .where(
                        PriceObservation.organization_id == organization_id,
                        PriceObservation.observed_at >= since,
                        PriceObservation.price_amount > Decimal("0"),
                        PriceObservation.data_quality_status != DataQualityStatus.INVALID.value,
                    )
                    .order_by(asc(PriceObservation.observed_at))
                )
            )
            .scalars()
            .all()
        )

        by_comp: dict[str, list[PriceObservation]] = defaultdict(list)
        for ob in obs_rows:
            comp_name = (
                ob.product.competitor.name
                if ob.product and ob.product.competitor
                else "Direct / Unattributed Merchant"
            )
            by_comp[comp_name].append(ob)

        competitors_out: list[dict[str, Any]] = []
        for comp_name, series in sorted(by_comp.items()):
            by_curr: dict[str, list[PriceObservation]] = defaultdict(list)
            for ob in series:
                by_curr[ob.currency_code.strip().upper()].append(ob)

            for curr, c_obs in by_curr.items():
                prices = [float(o.price_amount) for o in c_obs]
                distinct_days = len({o.observed_at.date() for o in c_obs})
                avg_p = sum(prices) / len(prices)
                std_p = (
                    (sum((x - avg_p) ** 2 for x in prices) / (len(prices) - 1)) ** 0.5
                    if len(prices) >= 2
                    else None
                )
                first_p, last_p = prices[0], prices[-1]
                pct_shift = (
                    ((last_p - first_p) / first_p * 100.0)
                    if (len(prices) >= 2 and first_p > 1e-6)
                    else None
                )
                direction = (
                    "insufficient_history"
                    if distinct_days < 3
                    else (
                        "increasing"
                        if (pct_shift or 0) >= 3
                        else ("decreasing" if (pct_shift or 0) <= -3 else "stable")
                    )
                )
                competitors_out.append(
                    {
                        "competitor_name": comp_name,
                        "currency_code": curr,
                        "product_count": len({o.product_id for o in c_obs}),
                        "observation_count": len(c_obs),
                        "distinct_days": distinct_days,
                        "avg_price": round(avg_p, 4),
                        "volatility_pct": round((std_p / avg_p) * 100.0, 2)
                        if (std_p is not None and avg_p > 1e-6)
                        else None,
                        "recent_change_pct": round(pct_shift, 2) if pct_shift is not None else None,
                        "trend_direction": direction,
                        "forecast_status": (
                            ForecastEligibility.ELIGIBLE.value
                            if distinct_days >= 5
                            else ForecastEligibility.INSUFFICIENT_DATA.value
                        ),
                        "limitations": (
                            [
                                f"Only {distinct_days} distinct observation day(s) available; "
                                "trend stability cannot be statistically established."
                            ]
                            if distinct_days < 3
                            else []
                        ),
                    }
                )

        return {
            "competitors": competitors_out,
            "validated_match_groups_count": len(set(match_groups.values())),
            "methodology": (
                "Competitor pricing movements summarize observed prices per native currency. "
                "CompeteX never infers competitor intent or strategy from price shifts alone."
            ),
        }

    async def get_discount_trends(
        self,
        session: AsyncSession,
        *,
        organization_id: UUID,
        window_days: int = 90,
    ) -> dict[str, Any]:
        since = datetime.now(UTC) - timedelta(days=max(1, window_days))
        obs_rows = list(
            (
                await session.execute(
                    select(PriceObservation)
                    .options(selectinload(PriceObservation.product))
                    .where(
                        PriceObservation.organization_id == organization_id,
                        PriceObservation.observed_at >= since,
                    )
                    .order_by(asc(PriceObservation.observed_at))
                )
            )
            .scalars()
            .all()
        )
        if not obs_rows:
            return {
                "total_observations": 0,
                "discounted_observations": 0,
                "discount_frequency_pct": None,
                "avg_discount_pct": None,
                "max_discount_pct": None,
                "items": [],
                "status": "INSUFFICIENT_DATA",
                "limitations": ["No historical observations recorded in the selected window."],
            }

        discounted_items: list[dict[str, Any]] = []
        pcts: list[float] = []
        by_prod: dict[UUID, list[PriceObservation]] = defaultdict(list)
        for o in obs_rows:
            by_prod[o.product_id].append(o)
            if o.original_price_amount and o.original_price_amount > o.price_amount:
                pct = float(
                    ((o.original_price_amount - o.price_amount) / o.original_price_amount)
                    * Decimal("100")
                )
                pcts.append(pct)

        for pid, p_obs in by_prod.items():
            disc_obs = [
                o
                for o in p_obs
                if o.original_price_amount and o.original_price_amount > o.price_amount
            ]
            if not disc_obs:
                continue
            p_pcts = [
                float(
                    ((o.original_price_amount - o.price_amount) / o.original_price_amount)
                    * Decimal("100")
                )
                for o in disc_obs
                if o.original_price_amount
            ]
            prod_title = p_obs[0].product.title if p_obs[0].product else str(pid)
            discounted_items.append(
                {
                    "product_id": str(pid),
                    "product_title": prod_title,
                    "currency_code": p_obs[-1].currency_code,
                    "observation_count": len(p_obs),
                    "discounted_count": len(disc_obs),
                    "discount_frequency_pct": round(len(disc_obs) / len(p_obs) * 100.0, 2),
                    "avg_discount_pct": round(sum(p_pcts) / len(p_pcts), 2),
                    "max_discount_pct": round(max(p_pcts), 2),
                }
            )

        distinct_days = len({o.observed_at.date() for o in obs_rows})
        limitations: list[str] = []
        if not pcts:
            limitations.append(
                "Zero observed baseline-compared discounts (original_price > price) appear in "
                "historical records; CompeteX never infers discounts without a regular baseline."
            )
        if distinct_days < 14:
            limitations.append(
                "Seasonal promotional cycles require >= 14 distinct days "
                f"(observed {distinct_days}d)."
            )

        return {
            "total_observations": len(obs_rows),
            "discounted_observations": len(pcts),
            "discount_frequency_pct": round(len(pcts) / len(obs_rows) * 100.0, 2),
            "avg_discount_pct": round(sum(pcts) / len(pcts), 2) if pcts else None,
            "max_discount_pct": round(max(pcts), 2) if pcts else None,
            "items": discounted_items,
            "status": "AVAILABLE" if pcts else "NO_DISCOUNTS_OBSERVED",
            "limitations": limitations,
        }

    async def get_availability_trends(
        self,
        session: AsyncSession,
        *,
        organization_id: UUID,
        window_days: int = 90,
    ) -> dict[str, Any]:
        now = datetime.now(UTC)
        since = now - timedelta(days=max(1, window_days))
        obs_rows = list(
            (
                await session.execute(
                    select(PriceObservation)
                    .options(selectinload(PriceObservation.product))
                    .where(
                        PriceObservation.organization_id == organization_id,
                        PriceObservation.observed_at >= since,
                    )
                    .order_by(asc(PriceObservation.observed_at))
                )
            )
            .scalars()
            .all()
        )
        if not obs_rows:
            return {
                "forecast_status": ForecastEligibility.INSUFFICIENT_DATA.value,
                "total_observations": 0,
                "known_availability_count": 0,
                "items": [],
                "limitations": ["No historical availability observations present."],
            }

        by_prod: dict[UUID, list[PriceObservation]] = defaultdict(list)
        for o in obs_rows:
            by_prod[o.product_id].append(o)

        items: list[dict[str, Any]] = []
        known_total = 0
        for pid, series in by_prod.items():
            known = [o for o in series if o.availability]
            known_total += len(known)
            unavail = sum(
                1
                for o in known
                if o.availability
                and any(
                    tok in o.availability.lower()
                    for tok in ("out", "unavail", "sold_out", "false", "no")
                )
            )
            transitions = 0
            for i in range(1, len(known)):
                if (known[i].availability or "").lower() != (
                    known[i - 1].availability or ""
                ).lower():
                    transitions += 1
            distinct_days = len({o.observed_at.date() for o in series})
            items.append(
                {
                    "product_id": str(pid),
                    "product_title": series[0].product.title if series[0].product else str(pid),
                    "latest_availability": known[-1].availability if known else None,
                    "observation_count": len(series),
                    "distinct_days": distinct_days,
                    "known_availability_count": len(known),
                    "unavailable_rate_pct": round((unavail / len(known)) * 100.0, 2)
                    if known
                    else None,
                    "state_transitions": transitions,
                    "freshness": classify_freshness(
                        series[-1].observed_at, now=now, stale_days=self.stale_days
                    ),
                    "forecast_status": (
                        ForecastEligibility.INSUFFICIENT_DATA.value
                        if distinct_days < 7 or transitions == 0
                        else ForecastEligibility.LIMITED_HISTORY.value
                    ),
                }
            )

        eligible_avail_forecasts = sum(
            1
            for it in items
            if it["forecast_status"] != ForecastEligibility.INSUFFICIENT_DATA.value
        )
        return {
            "forecast_status": (
                ForecastEligibility.LIMITED_HISTORY.value
                if eligible_avail_forecasts > 0
                else ForecastEligibility.INSUFFICIENT_DATA.value
            ),
            "total_observations": len(obs_rows),
            "known_availability_count": known_total,
            "items": items[:50],
            "limitations": [
                "Availability forecasting requires multi-day transitions and backtest lift; "
                "descriptive stats are shown while insufficient history stays INSUFFICIENT_DATA."
            ],
        }
