"""End-to-end deterministic forecasting orchestrator connecting prep, backtest, and persistence."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.analytics.currency_conversion import FallbackPolicy, round_monetary_amount
from app.analytics.fx_provider import BaseExchangeRateProvider
from app.core.config import Settings
from app.core.exceptions import NotFoundError
from app.forecasting.backtesting import RollingOriginBacktester
from app.forecasting.confidence import assess_forecast_confidence
from app.forecasting.data_preparation import TimeSeriesDataPreparer
from app.forecasting.explanations import ForecastExplanationGenerator
from app.forecasting.feature_engineering import compute_feature_snapshot
from app.forecasting.model_registry import get_model_spec, run_model_fit, sync_model_registry
from app.forecasting.models import (
    BacktestModelResult,
    EligibilityAssessment,
    PreparedSeries,
)
from app.forecasting.prediction_intervals import build_prediction_intervals
from app.models.forecasting import (
    ForecastEligibility,
    ForecastEvaluation,
    ForecastFeatureSnapshot,
    ForecastModelRegistry,
    ForecastModelValidationStatus,
    ForecastPrediction,
    ForecastRun,
    ForecastStatus,
)

FORECAST_PIPELINE_METHODOLOGY = (
    "Cutoff-Strict Preparation (observed_at <= training_cutoff, ISO currency isolation) -> "
    "Data Sufficiency Eligibility Gate -> Rolling-Origin Expanding-Window Backtesting vs Naive -> "
    "Deterministic Parsimonious Model Fit & Empirical Residual Intervals -> Decomposed Confidence."
)


class ForecastingEngine:
    """Executes deterministic price forecasting and rolling-origin evaluation safely."""

    def __init__(
        self,
        *,
        settings: Settings,
        fx_provider: BaseExchangeRateProvider,
    ) -> None:
        self.settings = settings
        self.fx_provider = fx_provider
        self.preparer = TimeSeriesDataPreparer(
            fx_provider=fx_provider, stale_days=settings.forecast_stale_days
        )
        self.backtester = RollingOriginBacktester()
        self.explainer = ForecastExplanationGenerator(settings=settings)

    async def execute_backtest(
        self,
        session: AsyncSession,
        *,
        organization_id: UUID,
        product_id: UUID,
        market_id: UUID | None = None,
        model_key: str | None = None,
        eval_horizon: int = 3,
        window_days: int = 180,
        target_currency: str | None = None,
        fx_fallback_policy: FallbackPolicy = "strict",
        training_cutoff: datetime | None = None,
        forecast_run_id: UUID | None = None,
    ) -> tuple[
        PreparedSeries, EligibilityAssessment, list[ForecastEvaluation], BacktestModelResult | None
    ]:
        """Run rolling-origin evaluation on prepared history and persist ForecastEvaluation rows."""
        await sync_model_registry(session)
        series = await self.preparer.prepare_series(
            session,
            organization_id=organization_id,
            product_id=product_id,
            training_cutoff=training_cutoff,
            window_days=window_days,
            target_currency=target_currency,
            fx_fallback_policy=fx_fallback_policy,
            market_id=market_id,
        )
        if series is None:
            raise NotFoundError("Product not found in organization scope.")

        eligibility = self.preparer.assess_eligibility(series, requested_horizon=None)
        if model_key:
            get_model_spec(model_key)
            results = [
                self.backtester.evaluate_model(
                    series, model_key=model_key, eval_horizon=eval_horizon
                )
            ]
            winner = (
                results[0]
                if results[0].validation_status == ForecastModelValidationStatus.VALIDATED
                or (results[0].model_key == "naive" and results[0].metrics.mae is not None)
                else None
            )
        else:
            results, winner = self.backtester.evaluate_all_eligible(
                series, eval_horizon=eval_horizon
            )

        daily = series.daily_series
        train_start = (
            datetime.combine(daily[0].obs_date, datetime.min.time(), tzinfo=UTC) if daily else None
        )
        train_end = (
            datetime.combine(daily[-1].obs_date, datetime.min.time(), tzinfo=UTC) if daily else None
        )

        persisted: list[ForecastEvaluation] = []
        reg_rows = await sync_model_registry(session)
        reg_by_key = {r.model_key: r for r in reg_rows}

        for res in results:
            row = ForecastEvaluation(
                organization_id=organization_id,
                product_id=series.product_id,
                market_id=series.market_id,
                forecast_run_id=forecast_run_id,
                currency_code=series.currency_code,
                model_key=res.model_key,
                model_version=res.model_version,
                evaluation_methodology=(
                    f"rolling_origin_expanding_window_h{eval_horizon}_strict_cutoff"
                ),
                horizon_days=eval_horizon,
                training_window_start=train_start,
                training_window_end=train_end,
                test_window_start=train_start,
                test_window_end=train_end,
                observation_count=len(daily),
                fold_count=res.fold_count,
                mae=res.metrics.mae,
                rmse=res.metrics.rmse,
                mape=res.metrics.mape,
                mape_note=res.metrics.mape_note,
                smape=res.metrics.smape,
                wape=res.metrics.wape,
                mean_bias=res.metrics.mean_bias,
                pi_coverage=res.metrics.pi_coverage,
                baseline_model_key="naive",
                baseline_mae=res.baseline_mae,
                baseline_rmse=res.baseline_rmse,
                beats_baseline=res.beats_baseline,
                validation_status=res.validation_status.value,
                details_json={"error_reason": res.error_reason} if res.error_reason else {},
            )
            session.add(row)
            persisted.append(row)

            # Promote registry validation status ONLY on genuine verified backtest completion
            reg_entry: ForecastModelRegistry | None = reg_by_key.get(res.model_key)
            if reg_entry is not None and res.fold_count > 0:
                if res.validation_status == ForecastModelValidationStatus.VALIDATED:
                    reg_entry.validation_status = ForecastModelValidationStatus.VALIDATED.value
                elif (
                    reg_entry.validation_status != ForecastModelValidationStatus.VALIDATED.value
                    and res.validation_status
                    == ForecastModelValidationStatus.OUTPERFORMED_BY_BASELINE
                ):
                    reg_entry.validation_status = (
                        ForecastModelValidationStatus.OUTPERFORMED_BY_BASELINE.value
                    )

        await session.flush()
        return series, eligibility, persisted, winner

    async def execute_forecast(
        self,
        session: AsyncSession,
        *,
        organization_id: UUID,
        product_id: UUID,
        horizon_days: int = 7,
        window_days: int = 180,
        requested_model_key: str | None = None,
        market_id: UUID | None = None,
        target_currency: str | None = None,
        fx_fallback_policy: FallbackPolicy = "strict",
        training_cutoff: datetime | None = None,
        include_ai_explanation: bool = True,
        job_id: UUID | None = None,
        created_by_id: UUID | None = None,
    ) -> ForecastRun:
        """Prepare series, enforce sufficiency gate, backtest, fit winner, and persist forecast."""
        await sync_model_registry(session)
        series = await self.preparer.prepare_series(
            session,
            organization_id=organization_id,
            product_id=product_id,
            training_cutoff=training_cutoff,
            window_days=window_days,
            target_currency=target_currency,
            fx_fallback_policy=fx_fallback_policy,
            market_id=market_id,
        )
        if series is None:
            raise NotFoundError("Product not found in organization scope.")

        if requested_model_key:
            get_model_spec(requested_model_key)

        eligibility = self.preparer.assess_eligibility(series, requested_horizon=horizon_days)
        feat = compute_feature_snapshot(series)

        daily = series.daily_series
        hist_snapshot = [
            {
                "obs_date": p.obs_date.isoformat(),
                "price": str(p.price_decimal),
                "observation_count": p.observation_count,
                "has_discount": p.has_discount,
                "interpolated": p.interpolated,
            }
            for p in daily
        ]
        train_start = series.valid_points[0].observed_at if series.valid_points else None
        train_end = series.valid_points[-1].observed_at if series.valid_points else None
        span_days_dec = Decimal(str(eligibility.span_days)).quantize(Decimal("0.01"))

        chosen_key = (requested_model_key or "naive").strip().lower()
        horizon_blocked = str(horizon_days) in eligibility.blocked_horizons
        explicit_model_ineligible = (
            requested_model_key is not None and chosen_key not in eligibility.eligible_models
        )

        cannot_forecast = (
            eligibility.overall_status
            in {
                ForecastEligibility.INSUFFICIENT_DATA,
                ForecastEligibility.INVALID_HISTORY,
                ForecastEligibility.STALE_DATA,
            }
            or not eligibility.eligible_models
            or horizon_blocked
            or explicit_model_ineligible
        )

        if cannot_forecast:
            eff_elig = eligibility.overall_status
            reasons = list(eligibility.reasons)
            if explicit_model_ineligible:
                m_status = eligibility.model_eligibility.get(
                    chosen_key, ForecastEligibility.INSUFFICIENT_DATA.value
                )
                eff_elig = ForecastEligibility(m_status)
                reasons.append(
                    f"Requested model '{chosen_key}' is classified as {m_status} on this history."
                )

            conf = assess_forecast_confidence(
                series=series,
                eligibility_status=eff_elig,
                backtest_result=None,
                horizon_days=horizon_days,
            )
            summary, ai_used, ai_prov, ai_mod = await self.explainer.explain(
                series=series,
                eligibility=eligibility,
                model_key=chosen_key,
                horizon_days=horizon_days,
                last_observed=daily[-1].price if daily else None,
                horizon_end_forecast=None,
                lower_end=None,
                upper_end=None,
                backtest=None,
                confidence=conf,
                use_ai=False,
            )
            run = ForecastRun(
                organization_id=organization_id,
                job_id=job_id,
                created_by_id=created_by_id,
                product_id=series.product_id,
                competitor_id=series.competitor_id,
                market_id=series.market_id,
                product_title_snapshot=series.product_title,
                currency_code=series.currency_code,
                target_currency=series.target_currency,
                fx_fallback_policy=fx_fallback_policy,
                fx_provenance_summary={
                    "records_count": len(series.fx_provenance),
                    "unavailable_count": series.fx_unavailable_count,
                    "sample": series.fx_provenance[:5],
                },
                model_key=chosen_key,
                model_version=get_model_spec(chosen_key).model_version,
                horizon_days=horizon_days,
                window_days=window_days,
                training_cutoff=series.training_cutoff,
                training_window_start=train_start,
                training_window_end=train_end,
                eligibility_status=eff_elig.value,
                eligibility_reasons=reasons,
                confidence_tier=conf.tier.value,
                confidence_factors=conf.factors,
                data_freshness=series.data_freshness,
                input_observation_count=len(series.valid_points),
                input_distinct_days=len(daily),
                input_span_days=span_days_dec,
                input_observation_ids=[str(p.observation_id) for p in series.valid_points],
                historical_series_snapshot=hist_snapshot,
                baseline_comparison={"status": ForecastModelValidationStatus.NOT_VALIDATED.value},
                status=ForecastStatus.INSUFFICIENT_DATA.value,
                ai_used=ai_used,
                ai_provider=ai_prov,
                ai_model=ai_mod,
                narrative_summary=summary,
                methodology=FORECAST_PIPELINE_METHODOLOGY,
                interval_methodology=(
                    "No prediction intervals computed for insufficient/ineligible history."
                ),
                limitations=list(dict.fromkeys(series.limitations + reasons)),
            )
            session.add(run)
            await session.flush()

            session.add(
                ForecastFeatureSnapshot(
                    organization_id=organization_id,
                    product_id=series.product_id,
                    market_id=series.market_id,
                    forecast_run_id=run.id,
                    currency_code=series.currency_code,
                    training_cutoff=series.training_cutoff,
                    observation_count=feat["observation_count"],
                    distinct_days=feat["distinct_days"],
                    duplicate_timestamps_count=feat["duplicate_timestamps_count"],
                    missing_periods_count=feat["missing_periods_count"],
                    interpolated_points_count=feat["interpolated_points_count"],
                    zero_price_count=feat["zero_or_invalid_count"],
                    sampling_frequency_hours=feat["sampling_frequency_hours"],
                    volatility_pct=feat["volatility_pct"],
                    discount_frequency=feat["discount_frequency"],
                    availability_rate=feat["availability_rate"],
                    feature_summary_json=feat["summary"],
                    source_observation_ids=feat["source_observation_ids"],
                )
            )
            await session.flush()
            return run

        # Evaluate eligible candidate models via rolling-origin backtesting BEFORE predicting
        all_bt, winner_bt = self.backtester.evaluate_all_eligible(
            series, eval_horizon=min(3, horizon_days)
        )
        bt_by_key = {b.model_key: b for b in all_bt}

        if requested_model_key:
            selected_key = requested_model_key.strip().lower()
            selected_bt = bt_by_key.get(selected_key)
        elif winner_bt is not None:
            selected_key = winner_bt.model_key
            selected_bt = winner_bt
        else:
            # Conservative fallback to Naive baseline when complex models lack validation advantage
            selected_key = "naive"
            selected_bt = bt_by_key.get("naive")

        values = [pt.price for pt in daily]
        fit_out = run_model_fit(selected_key, values, horizon=horizon_days)
        if not fit_out.validation_passed:
            # Model failed internal assumption checks (e.g. non-stationary AR roots)
            naive_fit = run_model_fit("naive", values, horizon=horizon_days)
            if requested_model_key is not None:
                conf = assess_forecast_confidence(
                    series=series,
                    eligibility_status=ForecastEligibility.MODEL_VALIDATION_FAILED,
                    backtest_result=selected_bt,
                    horizon_days=horizon_days,
                )
                run = ForecastRun(
                    organization_id=organization_id,
                    job_id=job_id,
                    created_by_id=created_by_id,
                    product_id=series.product_id,
                    competitor_id=series.competitor_id,
                    market_id=series.market_id,
                    product_title_snapshot=series.product_title,
                    currency_code=series.currency_code,
                    target_currency=series.target_currency,
                    fx_fallback_policy=fx_fallback_policy,
                    fx_provenance_summary={"records_count": len(series.fx_provenance)},
                    model_key=selected_key,
                    model_version=get_model_spec(selected_key).model_version,
                    horizon_days=horizon_days,
                    window_days=window_days,
                    training_cutoff=series.training_cutoff,
                    training_window_start=train_start,
                    training_window_end=train_end,
                    eligibility_status=ForecastEligibility.MODEL_VALIDATION_FAILED.value,
                    eligibility_reasons=[fit_out.failure_reason or "Model validation failed."],
                    confidence_tier=conf.tier.value,
                    confidence_factors=conf.factors,
                    data_freshness=series.data_freshness,
                    input_observation_count=len(series.valid_points),
                    input_distinct_days=len(daily),
                    input_span_days=span_days_dec,
                    input_observation_ids=[str(p.observation_id) for p in series.valid_points],
                    historical_series_snapshot=hist_snapshot,
                    baseline_comparison={
                        "status": ForecastModelValidationStatus.NOT_VALIDATED.value
                    },
                    status=ForecastStatus.INSUFFICIENT_DATA.value,
                    ai_used=False,
                    narrative_summary=fit_out.failure_reason or "Model validation failed.",
                    methodology=FORECAST_PIPELINE_METHODOLOGY,
                    interval_methodology="Unavailable.",
                    limitations=series.limitations
                    + [fit_out.failure_reason or "Model validation failed."],
                )
                session.add(run)
                await session.flush()
                return run
            fit_out = naive_fit
            selected_key = "naive"
            selected_bt = bt_by_key.get("naive")

        lowers, uppers, interval_meth = build_prediction_intervals(
            point_forecasts=fit_out.point_forecasts,
            residuals=fit_out.in_sample_residuals,
            currency_code=series.currency_code,
        )
        conf = assess_forecast_confidence(
            series=series,
            eligibility_status=eligibility.overall_status,
            backtest_result=selected_bt,
            horizon_days=horizon_days,
        )

        # Anchor step dates strictly after last observed date (or cutoff date)
        anchor_date = max(daily[-1].obs_date, series.training_cutoff.date())
        end_lo = str(lowers[-1]) if lowers and lowers[-1] is not None else None
        end_hi = str(uppers[-1]) if uppers and uppers[-1] is not None else None

        summary, ai_used, ai_prov, ai_mod = await self.explainer.explain(
            series=series,
            eligibility=eligibility,
            model_key=selected_key,
            horizon_days=horizon_days,
            last_observed=values[-1],
            horizon_end_forecast=fit_out.point_forecasts[-1],
            lower_end=end_lo,
            upper_end=end_hi,
            backtest=selected_bt,
            confidence=conf,
            use_ai=include_ai_explanation,
        )

        limitations = list(series.limitations)
        if selected_bt and selected_bt.beats_baseline is False:
            limitations.append(
                f"Model '{selected_key}' did not outperform Naive baseline on rolling-origin MAE "
                f"({selected_bt.metrics.mae} vs {selected_bt.baseline_mae}); reported cleanly."
            )

        baseline_cmp: dict[str, Any] = {
            "selected_model": selected_key,
            "validation_status": (
                selected_bt.validation_status.value
                if selected_bt
                else ForecastModelValidationStatus.NOT_VALIDATED.value
            ),
            "beats_naive": selected_bt.beats_baseline if selected_bt else None,
            "mae": str(selected_bt.metrics.mae)
            if selected_bt and selected_bt.metrics.mae
            else None,
            "rmse": str(selected_bt.metrics.rmse)
            if selected_bt and selected_bt.metrics.rmse
            else None,
            "naive_mae": str(selected_bt.baseline_mae)
            if selected_bt and selected_bt.baseline_mae
            else None,
            "pi_coverage": (
                str(selected_bt.metrics.pi_coverage)
                if selected_bt and selected_bt.metrics.pi_coverage is not None
                else None
            ),
            "fitted_parameters": fit_out.fitted_parameters,
            "candidates_evaluated": [
                {
                    "model_key": b.model_key,
                    "mae": str(b.metrics.mae) if b.metrics.mae is not None else None,
                    "rmse": str(b.metrics.rmse) if b.metrics.rmse is not None else None,
                    "beats_baseline": b.beats_baseline,
                    "validation_status": b.validation_status.value,
                }
                for b in all_bt
            ],
        }

        run = ForecastRun(
            organization_id=organization_id,
            job_id=job_id,
            created_by_id=created_by_id,
            product_id=series.product_id,
            competitor_id=series.competitor_id,
            market_id=series.market_id,
            product_title_snapshot=series.product_title,
            currency_code=series.currency_code,
            target_currency=series.target_currency,
            fx_fallback_policy=fx_fallback_policy,
            fx_provenance_summary={
                "records_count": len(series.fx_provenance),
                "unavailable_count": series.fx_unavailable_count,
                "sample": series.fx_provenance[:5],
            },
            model_key=selected_key,
            model_version=fit_out.model_version,
            horizon_days=horizon_days,
            window_days=window_days,
            training_cutoff=series.training_cutoff,
            training_window_start=train_start,
            training_window_end=train_end,
            eligibility_status=eligibility.overall_status.value,
            eligibility_reasons=eligibility.reasons,
            confidence_tier=conf.tier.value,
            confidence_factors=conf.factors,
            data_freshness=series.data_freshness,
            input_observation_count=len(series.valid_points),
            input_distinct_days=len(daily),
            input_span_days=span_days_dec,
            input_observation_ids=[str(p.observation_id) for p in series.valid_points],
            historical_series_snapshot=hist_snapshot,
            baseline_comparison=baseline_cmp,
            status=ForecastStatus.COMPLETED.value,
            ai_used=ai_used,
            ai_provider=ai_prov,
            ai_model=ai_mod,
            narrative_summary=summary,
            methodology=FORECAST_PIPELINE_METHODOLOGY,
            interval_methodology=interval_meth,
            limitations=limitations,
        )
        session.add(run)
        await session.flush()

        for step_idx, (pt, lo, hi) in enumerate(
            zip(fit_out.point_forecasts, lowers, uppers, strict=True), start=1
        ):
            target_dt = anchor_date + timedelta(days=step_idx)
            pred_dec = round_monetary_amount(Decimal(str(round(pt, 6))), series.currency_code)
            session.add(
                ForecastPrediction(
                    forecast_run_id=run.id,
                    organization_id=organization_id,
                    step_index=step_idx,
                    target_date=target_dt,
                    predicted_price=pred_dec,
                    lower_bound=lo,
                    upper_bound=hi,
                    currency_code=series.currency_code,
                    is_baseline_reference=(selected_key == "naive"),
                )
            )

        session.add(
            ForecastFeatureSnapshot(
                organization_id=organization_id,
                product_id=series.product_id,
                market_id=series.market_id,
                forecast_run_id=run.id,
                currency_code=series.currency_code,
                training_cutoff=series.training_cutoff,
                observation_count=feat["observation_count"],
                distinct_days=feat["distinct_days"],
                duplicate_timestamps_count=feat["duplicate_timestamps_count"],
                missing_periods_count=feat["missing_periods_count"],
                interpolated_points_count=feat["interpolated_points_count"],
                zero_price_count=feat["zero_or_invalid_count"],
                sampling_frequency_hours=feat["sampling_frequency_hours"],
                volatility_pct=feat["volatility_pct"],
                discount_frequency=feat["discount_frequency"],
                availability_rate=feat["availability_rate"],
                feature_summary_json=feat["summary"],
                source_observation_ids=feat["source_observation_ids"],
            )
        )

        # Persist rolling-origin evaluation snapshot linked to this run
        reg_rows = await sync_model_registry(session)
        reg_by_key = {r.model_key: r for r in reg_rows}
        eval_start = (
            datetime.combine(daily[0].obs_date, datetime.min.time(), tzinfo=UTC) if daily else None
        )
        eval_end = (
            datetime.combine(daily[-1].obs_date, datetime.min.time(), tzinfo=UTC) if daily else None
        )
        for res in all_bt:
            if res.fold_count == 0 and res.model_key != selected_key:
                continue
            session.add(
                ForecastEvaluation(
                    organization_id=organization_id,
                    product_id=series.product_id,
                    market_id=series.market_id,
                    forecast_run_id=run.id,
                    currency_code=series.currency_code,
                    model_key=res.model_key,
                    model_version=res.model_version,
                    evaluation_methodology=f"rolling_origin_h{min(3, horizon_days)}_strict_cutoff",
                    horizon_days=min(3, horizon_days),
                    training_window_start=eval_start,
                    training_window_end=eval_end,
                    test_window_start=eval_start,
                    test_window_end=eval_end,
                    observation_count=len(daily),
                    fold_count=res.fold_count,
                    mae=res.metrics.mae,
                    rmse=res.metrics.rmse,
                    mape=res.metrics.mape,
                    mape_note=res.metrics.mape_note,
                    smape=res.metrics.smape,
                    wape=res.metrics.wape,
                    mean_bias=res.metrics.mean_bias,
                    pi_coverage=res.metrics.pi_coverage,
                    baseline_model_key="naive",
                    baseline_mae=res.baseline_mae,
                    baseline_rmse=res.baseline_rmse,
                    beats_baseline=res.beats_baseline,
                    validation_status=res.validation_status.value,
                    details_json={"error_reason": res.error_reason} if res.error_reason else {},
                )
            )
            reg_entry = reg_by_key.get(res.model_key)
            if (
                reg_entry is not None
                and res.fold_count > 0
                and res.validation_status == ForecastModelValidationStatus.VALIDATED
            ):
                reg_entry.validation_status = ForecastModelValidationStatus.VALIDATED.value

        await session.flush()
        return run
