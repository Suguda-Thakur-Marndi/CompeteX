"""Cutoff-strict historical time-series preparation and forecasting eligibility engine."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import asc, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.analytics.common import build_validated_match_groups, classify_freshness, ensure_utc
from app.analytics.currency_conversion import CurrencyConversionEngine, FallbackPolicy
from app.analytics.fx_provider import BaseExchangeRateProvider
from app.forecasting.model_registry import MODEL_SPECS
from app.forecasting.models import (
    SUPPORTED_HORIZONS,
    DailySeriesPoint,
    EligibilityAssessment,
    PreparedPoint,
    PreparedSeries,
)
from app.models.forecasting import ForecastEligibility
from app.models.price_observation import PriceObservation
from app.models.product import DataQualityStatus, Product

# Minimum calendar span days required to responsibly project each forecast horizon
HORIZON_MIN_SPAN_DAYS: dict[int, int] = {
    7: 2,
    14: 4,
    30: 7,
    60: 14,
    90: 21,
}


def _resolve_local_date(observed_at: datetime, tz_name: str | None) -> datetime:
    utc_dt = ensure_utc(observed_at) or observed_at
    if not tz_name:
        return utc_dt
    try:
        return utc_dt.astimezone(ZoneInfo(tz_name))
    except ZoneInfoNotFoundError:
        return utc_dt


class TimeSeriesDataPreparer:
    """Loads historical observations up to cutoff without leakage or fabricated values."""

    def __init__(
        self,
        *,
        fx_provider: BaseExchangeRateProvider | None = None,
        stale_days: int = 30,
    ) -> None:
        self.fx_provider = fx_provider
        self.stale_days = stale_days

    async def prepare_series(
        self,
        session: AsyncSession,
        *,
        organization_id: UUID,
        product_id: UUID,
        training_cutoff: datetime | None = None,
        window_days: int = 180,
        target_currency: str | None = None,
        fx_fallback_policy: FallbackPolicy = "strict",
        market_id: UUID | None = None,
    ) -> PreparedSeries | None:
        """Prepare strictly cutoff-bounded series for one product in one consistent currency."""
        cutoff = ensure_utc(training_cutoff) or datetime.now(UTC)
        window_start = cutoff - timedelta(days=max(1, window_days))

        prod_stmt = (
            select(Product)
            .options(
                selectinload(Product.competitor),
                selectinload(Product.market),
                selectinload(Product.source),
            )
            .where(Product.id == product_id, Product.organization_id == organization_id)
        )
        product = (await session.execute(prod_stmt)).scalar_one_or_none()
        if product is None:
            return None

        # STRICT CUTOFF FILTER IN SQL: never load observations after training_cutoff
        obs_stmt = (
            select(PriceObservation)
            .options(selectinload(PriceObservation.market))
            .where(
                PriceObservation.organization_id == organization_id,
                PriceObservation.product_id == product_id,
                PriceObservation.observed_at <= cutoff,
                PriceObservation.observed_at >= window_start,
            )
            .order_by(asc(PriceObservation.observed_at), asc(PriceObservation.created_at))
        )
        if market_id is not None:
            obs_stmt = obs_stmt.where(PriceObservation.market_id == market_id)

        rows = list((await session.execute(obs_stmt)).scalars().all())
        norm_target_curr = target_currency.strip().upper() if target_currency else None

        # Determine dominant native currency if no target conversion currency specified
        raw_currencies = [r.currency_code.strip().upper() for r in rows if r.currency_code]
        dominant_native = (
            Counter(raw_currencies).most_common(1)[0][0]
            if raw_currencies
            else (
                product.market.currency_code.strip().upper()
                if product.market and product.market.currency_code
                else "USD"
            )
        )
        active_currency = norm_target_curr or dominant_native
        mixed_currencies = len(set(raw_currencies)) > 1

        product_to_group = await build_validated_match_groups(
            session, organization_id=organization_id
        )
        in_validated_match = product.id in product_to_group
        matching_quality = 1.0 if in_validated_match else 0.5

        series = PreparedSeries(
            organization_id=organization_id,
            product_id=product.id,
            product_title=product.title,
            competitor_id=product.competitor_id,
            competitor_name=product.competitor.name if product.competitor else None,
            market_id=market_id or product.market_id,
            country_code=product.market.country_code if product.market else None,
            currency_code=active_currency,
            target_currency=norm_target_curr,
            fx_fallback_policy=fx_fallback_policy,
            training_cutoff=cutoff,
            window_days=window_days,
            matching_quality_score=matching_quality,
            mixed_currencies_detected=mixed_currencies,
        )

        if mixed_currencies and not norm_target_curr:
            series.limitations.append(
                f"Multiple native currencies observed ({sorted(set(raw_currencies))}); "
                f"series isolated strictly to dominant currency {active_currency} without mixing."
            )

        fx_engine = (
            CurrencyConversionEngine(
                fx_provider=self.fx_provider, fallback_policy=fx_fallback_policy
            )
            if (norm_target_curr and self.fx_provider is not None)
            else None
        )

        seen_exact_keys: set[tuple[datetime, Decimal, str]] = set()
        valid_points: list[PreparedPoint] = []
        raw_points: list[PreparedPoint] = []

        for obs in rows:
            obs_ts = ensure_utc(obs.observed_at) or obs.observed_at
            obs_curr = obs.currency_code.strip().upper()
            tz_name = (
                obs.market.timezone
                if obs.market and obs.market.timezone
                else (product.market.timezone if product.market else None)
            )
            local_dt = _resolve_local_date(obs_ts, tz_name)
            local_date = local_dt.date()

            is_invalid = (
                obs.price_amount is None
                or obs.price_amount <= Decimal("0")
                or obs.data_quality_status == DataQualityStatus.INVALID.value
            )
            if is_invalid:
                series.zero_or_invalid_count += 1
                raw_points.append(
                    PreparedPoint(
                        observation_id=obs.id,
                        observed_at=obs_ts,
                        obs_date=local_date,
                        price=obs.price_amount or Decimal("0"),
                        original_price=obs.original_price_amount,
                        currency_code=obs_curr,
                        is_discounted=obs.is_discounted,
                        availability=obs.availability,
                        data_quality_status=obs.data_quality_status,
                        source_id=obs.source_id,
                        source_url=obs.source_url,
                        evidence_id=obs.evidence_id,
                        competitor_id=product.competitor_id,
                        market_id=obs.market_id,
                    )
                )
                continue

            dedup_sig = (obs_ts, obs.price_amount, obs_curr)
            if dedup_sig in seen_exact_keys:
                series.duplicate_timestamps_count += 1
                continue
            seen_exact_keys.add(dedup_sig)

            eff_price = obs.price_amount
            eff_orig = obs.original_price_amount
            eff_curr = obs_curr

            if norm_target_curr and obs_curr != norm_target_curr:
                if fx_engine is None:
                    series.fx_unavailable_count += 1
                    continue
                conv = await fx_engine.convert(
                    amount=obs.price_amount,
                    from_currency=obs_curr,
                    to_currency=norm_target_curr,
                    observation_date=obs_ts.date(),
                )
                if conv.converted_amount is None:
                    series.fx_unavailable_count += 1
                    continue
                eff_price = conv.converted_amount
                eff_curr = norm_target_curr
                if eff_orig is not None:
                    conv_orig = await fx_engine.convert(
                        amount=eff_orig,
                        from_currency=obs_curr,
                        to_currency=norm_target_curr,
                        observation_date=obs_ts.date(),
                    )
                    eff_orig = conv_orig.converted_amount
                series.fx_provenance.append(
                    {
                        "observation_id": str(obs.id),
                        "from_currency": obs_curr,
                        "to_currency": norm_target_curr,
                        "rate": str(conv.exchange_rate),
                        "observation_date": (
                            conv.observation_date.isoformat() if conv.observation_date else None
                        ),
                        "fx_source": conv.fx_source,
                        "fallback_policy": conv.fallback_policy,
                    }
                )
            elif not norm_target_curr and obs_curr != active_currency:
                # Never combine non-matching native currencies
                continue

            pt = PreparedPoint(
                observation_id=obs.id,
                observed_at=obs_ts,
                obs_date=local_date,
                price=eff_price,
                original_price=eff_orig,
                currency_code=eff_curr,
                is_discounted=obs.is_discounted,
                availability=obs.availability,
                data_quality_status=obs.data_quality_status,
                source_id=obs.source_id,
                source_url=obs.source_url,
                evidence_id=obs.evidence_id,
                competitor_id=product.competitor_id,
                market_id=obs.market_id,
            )
            raw_points.append(pt)
            valid_points.append(pt)

        if series.fx_unavailable_count > 0:
            series.limitations.append(
                f"{series.fx_unavailable_count} observation(s) excluded because historical FX "
                f"rates to {active_currency} were unavailable under {fx_fallback_policy} policy."
            )
        if series.zero_or_invalid_count > 0:
            series.limitations.append(
                f"{series.zero_or_invalid_count} zero-valued or invalid-quality observation(s) "
                "excluded from point forecasting and retained in data-quality audits."
            )
        if series.duplicate_timestamps_count > 0:
            series.limitations.append(
                f"{series.duplicate_timestamps_count} duplicate timestamp/price snapshot(s) "
                "deduplicated prior to series aggregation."
            )

        series.raw_points = raw_points
        series.valid_points = valid_points

        if valid_points:
            valid_count = sum(
                1 for p in valid_points if p.data_quality_status == DataQualityStatus.VALID.value
            )
            partial_count = sum(
                1 for p in valid_points if p.data_quality_status == DataQualityStatus.PARTIAL.value
            )
            series.source_reliability_ratio = (valid_count + 0.65 * partial_count) / len(
                valid_points
            )
            latest_ts = max(p.observed_at for p in valid_points)
            series.data_freshness = classify_freshness(
                latest_ts, now=cutoff, stale_days=self.stale_days
            )

            # Aggregate strictly by calendar day WITHOUT inventing prices for empty days
            by_day: dict = defaultdict(list)
            for pt in valid_points:
                by_day[pt.obs_date].append(pt)

            daily_points: list[DailySeriesPoint] = []
            for d_key in sorted(by_day.keys()):
                day_pts = by_day[d_key]
                mean_dec = sum((p.price for p in day_pts), Decimal("0")) / Decimal(len(day_pts))
                daily_points.append(
                    DailySeriesPoint(
                        obs_date=d_key,
                        price=float(mean_dec),
                        price_decimal=mean_dec.quantize(Decimal("0.0001")),
                        observation_count=len(day_pts),
                        has_discount=any(p.is_discounted for p in day_pts),
                        availability_states=[p.availability for p in day_pts if p.availability],
                        source_observation_ids=[str(p.observation_id) for p in day_pts],
                        interpolated=False,
                    )
                )
            series.daily_series = daily_points

            if len(daily_points) >= 2:
                total_calendar_days = (
                    daily_points[-1].obs_date - daily_points[0].obs_date
                ).days + 1
                series.missing_periods_count = max(0, total_calendar_days - len(daily_points))
                deltas_hrs = [
                    (valid_points[i].observed_at - valid_points[i - 1].observed_at).total_seconds()
                    / 3600.0
                    for i in range(1, len(valid_points))
                    if valid_points[i].observed_at > valid_points[i - 1].observed_at
                ]
                if deltas_hrs:
                    series.sampling_frequency_hours = sum(deltas_hrs) / len(deltas_hrs)
            if len(valid_points) > len(daily_points):
                series.limitations.append(
                    f"Intraday multiple observations consolidated into {len(daily_points)} "
                    "distinct calendar day(s); sub-day scrapes are not treated as independent days."
                )

        return series

    def assess_eligibility(
        self,
        series: PreparedSeries,
        *,
        requested_horizon: int | None = None,
    ) -> EligibilityAssessment:
        """Deterministically evaluate product & per-model forecasting readiness."""
        n_obs = len(series.valid_points)
        n_days = len(series.daily_series)
        span_days = (
            float((series.daily_series[-1].obs_date - series.daily_series[0].obs_date).days)
            if n_days >= 2
            else 0.0
        )

        reasons: list[str] = []
        model_eligibility: dict[str, str] = {}
        eligible_models: list[str] = []

        if n_obs == 0 and series.zero_or_invalid_count > 0:
            overall = ForecastEligibility.INVALID_HISTORY
            reasons.append(
                f"All {series.zero_or_invalid_count} historical observation(s) are zero-valued "
                "or marked invalid quality."
            )
            for spec in MODEL_SPECS:
                model_eligibility[spec.model_key] = ForecastEligibility.INVALID_HISTORY.value
        elif n_days < 3:
            overall = ForecastEligibility.INSUFFICIENT_DATA
            reasons.append(
                f"Only {n_days} distinct observation day(s) ({n_obs} total observation(s)) "
                "available before training cutoff; minimum 3 distinct days required even for "
                "baseline Naive forecasting."
            )
            for spec in MODEL_SPECS:
                model_eligibility[spec.model_key] = ForecastEligibility.INSUFFICIENT_DATA.value
        elif series.data_freshness == "stale":
            overall = ForecastEligibility.STALE_DATA
            reasons.append(
                f"Latest valid observation exceeds the {self.stale_days}-day freshness SLA at "
                "training cutoff; recent prices are required before forecasting."
            )
            for spec in MODEL_SPECS:
                model_eligibility[spec.model_key] = ForecastEligibility.STALE_DATA.value
        else:
            for spec in MODEL_SPECS:
                if (
                    n_days >= spec.requires_min_observations
                    and span_days >= spec.requires_min_span_days
                ):
                    model_eligibility[spec.model_key] = ForecastEligibility.ELIGIBLE.value
                    eligible_models.append(spec.model_key)
                elif spec.supports_seasonality:
                    model_eligibility[spec.model_key] = (
                        ForecastEligibility.INSUFFICIENT_SEASONALITY.value
                    )
                elif n_days >= 3:
                    model_eligibility[spec.model_key] = ForecastEligibility.LIMITED_HISTORY.value
                else:
                    model_eligibility[spec.model_key] = ForecastEligibility.INSUFFICIENT_DATA.value

            if any(
                k in eligible_models
                for k in (
                    "moving_average",
                    "simple_exponential_smoothing",
                    "holt_trend",
                    "holt_winters",
                    "arima_210",
                )
            ):
                overall = ForecastEligibility.ELIGIBLE
                reasons.append(
                    f"Series contains {n_days} distinct days spanning {span_days:.0f} day(s); "
                    f"eligible models: {', '.join(eligible_models)}."
                )
            else:
                overall = ForecastEligibility.LIMITED_HISTORY
                reasons.append(
                    f"Series has {n_days} distinct days ({span_days:.0f}d span): sufficient only "
                    "for Naive baseline benchmarking until >= 5 distinct days accumulate."
                )

        if series.missing_periods_count > 0:
            reasons.append(
                f"{series.missing_periods_count} calendar day gap(s) observed between first and "
                "last observations; missing days are not fabricated."
            )

        supported_horizons: list[int] = []
        blocked_horizons: dict[str, str] = {}
        for h in SUPPORTED_HORIZONS:
            min_span = HORIZON_MIN_SPAN_DAYS.get(h, 2)
            if overall in {
                ForecastEligibility.INSUFFICIENT_DATA,
                ForecastEligibility.INVALID_HISTORY,
                ForecastEligibility.STALE_DATA,
            }:
                blocked_horizons[str(h)] = f"Blocked due to {overall.value}."
            elif span_days < min_span:
                blocked_horizons[str(h)] = (
                    f"{h}-day horizon requires >= {min_span} days historical span "
                    f"(observed {span_days:.0f}d)."
                )
            else:
                supported_horizons.append(h)

        if requested_horizon is not None and str(requested_horizon) in blocked_horizons:
            if overall == ForecastEligibility.ELIGIBLE:
                overall = ForecastEligibility.LIMITED_HISTORY
            reasons.append(blocked_horizons[str(requested_horizon)])

        return EligibilityAssessment(
            product_id=series.product_id,
            product_title=series.product_title,
            competitor_name=series.competitor_name,
            country_code=series.country_code,
            currency_code=series.currency_code,
            training_cutoff=series.training_cutoff,
            overall_status=overall,
            reasons=reasons,
            observation_count=n_obs,
            distinct_days=n_days,
            span_days=round(span_days, 2),
            zero_or_invalid_count=series.zero_or_invalid_count,
            duplicate_timestamps_count=series.duplicate_timestamps_count,
            missing_periods_count=series.missing_periods_count,
            data_freshness=series.data_freshness,
            eligible_models=eligible_models,
            supported_horizons=supported_horizons,
            blocked_horizons=blocked_horizons,
            model_eligibility=model_eligibility,
        )
