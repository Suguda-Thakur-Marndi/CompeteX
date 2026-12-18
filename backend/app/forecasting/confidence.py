"""Transparent, decomposed confidence scoring separating skill, completeness, and volatility."""

from __future__ import annotations

from app.forecasting.models import (
    BacktestModelResult,
    ConfidenceAssessment,
    PreparedSeries,
)
from app.models.forecasting import (
    ForecastConfidenceTier,
    ForecastEligibility,
    ForecastModelValidationStatus,
)


def assess_forecast_confidence(
    *,
    series: PreparedSeries,
    eligibility_status: ForecastEligibility,
    backtest_result: BacktestModelResult | None,
    horizon_days: int,
) -> ConfidenceAssessment:
    """Compute explicit confidence factors without hiding uncertainty behind a magic number."""
    n_obs = len(series.daily_series)
    if eligibility_status in {
        ForecastEligibility.INSUFFICIENT_DATA,
        ForecastEligibility.INVALID_HISTORY,
        ForecastEligibility.STALE_DATA,
        ForecastEligibility.MODEL_VALIDATION_FAILED,
    }:
        return ConfidenceAssessment(
            tier=ForecastConfidenceTier.INSUFFICIENT,
            factors={
                "model_evaluation_quality": "unavailable",
                "data_completeness": round(
                    max(
                        0.0,
                        1.0
                        - (
                            series.missing_periods_count
                            / max(1, n_obs + series.missing_periods_count)
                        ),
                    ),
                    4,
                ),
                "source_reliability": round(series.source_reliability_ratio, 4),
                "matching_quality": round(series.matching_quality_score, 4),
                "data_freshness": series.data_freshness,
                "eligibility_status": eligibility_status.value,
                "horizon_days": horizon_days,
            },
            explanation=(
                f"Confidence classified as INSUFFICIENT because series eligibility is "
                f"{eligibility_status.value}."
            ),
        )

    completeness = (
        round(n_obs / max(1, n_obs + series.missing_periods_count), 4) if n_obs > 0 else 0.0
    )
    beats_baseline = backtest_result.beats_baseline if backtest_result else None
    val_status = (
        backtest_result.validation_status.value
        if backtest_result
        else ForecastModelValidationStatus.NOT_VALIDATED.value
    )
    pi_cov = (
        float(backtest_result.metrics.pi_coverage)
        if backtest_result and backtest_result.metrics.pi_coverage is not None
        else None
    )

    prices = [pt.price for pt in series.daily_series]
    mean_p = sum(prices) / len(prices) if prices else 0.0
    if len(prices) >= 2 and mean_p > 0:
        var = sum((p - mean_p) ** 2 for p in prices) / (len(prices) - 1)
        cov = (var**0.5) / mean_p
    else:
        cov = 0.0

    # Transparent rule table rather than opaque learned weights
    if (
        eligibility_status == ForecastEligibility.ELIGIBLE
        and val_status == ForecastModelValidationStatus.VALIDATED.value
        and (beats_baseline is True or cov <= 0.08)
        and completeness >= 0.70
        and series.source_reliability_ratio >= 0.70
        and series.data_freshness == "fresh"
        and horizon_days <= 30
        and cov <= 0.25
    ):
        tier = ForecastConfidenceTier.HIGH
        reason = (
            "Validated rolling-origin backtest, >=70% calendar completeness, fresh observations, "
            "and bounded price dispersion."
        )
    elif (
        n_obs >= 5
        and series.data_freshness in {"fresh", "aging"}
        and completeness >= 0.35
        and eligibility_status
        in {ForecastEligibility.ELIGIBLE, ForecastEligibility.LIMITED_HISTORY}
    ):
        tier = ForecastConfidenceTier.MEDIUM
        reason = (
            "Acceptable observation span and freshness; wider horizon, limited seasonality, or "
            "moderate variance constrains certainty to MEDIUM."
        )
    else:
        tier = ForecastConfidenceTier.LOW
        reason = (
            "Sparse observations, longer horizon extrapolation, high volatility, or unvalidated "
            "baseline comparison limits forecast confidence to LOW."
        )

    factors = {
        "model_validation_status": val_status,
        "beats_naive_baseline": beats_baseline,
        "backtest_mae": (
            str(backtest_result.metrics.mae)
            if backtest_result and backtest_result.metrics.mae is not None
            else None
        ),
        "backtest_rmse": (
            str(backtest_result.metrics.rmse)
            if backtest_result and backtest_result.metrics.rmse is not None
            else None
        ),
        "pi_coverage": pi_cov,
        "historical_coeff_of_variation": round(cov, 4),
        "data_completeness": completeness,
        "source_reliability": round(series.source_reliability_ratio, 4),
        "matching_quality": round(series.matching_quality_score, 4),
        "data_freshness": series.data_freshness,
        "horizon_days": horizon_days,
    }
    return ConfidenceAssessment(tier=tier, factors=factors, explanation=reason)
