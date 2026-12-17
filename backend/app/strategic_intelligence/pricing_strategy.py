"""Module C: Deterministic Intelligent Pricing Strategy Engine."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import asc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.analytics.common import (
    build_validated_match_groups,
    decimal_mean,
    decimal_median,
    ensure_utc,
)
from app.analytics.currency_conversion import apply_exchange_rate_quote
from app.analytics.fx_provider import BaseExchangeRateProvider, ExchangeRateQuote
from app.analytics.pricing import PricingAnalyticsService
from app.models.monitoring import DetectedChange
from app.models.price_observation import PriceObservation
from app.models.product import Product
from app.models.strategic_intelligence import StrategyPosture
from app.strategic_intelligence.confidence import compute_evidence_confidence
from app.strategic_intelligence.evidence import (
    dedup_evidence,
    make_change_evidence,
    make_price_evidence,
)
from app.strategic_intelligence.schemas import EvidenceItem, PricingStrategyItemOut

PRICING_STRATEGY_METHODOLOGY = (
    "Evaluates chronological PriceObservation series using exact Decimal arithmetic (historical "
    "net trend %, sample coefficient of variation CV% for volatility, discount frequency ratio), "
    "validated ProductMatchResult peer comparisons with explicit FX provenance, and Phase 5 "
    "verified pricing DetectedChange events. Never auto-reprices and omits numerical price "
    "targets unless >= 2 comparable non-stale peers exist."
)


class PricingStrategyAnalyzer:
    """Computes evidence-backed non-autonomous pricing strategies per product."""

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

    async def analyze(
        self,
        session: AsyncSession,
        *,
        organization_id: UUID,
        products: list[Product],
        country_code: str | None = None,
        target_currency: str | None = None,
        window_days: int = 30,
        precomputed_pricing: dict[str, Any] | None = None,
        recent_changes: list[DetectedChange] | None = None,
    ) -> list[PricingStrategyItemOut]:
        """Generate pricing strategy recommendations strictly from persisted observations."""
        norm_country = country_code.strip().upper() if country_code else None
        norm_curr = target_currency.strip().upper() if target_currency else None
        since = datetime.now(UTC) - timedelta(days=max(1, window_days))

        pricing_data = precomputed_pricing or await self.pricing_service.compute_pricing_analytics(
            session,
            organization_id=organization_id,
            country_code=norm_country,
            target_currency=norm_curr,
            limit=500,
        )
        match_groups = await build_validated_match_groups(session, organization_id)

        obs_stmt = (
            select(PriceObservation)
            .where(PriceObservation.organization_id == organization_id)
            .order_by(asc(PriceObservation.observed_at), asc(PriceObservation.created_at))
        )
        all_obs = list((await session.execute(obs_stmt)).scalars().all())
        obs_by_prod_curr: dict[tuple[UUID, str], list[PriceObservation]] = defaultdict(list)
        for obs in all_obs:
            obs_ts = ensure_utc(obs.observed_at)
            if obs_ts and obs_ts >= since:
                obs_by_prod_curr[(obs.product_id, obs.currency_code.upper())].append(obs)
        # Fall back to full history if window has < 2 points so volatility uses available history
        full_by_prod_curr: dict[tuple[UUID, str], list[PriceObservation]] = defaultdict(list)
        for obs in all_obs:
            full_by_prod_curr[(obs.product_id, obs.currency_code.upper())].append(obs)

        if recent_changes is None:
            chg_stmt = select(DetectedChange).where(
                DetectedChange.organization_id == organization_id,
                DetectedChange.change_category == "pricing",
                DetectedChange.verification_status == "verified",
                DetectedChange.detected_at >= since,
            )
            recent_changes = list((await session.execute(chg_stmt)).scalars().all())

        changes_by_product: dict[str, list[DetectedChange]] = defaultdict(list)
        for chg in recent_changes:
            if chg.product_id is not None:
                changes_by_product[str(chg.product_id)].append(chg)

        prod_by_id: dict[str, Product] = {str(p.id): p for p in products}
        fx_cache: dict[tuple[str, str, date | None], ExchangeRateQuote] = {}
        today_utc = datetime.now(UTC).date()

        async def _fx(curr: str, obs_date: date | None) -> ExchangeRateQuote | None:
            if not norm_curr:
                return None
            req_date: date | None = obs_date if (obs_date and obs_date < today_utc) else None
            key = (curr, norm_curr, req_date)
            if key not in fx_cache:
                fx_cache[key] = await self.fx_provider.get_rate(
                    from_currency=curr,
                    to_currency=norm_curr,
                    observation_date=req_date,
                )
            return fx_cache[key]

        # Group validated matched products in comparable currency
        summaries = pricing_data.get("summaries", [])
        country_spread_by_match: dict[str, Decimal] = {}
        for c_diff in pricing_data.get("country_differences", []):
            mk = c_diff.get("match_group_key")
            sp = c_diff.get("spread_percent")
            if mk and sp is not None:
                country_spread_by_match[mk] = Decimal(str(sp))

        peers_by_group_curr: dict[tuple[str, str], list[tuple[dict[str, Any], Decimal]]] = (
            defaultdict(list)
        )
        for s in summaries:
            mg = s.get("match_group_key")
            if not mg:
                continue
            if norm_curr and s.get("converted_current_price") is not None:
                peers_by_group_curr[(mg, norm_curr)].append(
                    (s, Decimal(s["converted_current_price"]))
                )
            elif not norm_curr:
                peers_by_group_curr[(mg, s["currency_code"])].append(
                    (s, Decimal(s["current_price"]))
                )

        strategies: list[PricingStrategyItemOut] = []
        for s in summaries:
            pid_str = str(s["product_id"])
            pid = UUID(pid_str)
            orig_curr = str(s["currency_code"]).upper()
            eff_curr = orig_curr
            orig_amt = Decimal(s["current_price"])
            current_amt = orig_amt

            raw_obs_ts = s.get("latest_observed_at")
            obs_dt = (
                ensure_utc(datetime.fromisoformat(raw_obs_ts))
                if isinstance(raw_obs_ts, str)
                else None
            )
            obs_date_for_fx = obs_dt.date() if obs_dt is not None else None
            req_fx_date: date | None = (
                obs_date_for_fx if (obs_date_for_fx and obs_date_for_fx < today_utc) else None
            )

            fx_quote = await _fx(orig_curr, obs_date_for_fx)
            fx_source = s.get("fx_source")
            fx_rate = s.get("exchange_rate_used")
            fx_ts_raw = s.get("exchange_rate_timestamp")
            fx_ts = datetime.fromisoformat(fx_ts_raw) if isinstance(fx_ts_raw, str) else None
            fx_date_raw = s.get("exchange_rate_date")
            fx_date = date.fromisoformat(fx_date_raw) if isinstance(fx_date_raw, str) else None
            fx_rate_type: str | None = s.get("fx_rate_type")
            fx_provider_key: str | None = s.get("fx_provider_key")
            fx_methodology: str | None = None
            fx_unavailable = False
            if norm_curr:
                if s.get("converted_current_price") is not None:
                    current_amt = Decimal(s["converted_current_price"])
                    eff_curr = norm_curr
                    if fx_source and fx_rate:
                        fx_methodology = (
                            f"Decimal conversion via {fx_source} ({fx_rate_type or 'reference'} "
                            f"rate {fx_rate} on {fx_date.isoformat() if fx_date else 'latest'})"
                        )
                elif fx_quote is not None:
                    conv = apply_exchange_rate_quote(
                        amount=orig_amt,
                        from_currency=orig_curr,
                        to_currency=norm_curr,
                        quote=fx_quote,
                        requested_date=req_fx_date,
                    )
                    if (
                        conv.converted_amount_analytics is not None
                        and conv.exchange_rate is not None
                    ):
                        current_amt = conv.converted_amount_analytics
                        eff_curr = norm_curr
                        fx_source = conv.fx_source
                        fx_rate = str(conv.exchange_rate)
                        fx_ts = conv.rate_timestamp
                        fx_date = conv.observation_date
                        fx_rate_type = conv.rate_type
                        fx_provider_key = conv.provider_key
                        fx_methodology = (
                            f"Decimal conversion via {fx_source} ({fx_rate_type or 'reference'} "
                            f"rate {fx_rate} on {fx_date.isoformat() if fx_date else 'latest'})"
                        )
                    else:
                        fx_unavailable = True
                else:
                    fx_unavailable = True

            series = obs_by_prod_curr.get((pid, orig_curr)) or full_by_prod_curr.get(
                (pid, orig_curr), []
            )
            amounts = [obs.price_amount for obs in series if obs.price_amount > Decimal("0")]
            volatility_cv, volatility_status = _compute_volatility(amounts)
            trend_pct, trend_dir = _compute_trend(amounts)
            disc_freq = _compute_discount_frequency(series)
            latest_disc = Decimal(s["discount_percent"]) if s.get("discount_percent") else None

            mg = s.get("match_group_key") or match_groups.get(pid)
            peer_pairs = peers_by_group_curr.get((mg, eff_curr), []) if mg else []
            peer_amounts = [val for _, val in peer_pairs if val > Decimal("0")]
            peer_min = min(peer_amounts).quantize(Decimal("0.0001")) if peer_amounts else None
            peer_max = max(peer_amounts).quantize(Decimal("0.0001")) if peer_amounts else None
            peer_med = decimal_median(peer_amounts) if peer_amounts else None

            peer_disc_high = any(
                p_item.get("product_id") != pid_str
                and (
                    p_item.get("discount_percent") is not None
                    and Decimal(p_item["discount_percent"]) >= Decimal("10")
                )
                for p_item, _ in peer_pairs
            )
            prod_changes = changes_by_product.get(pid_str, [])
            has_recent_discount_event = any(
                c.change_type == "discount_introduced" for c in prod_changes
            )
            regional_spread = country_spread_by_match.get(mg) if mg else None

            freshness = str(s.get("data_freshness") or "unknown")
            prod_obj = prod_by_id.get(pid_str)

            strategy_type, rationale = _select_strategy_posture(
                current_amt=current_amt,
                currency=eff_curr,
                peer_count=len(peer_pairs),
                peer_min=peer_min,
                peer_med=peer_med,
                peer_max=peer_max,
                latest_disc=latest_disc,
                trend_pct=trend_pct,
                regional_spread=regional_spread,
                peer_disc_high=peer_disc_high,
                has_recent_discount_event=has_recent_discount_event,
                availability=s.get("availability"),
            )

            suggested_low: Decimal | None = None
            suggested_high: Decimal | None = None
            target_omitted_reason: str | None = None
            can_suggest_target = (
                len(peer_pairs) >= 2
                and peer_med is not None
                and peer_min is not None
                and freshness != "stale"
                and not fx_unavailable
                and strategy_type
                in (
                    StrategyPosture.CONSIDER_PRICE_REDUCTION,
                    StrategyPosture.CONSIDER_PRICE_INCREASE,
                    StrategyPosture.MAINTAIN_CURRENT_PRICING,
                )
            )
            if can_suggest_target and peer_min is not None and peer_med is not None:
                low_bound = min(peer_min, peer_med).quantize(Decimal("0.0001"))
                high_bound = max(peer_min, peer_med).quantize(Decimal("0.0001"))
                if (
                    strategy_type == StrategyPosture.CONSIDER_PRICE_INCREASE
                    and peer_max is not None
                ):
                    high_bound = ((peer_med + peer_max) / Decimal("2")).quantize(Decimal("0.0001"))
                suggested_low = low_bound
                suggested_high = high_bound
            else:
                if len(peer_pairs) < 2:
                    target_omitted_reason = (
                        "Numerical target omitted: fewer than 2 validated comparable peer "
                        "products observed."
                    )
                elif freshness == "stale":
                    target_omitted_reason = (
                        f"Numerical target omitted: latest observation is stale "
                        f"(>{self.stale_days}d)."
                    )
                elif fx_unavailable:
                    target_omitted_reason = (
                        f"Numerical target omitted: FX conversion to {norm_curr} unavailable."
                    )
                else:
                    target_omitted_reason = (
                        "Numerical target withheld pending investigation of outlier pricing "
                        "or regional dispersion."
                    )

            limitations: list[str] = [
                "Advisory posture only; automated price modification is disabled.",
            ]
            if len(peer_pairs) < 2:
                limitations.append("Evaluated using single-product history without matched peers.")
            if fx_unavailable:
                limitations.append(
                    f"Currency conversion to {norm_curr} unavailable; kept {orig_curr}."
                )
            if volatility_status == "insufficient_history":
                limitations.append(
                    "Fewer than 2 historical price points; volatility cannot be computed."
                )

            ev_items: list[EvidenceItem] = []
            for obs in series[-3:]:
                ev_items.append(make_price_evidence(obs, product_title=s.get("product_title")))
            for chg in prod_changes[:2]:
                ev_items.append(make_change_evidence(chg))

            latest_obs_at = (
                datetime.fromisoformat(s["latest_observed_at"])
                if s.get("latest_observed_at")
                else (ensure_utc(series[-1].observed_at) if series else None)
            )
            conf = compute_evidence_confidence(
                sample_count=len(series) + max(0, len(peer_pairs) - 1),
                target_sample_count=4,
                match_confidence=Decimal("0.92") if len(peer_pairs) >= 2 else None,
                observed_timestamps=[ensure_utc(o.observed_at) for o in series],
                source_count=1 + (1 if prod_obj and prod_obj.source else 0)
                if len(peer_pairs) >= 2
                else 1,
                has_conflicts=fx_unavailable,
                stale_days=self.stale_days,
                extra_limitations=limitations,
            )

            strategies.append(
                PricingStrategyItemOut(
                    product_id=pid_str,
                    product_title=str(s["product_title"]),
                    competitor_id=s.get("competitor_id"),
                    competitor_name=s.get("competitor_name"),
                    market_country_code=s.get("country_code"),
                    match_group_key=mg,
                    strategy_type=strategy_type,
                    current_observed_price=str(current_amt),
                    comparison_min_price=str(peer_min) if peer_min is not None else None,
                    comparison_median_price=str(peer_med) if peer_med is not None else None,
                    comparison_max_price=str(peer_max) if peer_max is not None else None,
                    peer_count=len(peer_pairs),
                    currency_code=eff_curr,
                    original_observed_price=str(orig_amt),
                    original_currency_code=orig_curr,
                    fx_source=fx_source,
                    exchange_rate_used=fx_rate,
                    exchange_rate_timestamp=fx_ts,
                    exchange_rate_date=fx_date,
                    fx_rate_type=fx_rate_type,
                    fx_provider_key=fx_provider_key,
                    fx_conversion_methodology=fx_methodology,
                    suggested_price_low=str(suggested_low) if suggested_low is not None else None,
                    suggested_price_high=str(suggested_high)
                    if suggested_high is not None
                    else None,
                    target_omitted_reason=target_omitted_reason,
                    volatility_cv_percent=str(volatility_cv) if volatility_cv is not None else None,
                    volatility_status=volatility_status,
                    price_trend_percent=str(trend_pct) if trend_pct is not None else None,
                    trend_direction=trend_dir,
                    discount_frequency_ratio=str(disc_freq) if disc_freq is not None else None,
                    latest_discount_percent=str(latest_disc) if latest_disc is not None else None,
                    regional_spread_percent=str(regional_spread)
                    if regional_spread is not None
                    else None,
                    historical_window_days=window_days,
                    rationale=rationale,
                    confidence=conf,
                    evidence_refs=dedup_evidence(ev_items, limit=8),
                    limitations=list(dict.fromkeys(conf.limiting_factors)),
                    methodology=PRICING_STRATEGY_METHODOLOGY,
                    observed_at=latest_obs_at,
                )
            )

        return strategies


def _compute_volatility(amounts: list[Decimal]) -> tuple[Decimal | None, str]:
    if len(amounts) < 2:
        return None, "insufficient_history"
    mean_val = decimal_mean(amounts)
    if mean_val <= Decimal("0"):
        return None, "zero_mean"
    variance = sum(((a - mean_val) ** 2 for a in amounts), Decimal("0")) / Decimal(len(amounts))
    std_dev = variance.sqrt()
    cv_pct = ((std_dev / mean_val) * Decimal("100")).quantize(Decimal("0.01"))
    if cv_pct < Decimal("3.00"):
        return cv_pct, "stable"
    if cv_pct < Decimal("12.00"):
        return cv_pct, "moderate"
    return cv_pct, "volatile"


def _compute_trend(amounts: list[Decimal]) -> tuple[Decimal | None, str]:
    if len(amounts) < 2 or amounts[0] <= Decimal("0"):
        return None, "insufficient_history"
    change_pct = (((amounts[-1] - amounts[0]) / amounts[0]) * Decimal("100")).quantize(
        Decimal("0.01")
    )
    if abs(change_pct) < Decimal("1.00"):
        return change_pct, "stable"
    return change_pct, ("rising" if change_pct > Decimal("0") else "falling")


def _compute_discount_frequency(series: list[PriceObservation]) -> Decimal | None:
    if not series:
        return None
    discounted = sum(
        1
        for o in series
        if o.original_price_amount is not None and o.original_price_amount > o.price_amount
    )
    return (Decimal(discounted) / Decimal(len(series))).quantize(Decimal("0.0001"))


def _select_strategy_posture(
    *,
    current_amt: Decimal,
    currency: str,
    peer_count: int,
    peer_min: Decimal | None,
    peer_med: Decimal | None,
    peer_max: Decimal | None,
    latest_disc: Decimal | None,
    trend_pct: Decimal | None,
    regional_spread: Decimal | None,
    peer_disc_high: bool,
    has_recent_discount_event: bool,
    availability: str | None,
) -> tuple[StrategyPosture, str]:
    if latest_disc is not None and latest_disc >= Decimal("25.00"):
        return (
            StrategyPosture.INVESTIGATE_LARGE_DISCOUNT,
            f"Observed discount of {latest_disc}% on current listing ({current_amt} {currency}); "
            "verify promotional clearance or catalog accuracy.",
        )

    if (
        peer_count >= 2
        and peer_med is not None
        and peer_med > Decimal("0")
        and peer_max is not None
        and ((peer_max - peer_med) / peer_med) * Decimal("100") >= Decimal("25.00")
        and current_amt < peer_max
    ):
        return (
            StrategyPosture.INVESTIGATE_HIGH_COMPETITOR_PRICE,
            f"A validated peer listing ({peer_max} {currency}) sits >=25% above cohort median "
            f"({peer_med} {currency}); inspect stock or pack-size differences.",
        )

    if regional_spread is not None and regional_spread >= Decimal("15.00"):
        return (
            StrategyPosture.REVIEW_REGIONAL_PRICING,
            f"Validated match group exhibits {regional_spread}% cross-country price dispersion "
            "across monitored markets.",
        )

    if peer_count >= 2 and peer_med is not None and peer_med > Decimal("0"):
        diff_pct = (((current_amt - peer_med) / peer_med) * Decimal("100")).quantize(
            Decimal("0.01")
        )
        if diff_pct >= Decimal("10.00"):
            return (
                StrategyPosture.CONSIDER_PRICE_REDUCTION,
                f"Observed price ({current_amt} {currency}) is +{diff_pct}% above validated peer "
                f"median ({peer_med} {currency}; min {peer_min}). Evaluate value vs adjustment.",
            )
        if diff_pct <= Decimal("-12.00") and availability != "out_of_stock":
            return (
                StrategyPosture.CONSIDER_PRICE_INCREASE,
                f"Observed price ({current_amt} {currency}) is {diff_pct}% below validated peer "
                f"median ({peer_med} {currency}); review headroom if specs match.",
            )

    if (peer_disc_high or has_recent_discount_event) and (
        latest_disc is None or latest_disc < Decimal("5.00")
    ):
        return (
            StrategyPosture.INTRODUCE_PROMOTIONAL_CAMPAIGN,
            "Matched competitors show active >=10% promotional discounting; evaluate time-boxed "
            "promotions rather than permanent price cuts.",
        )

    trend_note = f" Historical trend over window: {trend_pct}%." if trend_pct is not None else ""
    return (
        StrategyPosture.MAINTAIN_CURRENT_PRICING,
        f"Current observed price ({current_amt} {currency}) aligns with observed bounds."
        f"{trend_note}",
    )
