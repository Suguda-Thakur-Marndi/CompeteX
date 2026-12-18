# CompeteX AI — Phase 9 Model Evaluation & Backtesting Protocol

## 1. Rolling-Origin Evaluation (`RollingOriginBacktester`)

`backend/app/forecasting/backtesting.py` evaluates every eligible model strictly chronologically on historical origins without lookahead:

1. Minimum initial training slice equals `max(3, spec.requires_min_observations)` daily points.
2. Up to `max_folds = 10` expanding-window origins are stepped chronologically through `values[min_train : n]`.
3. For each fold origin `origin_idx`:
   - Only `train_slice = values[:origin_idx]` is visible to `run_model_fit(spec.model_key, train_slice, horizon=h_fold)`.
   - Matched Naive baseline (`fit_naive(train_slice, horizon=h_fold)`) is evaluated on the exact same origins and horizon steps `h_fold = min(eval_horizon, n - origin_idx)`.
4. Aggregate out-of-sample forecast errors and baseline comparisons are persisted to `forecast_evaluations`.

## 2. Deterministic Error Metrics & Zero-Price Guards (`metrics.py`)

All error metrics handle sparse slices and zero prices safely:

- **MAE** (`mean(|predicted - actual|)`)
- **RMSE** (`sqrt(mean((predicted - actual)^2))`)
- **MAPE** — **Explicitly zero-guarded:** If **any** evaluation target satisfies `abs(actual) <= 1e-6`, `mape` is stored as `None` (`null` in JSON) with an explicit `mape_note` explaining the exact count of zero/near-zero actuals (`"MAPE omitted because N evaluation observation(s) have zero or near-zero actual price; MAE, RMSE, and sMAPE are reported instead."`) rather than dividing by zero or injecting epsilon noise.
- **sMAPE** (`mean(2 * |p - a| / (|a| + |p|)) * 100`) for symmetric comparison where `|a| + |p| > 1e-6`.
- **WAPE** (`sum(|p - a|) / sum(|a|) * 100`) weighted by realized price magnitude.
- **Mean Bias** (`mean(predicted - actual)`) to surface systematic over/under-forecasting drift.
- **PI Coverage** (`hits / counted`) measuring empirical fraction of out-of-sample actuals falling inside `[lower_bound, upper_bound]`.

## 3. Model Selection & Validation Status Governance

- **Honest Validation Baseline:** All 7 models in `forecast_model_registry` initialize as `NOT_VALIDATED`. A model only earns `VALIDATED` status on a specific series/backtest evaluation when out-of-sample MAE/RMSE satisfies valid execution (`validation_passed = True`) and compares credibly against the `naive` baseline (`beats_baseline = mae <= baseline_mae and rmse <= baseline_rmse * 1.05`).
- **Parsimonious Tie-Breaking (`ForecastingEngine`):** When `model_key` is omitted (`"auto"`), candidate models are ranked by out-of-sample `MAE`, preferring simpler lower-`complexity_rank` models when accuracy ties cleanly (`naive -> moving_average -> simple_exponential_smoothing -> holt_trend -> seasonal_naive -> holt_winters -> arima_210`), and refusing complex seasonal or autoregressive models when history is shorter than required.

## 4. Live Dataset Sufficiency Audit (`2026-12-17`)

Before deploying or reporting model metrics on the running Docker environment (`competex`), an audit of all persisted `price_observations` was conducted across active organizations:

| Organization | Products | Observations | Max Obs / Product | Distinct Calendar Days | Forecasting Readiness |
|---|---|---|---|---|---|
| `Live E2E Org` | 50 | 75 | 2 | 1 | `INSUFFICIENT_DATA` / `INVALID_HISTORY` (7 zero/null prices) |
| `Phase51 Live Org` | 50 | 75 | 2 | 1 | `INSUFFICIENT_DATA` / `INVALID_HISTORY` (7 zero/null prices) |
| `Phase61 Org A` | 20 | 30 | 2 | 1 | `INSUFFICIENT_DATA` / `INVALID_HISTORY` (1 zero/null price) |
| `Phase9 Live Org A` (`verify_phase9_live.py` live Figma sync) | 20 | 20 | 1 | 1 | `19` `INSUFFICIENT_DATA`, `1` `INVALID_HISTORY` |

**Result:** Because live storefront collections have accumulated only `1` distinct calendar day per product, **all** 7 models remain honestly classified as `NOT_VALIDATED` against live data, and live UI/API requests refuse to emit synthetic forecasts. Rolling-origin multi-day model fitting, Naive comparison, MAPE zero-price exclusion, and cutoff anti-leakage behavior are verified using isolated multi-day synthetic/fixture series inside `tests/test_phase9_forecasting_unit.py` and `tests/test_phase9_api_and_e2e.py`.
