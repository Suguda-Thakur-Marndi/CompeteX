"""Deterministic mathematical & methodological unit tests for Phase 9 Forecasting Engine."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

from app.forecasting.backtesting import RollingOriginBacktester
from app.forecasting.baselines import fit_naive, fit_seasonal_naive
from app.forecasting.confidence import assess_forecast_confidence
from app.forecasting.data_preparation import TimeSeriesDataPreparer
from app.forecasting.explanations import (
    _UNSUPPORTED_FORECAST_CLAIM_RE,
    ForecastExplanationGenerator,
)
from app.forecasting.metrics import compute_forecast_metrics
from app.forecasting.models import DailySeriesPoint, PreparedPoint, PreparedSeries
from app.forecasting.prediction_intervals import build_prediction_intervals
from app.forecasting.statistical_models import (
    fit_arima_differenced_ar,
    fit_holt_trend,
    fit_holt_winters_seasonal,
    fit_moving_average,
    fit_simple_exponential_smoothing,
)
from app.models.forecasting import (
    ForecastConfidenceTier,
    ForecastEligibility,
    ForecastModelValidationStatus,
)


def _make_series(
    prices: list[float],
    *,
    start_date: date = date(2026, 11, 1),
    step_days: int = 1,
    currency: str = "USD",
    freshness: str = "fresh",
    reliability: float = 1.0,
    zero_invalid: int = 0,
    missing_periods: int = 0,
) -> PreparedSeries:
    pid = uuid4()
    oid = uuid4()
    daily: list[DailySeriesPoint] = []
    valid: list[PreparedPoint] = []
    for i, p in enumerate(prices):
        d = start_date + timedelta(days=i * step_days)
        ts = datetime.combine(d, datetime.min.time(), tzinfo=UTC)
        obs_id = uuid4()
        dec = Decimal(str(round(p, 4)))
        valid.append(
            PreparedPoint(
                observation_id=obs_id,
                observed_at=ts,
                obs_date=d,
                price=dec,
                original_price=None,
                currency_code=currency,
                is_discounted=False,
                availability="in_stock",
                data_quality_status="valid",
                source_id=uuid4(),
                source_url="https://example.com/p",
                evidence_id=None,
                competitor_id=None,
                market_id=None,
            )
        )
        daily.append(
            DailySeriesPoint(
                obs_date=d,
                price=p,
                price_decimal=dec,
                observation_count=1,
                has_discount=False,
                availability_states=["in_stock"],
                source_observation_ids=[str(obs_id)],
            )
        )
    cutoff = valid[-1].observed_at + timedelta(hours=1) if valid else datetime.now(UTC)
    return PreparedSeries(
        organization_id=oid,
        product_id=pid,
        product_title="Synthetic Time-Series SKU",
        competitor_id=None,
        competitor_name="CompeteStore",
        market_id=None,
        country_code="US",
        currency_code=currency,
        target_currency=None,
        fx_fallback_policy="strict",
        training_cutoff=cutoff,
        window_days=180,
        raw_points=valid,
        valid_points=valid,
        daily_series=daily,
        zero_or_invalid_count=zero_invalid,
        missing_periods_count=missing_periods,
        data_freshness=freshness,
        source_reliability_ratio=reliability,
        matching_quality_score=1.0,
    )


def test_eligibility_classifications_and_horizon_gating() -> None:
    preparer = TimeSeriesDataPreparer(stale_days=30)

    # 1. All zero/invalid observations -> INVALID_HISTORY
    s_invalid = _make_series([], zero_invalid=4)
    elig_inv = preparer.assess_eligibility(s_invalid)
    assert elig_inv.overall_status == ForecastEligibility.INVALID_HISTORY
    assert elig_inv.supported_horizons == []

    # 2. Fewer than 3 distinct days -> INSUFFICIENT_DATA
    s_insuff = _make_series([100.0, 102.0])
    elig_ins = preparer.assess_eligibility(s_insuff)
    assert elig_ins.overall_status == ForecastEligibility.INSUFFICIENT_DATA
    assert elig_ins.eligible_models == []
    assert "7" in elig_ins.blocked_horizons

    # 3. 3 distinct days (span 2d) -> LIMITED_HISTORY (only Naive allowed, 30d blocked)
    s_lim = _make_series([100.0, 101.0, 102.0])
    elig_lim = preparer.assess_eligibility(s_lim)
    assert elig_lim.overall_status == ForecastEligibility.LIMITED_HISTORY
    assert elig_lim.eligible_models == ["naive"]
    assert 7 in elig_lim.supported_horizons
    assert "30" in elig_lim.blocked_horizons

    # 4. Stale data -> STALE_DATA
    s_stale = _make_series([100.0 + i for i in range(10)], freshness="stale")
    elig_stale = preparer.assess_eligibility(s_stale)
    assert elig_stale.overall_status == ForecastEligibility.STALE_DATA

    # 5. 10-day fresh series -> ELIGIBLE for smoothing/trend, INSUFFICIENT_SEASONALITY for HW/SNaive
    s_elig = _make_series([50.0 + 0.5 * i for i in range(10)])
    elig_ok = preparer.assess_eligibility(s_elig)
    assert elig_ok.overall_status == ForecastEligibility.ELIGIBLE
    assert "holt_trend" in elig_ok.eligible_models
    assert elig_ok.model_eligibility["holt_winters"] == (
        ForecastEligibility.INSUFFICIENT_SEASONALITY.value
    )
    assert 30 in elig_ok.supported_horizons
    assert "90" in elig_ok.blocked_horizons

    # 6. >= 15 days across 2+ cycles unlocks seasonal models
    s_seas = _make_series([100.0 + (i % 7) * 2.0 for i in range(21)])
    elig_seas = preparer.assess_eligibility(s_seas)
    assert "seasonal_naive" in elig_seas.eligible_models
    assert "holt_winters" in elig_seas.eligible_models
    assert "arima_210" in elig_seas.eligible_models


def test_models_backtesting_intervals_and_metrics_zero_handling() -> None:
    # Weekly seasonal synthetic trend series (21 days)
    values = [100.0 + 0.4 * i + [0.0, 2.0, 4.0, 1.0, -2.0, -3.0, 1.0][i % 7] for i in range(21)]

    n_out = fit_naive(values, horizon=7)
    assert n_out.validation_passed and len(n_out.point_forecasts) == 7

    sn_out = fit_seasonal_naive(values, horizon=7, seasonal_period=7)
    assert sn_out.validation_passed and sn_out.point_forecasts[0] == values[-7]

    ma_out = fit_moving_average(values, horizon=7)
    ses_out = fit_simple_exponential_smoothing(values, horizon=7)
    holt_out = fit_holt_trend(values, horizon=7)
    hw_out = fit_holt_winters_seasonal(values, horizon=7, seasonal_period=7)
    ar_out = fit_arima_differenced_ar(values, horizon=7)
    for out in (ma_out, ses_out, holt_out, hw_out, ar_out):
        assert out.validation_passed
        assert len(out.point_forecasts) == 7
        assert all(x >= 0.0 for x in out.point_forecasts)

    # Zero-value MAPE safety
    m_zero = compute_forecast_metrics(
        actuals=[10.0, 0.0, 12.0],
        predicted=[10.5, 1.0, 11.5],
        currency_code="USD",
    )
    assert m_zero.mae is not None
    assert m_zero.rmse is not None
    assert m_zero.smape is not None
    assert m_zero.mape is None
    assert "zero or near-zero" in (m_zero.mape_note or "").lower()

    # Rolling-origin backtest selects parsimonious winner & detects seasonal superiority vs Naive
    series = _make_series(values)
    backtester = RollingOriginBacktester()
    all_bt, winner = backtester.evaluate_all_eligible(series, eval_horizon=3)
    assert winner is not None
    hw_bt = next(b for b in all_bt if b.model_key == "holt_winters")
    assert hw_bt.fold_count >= 2
    assert hw_bt.metrics.mae is not None
    assert hw_bt.baseline_mae is not None
    assert hw_bt.beats_baseline is True
    assert hw_bt.validation_status == ForecastModelValidationStatus.VALIDATED

    lowers, uppers, imeth = build_prediction_intervals(
        point_forecasts=hw_out.point_forecasts,
        residuals=hw_out.in_sample_residuals,
        currency_code="USD",
    )
    assert all(
        lo is not None and hi is not None and lo <= hi
        for lo, hi in zip(lowers, uppers, strict=True)
    )
    assert "never guaranteed" in imeth.lower()

    conf = assess_forecast_confidence(
        series=series,
        eligibility_status=ForecastEligibility.ELIGIBLE,
        backtest_result=winner,
        horizon_days=14,
    )
    assert conf.tier in {ForecastConfidenceTier.HIGH, ForecastConfidenceTier.MEDIUM}
    assert "data_completeness" in conf.factors
    assert "beats_naive_baseline" in conf.factors


def test_claim_guard_rejects_guaranteed_or_demand_hallucinations() -> None:
    assert _UNSUPPORTED_FORECAST_CLAIM_RE.search("Prices will definitely increase next month.")
    assert _UNSUPPORTED_FORECAST_CLAIM_RE.search("Guaranteed demand growth is expected.")
    assert not _UNSUPPORTED_FORECAST_CLAIM_RE.search(
        "Empirical 90% intervals reflect historical residual dispersion and not future guarantees."
    )
    _ = ForecastExplanationGenerator
