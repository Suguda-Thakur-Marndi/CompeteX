# CompeteX AI — Phase 9 Forecasting Methodology

## 1. Strict Epistemic & Anti-Leakage Principles

CompeteX AI Phase 9 enforces four hard boundaries across all predictive pipelines:

1. **Zero Future Data Leakage:** Every training query applies `PriceObservation.observed_at <= training_cutoff` directly at the SQL layer inside `TimeSeriesDataPreparer.prepare_series`. Future observations beyond `training_cutoff` never influence data cleaning, currency conversion, feature calculation, hyperparameter tuning, or residual interval calibration.
2. **Honest Refusal Over Synthetic Fitting:** Products lacking sufficient chronological distinct days or clean positive prices receive `ELIGIBILITY` gate refusal (`status = "insufficient_data"`, zero synthetic points emitted). Forecasts are explicit statistical estimates—never guaranteed market outcomes, demand predictions, or revenue projections (`FORECAST_DISCLAIMER`).
3. **Currency Isolation & Provenance:** Series are normalized strictly into one target ISO-4217 currency per forecast run (`product.currency` by default). Cross-currency observations convert strictly via `CurrencyConversionEngine.convert` using date-pinned Frankfurter API v2 historical rates matching the observation's timestamp, under explicit `strict` (default) or `prior_available` fallback policies. Hardcoded FX rates are prohibited.
4. **No Fabricated Missing-Day Filling:** Multiple same-day captures are aggregated into distinct daily averages after deduplicating identical `(observed_at, price_amount)` retries. Missing calendar days are tracked transparently in `missing_periods_count` rather than forward-filled as fake market observations.

## 2. Deterministic Eligibility & Sufficiency Gates

`TimeSeriesDataPreparer.assess_eligibility` deterministically classifies each `(product, currency, training_cutoff)` stream:

| Classification | Deterministic Rule | Forecast Behavior |
|---|---|---|
| `INVALID_HISTORY` | Zero valid positive prices (`n_obs == 0` with `zero_or_invalid_count > 0`) | Forecast blocked cleanly (`insufficient_data` run status) |
| `INSUFFICIENT_DATA` | `< 3` distinct chronological calendar days before cutoff | Forecast blocked; explains exact count (`n_days`) vs `3`-day minimum |
| `STALE_DATA` | Latest valid observation exceeds `stale_days` (`30` days default) | Forecast blocked; fresh collection required |
| `LIMITED_HISTORY` | `3 <= distinct_days < 5` | Suitable only for Naive random-walk baseline benchmark |
| `ELIGIBLE` | At least one non-naive model meets `requires_min_observations` and `requires_min_span_days` | Eligible for rolling-origin evaluation & multi-step projection |
| `INSUFFICIENT_SEASONALITY` | Applied per-model to `seasonal_naive` and `holt_winters` when `< 14` days / `< 13`d span | Seasonal models skipped; non-seasonal candidates evaluated |

### Horizon Span Gating (`HORIZON_MIN_SPAN_DAYS`)

Supported horizons (`SUPPORTED_HORIZONS = (7, 14, 30, 60, 90)`) require proportional observed span before projection:

- `7` days -> minimum `2` days span
- `14` days -> minimum `4` days span
- `30` days -> minimum `7` days span
- `60` days -> minimum `14` days span
- `90` days -> minimum `21` days span

Unsupported integer horizons (for example `45` days) fail Pydantic input validation with HTTP `422`.

## 3. Pure-Python Registered Forecasting Models (`MODEL_SPECS`)

Because heavy binary numeric stacks (`numpy`, `scipy`, `statsmodels`) are absent from the lean API image, all seven models execute deterministically in pure Python `float` math and quantize monetary outputs back to ISO-4217 `Decimal`:

1. **`naive` (`1.0.0`, Baseline)** — Requires `3` obs / `2`d span. Repeats last valid daily mean (`y_{T+h} = y_T`).
2. **`moving_average` (`1.0.0`, Smoothing)** — Requires `5` obs / `4`d span. Trailing equal-weight mean (`max_window=5`).
3. **`simple_exponential_smoothing` (`1.0.0`, SES)** — Requires `5` obs / `4`d span. Grid-searches `alpha in {0.15, 0.25, 0.35, 0.50, 0.65, 0.80}` by in-sample SSE without lookahead.
4. **`holt_trend` (`1.0.0`, Holt Damped)** — Requires `8` obs / `7`d span. Additive local linear trend with damping factor `damping_phi = 0.85` preventing explosive extrapolation.
5. **`seasonal_naive` (`1.0.0`, Seasonal Baseline)** — Requires `14` obs / `13`d span (`seasonal_period = 7`). Repeats value from `(t - 7)` modulo cycle.
6. **`holt_winters` (`1.0.0`, Additive Damped Seasonal)** — Requires `14` obs / `13`d span (`seasonal_period = 7`, `damping_phi = 0.85`). Estimates damped level, slope, and 7-day seasonal components.
7. **`arima_210` (`1.0.0`, Differenced Autoregressive)** — Requires `12` obs / `11`d span (`p=2, d=1, q=0, ridge=1e-3`). Solves first-differenced AR(2) via ridge-regularized normal equations and validates characteristic root stability before enabling projections (`MODEL_VALIDATION_FAILED` on unstable roots).

## 4. Prediction Intervals & Decomposed Confidence (`confidence.py`)

- **Empirical Prediction Intervals (`prediction_intervals.py`):** Computed from historical one-step-ahead / horizon-scaled residuals rather than fixed percentage assumptions, clamped strictly non-negative (`lower_bound >= 0.00`).
- **Decomposed Confidence Tier (`INSUFFICIENT`, `LOW`, `MEDIUM`, `HIGH`):** Never reduced to an opaque weighted average. Every run stores explicit `confidence_factors`:
  - `model_evaluation_quality`
  - `data_completeness` (`n_obs / (n_obs + missing_periods_count)`)
  - `source_reliability` (weighted ratio of `VALID` vs `PARTIAL` observations)
  - `matching_quality` (validated peer match score when used)
  - `data_freshness` (`fresh` / `aging` / `stale`)
  - `eligibility_status` and `horizon_days`
- `HIGH` confidence requires **every** strict condition simultaneously: `ELIGIBLE` series, `VALIDATED` model beating Naive (or ultra-low coefficient of variation `<= 0.08`), `completeness >= 0.70`, `source_reliability >= 0.70`, `fresh` data, `horizon_days <= 30`, and bounded dispersion (`cov <= 0.25`).

## 5. AI Explanation Guardrails (`explanations.py`)

LLM-assisted explanations are strictly optional post-processing steps summarizing *already persisted* numbers (`ForecastRun`, `ForecastEvaluation`, `MarketAnomaly`). `_UNSUPPORTED_FORECAST_CLAIM_RE` rejects responses containing speculative guarantees (`"guaranteed"`, `"will definitely"`, `"proven market demand"`, `"predicted revenue"`, etc.) and falls back automatically to deterministic template explanations whenever providers are unconfigured or reject claims.
