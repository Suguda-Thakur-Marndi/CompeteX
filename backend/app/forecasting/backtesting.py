"""Rolling-origin / expanding-window time-series backtesting without future leakage."""

from __future__ import annotations

import math

from app.forecasting.baselines import fit_naive
from app.forecasting.metrics import compute_forecast_metrics
from app.forecasting.model_registry import MODEL_SPECS, get_model_spec, run_model_fit
from app.forecasting.models import BacktestModelResult, MetricSummary, PreparedSeries
from app.forecasting.prediction_intervals import build_prediction_intervals
from app.models.forecasting import ForecastModelValidationStatus


class RollingOriginBacktester:
    """Evaluates candidate forecasting models chronologically on historical origins only."""

    def evaluate_model(
        self,
        series: PreparedSeries,
        *,
        model_key: str,
        eval_horizon: int = 3,
        max_folds: int = 10,
    ) -> BacktestModelResult:
        spec = get_model_spec(model_key)
        daily = series.daily_series
        values = [pt.price for pt in daily]
        n = len(values)
        min_train = max(3, spec.requires_min_observations)

        if n <= min_train:
            return BacktestModelResult(
                model_key=spec.model_key,
                model_version=spec.model_version,
                complexity_rank=spec.complexity_rank,
                validation_status=ForecastModelValidationStatus.NOT_VALIDATED,
                metrics=compute_forecast_metrics(
                    actuals=[], predicted=[], currency_code=series.currency_code
                ),
                baseline_mae=None,
                baseline_rmse=None,
                beats_baseline=None,
                fold_count=0,
                error_reason=(
                    f"Model '{spec.model_key}' requires > {min_train} daily observations for "
                    f"rolling-origin evaluation; only {n} available before cutoff."
                ),
            )

        span_days = (daily[-1].obs_date - daily[0].obs_date).days
        if span_days < spec.requires_min_span_days:
            return BacktestModelResult(
                model_key=spec.model_key,
                model_version=spec.model_version,
                complexity_rank=spec.complexity_rank,
                validation_status=ForecastModelValidationStatus.NOT_VALIDATED,
                metrics=compute_forecast_metrics(
                    actuals=[], predicted=[], currency_code=series.currency_code
                ),
                baseline_mae=None,
                baseline_rmse=None,
                beats_baseline=None,
                fold_count=0,
                error_reason=(
                    f"Model '{spec.model_key}' requires >= {spec.requires_min_span_days}d span; "
                    f"observed {span_days}d."
                ),
            )

        step_stride = max(1, (n - min_train) // max_folds)
        origins = list(range(min_train, n, step_stride))
        if len(origins) > max_folds:
            origins = origins[-max_folds:]

        actuals: list[float] = []
        model_preds: list[float] = []
        lowers: list[float | None] = []
        uppers: list[float | None] = []
        naive_preds: list[float] = []
        folds_completed = 0

        for origin_idx in origins:
            # STRICT CHRONOLOGICAL SLICE: zero visibility into values[origin_idx:]
            train_slice = values[:origin_idx]
            h_fold = min(eval_horizon, n - origin_idx)
            if h_fold < 1:
                continue

            fit_out = run_model_fit(spec.model_key, train_slice, horizon=h_fold)
            if (
                not fit_out.validation_passed
                or len(fit_out.point_forecasts) != h_fold
                or not all(math.isfinite(x) for x in fit_out.point_forecasts)
            ):
                return BacktestModelResult(
                    model_key=spec.model_key,
                    model_version=spec.model_version,
                    complexity_rank=spec.complexity_rank,
                    validation_status=ForecastModelValidationStatus.NOT_VALIDATED,
                    metrics=compute_forecast_metrics(
                        actuals=[], predicted=[], currency_code=series.currency_code
                    ),
                    baseline_mae=None,
                    baseline_rmse=None,
                    beats_baseline=None,
                    fold_count=folds_completed,
                    error_reason=fit_out.failure_reason
                    or f"Model '{spec.model_key}' failed validation on origin fold {origin_idx}.",
                )

            naive_out = fit_naive(train_slice, horizon=h_fold)
            lo_list, hi_list, _ = build_prediction_intervals(
                point_forecasts=fit_out.point_forecasts,
                residuals=fit_out.in_sample_residuals,
                currency_code=series.currency_code,
            )

            folds_completed += 1
            for k in range(h_fold):
                actuals.append(values[origin_idx + k])
                model_preds.append(fit_out.point_forecasts[k])
                lowers.append(float(lo_list[k]) if lo_list[k] is not None else None)
                uppers.append(float(hi_list[k]) if hi_list[k] is not None else None)
                naive_preds.append(naive_out.point_forecasts[k])

        if folds_completed == 0:
            return BacktestModelResult(
                model_key=spec.model_key,
                model_version=spec.model_version,
                complexity_rank=spec.complexity_rank,
                validation_status=ForecastModelValidationStatus.NOT_VALIDATED,
                metrics=compute_forecast_metrics(
                    actuals=[], predicted=[], currency_code=series.currency_code
                ),
                baseline_mae=None,
                baseline_rmse=None,
                beats_baseline=None,
                fold_count=0,
                error_reason="No completed evaluation folds.",
            )

        model_metrics: MetricSummary = compute_forecast_metrics(
            actuals=actuals,
            predicted=model_preds,
            currency_code=series.currency_code,
            lowers=lowers,
            uppers=uppers,
        )
        naive_metrics = compute_forecast_metrics(
            actuals=actuals,
            predicted=naive_preds,
            currency_code=series.currency_code,
        )

        beats: bool | None = None
        if (
            spec.model_key != "naive"
            and model_metrics.mae is not None
            and naive_metrics.mae is not None
        ):
            beats = model_metrics.mae < naive_metrics.mae or (
                model_metrics.mae == naive_metrics.mae
                and model_metrics.rmse is not None
                and naive_metrics.rmse is not None
                and model_metrics.rmse < naive_metrics.rmse
            )
            val_status = (
                ForecastModelValidationStatus.VALIDATED
                if beats
                else ForecastModelValidationStatus.OUTPERFORMED_BY_BASELINE
            )
        else:
            val_status = (
                ForecastModelValidationStatus.VALIDATED
                if model_metrics.mae is not None
                else ForecastModelValidationStatus.NOT_VALIDATED
            )

        return BacktestModelResult(
            model_key=spec.model_key,
            model_version=spec.model_version,
            complexity_rank=spec.complexity_rank,
            validation_status=val_status,
            metrics=model_metrics,
            baseline_mae=naive_metrics.mae,
            baseline_rmse=naive_metrics.rmse,
            beats_baseline=beats,
            fold_count=folds_completed,
        )

    def evaluate_all_eligible(
        self,
        series: PreparedSeries,
        *,
        eval_horizon: int = 3,
    ) -> tuple[list[BacktestModelResult], BacktestModelResult | None]:
        """Run rolling-origin evaluation on eligible models and select best parsimonious winner."""
        results: list[BacktestModelResult] = []
        for spec in MODEL_SPECS:
            res = self.evaluate_model(series, model_key=spec.model_key, eval_horizon=eval_horizon)
            results.append(res)

        valid_winners = [
            r
            for r in results
            if r.metrics.mae is not None
            and (
                r.validation_status == ForecastModelValidationStatus.VALIDATED
                or r.model_key == "naive"
            )
        ]
        if not valid_winners:
            return results, None

        # Prefer lower MAE, then lower RMSE, then simpler model (lower complexity_rank)
        winner = min(
            valid_winners,
            key=lambda r: (
                float(r.metrics.mae) if r.metrics.mae is not None else math.inf,
                float(r.metrics.rmse) if r.metrics.rmse is not None else math.inf,
                r.complexity_rank,
            ),
        )
        return results, winner
