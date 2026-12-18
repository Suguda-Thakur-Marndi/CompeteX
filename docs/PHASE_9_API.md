# CompeteX AI — Phase 9 Predictive Intelligence API Reference

All endpoints live under `/api/v1/forecasting` (`21` route paths, `23` HTTP operations), require JWT authentication (`401` unauthenticated), enforce organization-level tenant isolation (`403` cross-tenant), and require `ADMIN` or `OWNER` (non-`VIEWER`) permissions for write/execution endpoints (`403` for `VIEWER` mutations).

## 1. Overview & Sufficiency Readiness

| Method | Path | Description | Auth / Role |
|---|---|---|---|
| `GET` | `/api/v1/forecasting/overview` | Persisted catalog counts, readiness summary, registered model validation counts, recent forecast runs, recent anomalies, and explicit disclaimer. | Authenticated tenant member |
| `GET` | `/api/v1/forecasting/eligibility` | Paginated per-product readiness audit (`limit` `1..50`, `offset >= 0`). | Authenticated tenant member |
| `GET` | `/api/v1/forecasting/eligibility/{product_id}` | Single-product sufficiency gate check, per-model readiness, supported/blocked horizons (`window_days` `7..365`, optional `target_currency`, optional `training_cutoff`). | Authenticated tenant member |

## 2. Forecast Execution & Lifecycle

| Method | Path | Description | Auth / Role |
|---|---|---|---|
| `POST` | `/api/v1/forecasting/forecasts` | Execute or queue (`async_mode=true`) a cutoff-strict deterministic price forecast. Returns `insufficient_data` with zero predictions when series fails gates; validates `horizon_days in {7, 14, 30, 60, 90}` (`422` otherwise) and honors `idempotency_key`. | `ADMIN` / `OWNER` (`201`) |
| `GET` | `/api/v1/forecasting/forecasts` | List persisted `ForecastRun` snapshots scoped by `organization_id` and optional `product_id`. | Authenticated tenant member |
| `GET` | `/api/v1/forecasting/forecasts/{forecast_id}` | Get run metadata, frozen `historical_series_snapshot`, predictions, FX provenance summary, backtest summary, confidence decomposition, limitations, and disclaimer. | Authenticated tenant member (`403` cross-tenant) |
| `GET` | `/api/v1/forecasting/forecasts/{forecast_id}/predictions` | Retrieve prediction horizon points (`predicted_price`, `lower_bound`, `upper_bound`, `currency_code`). | Authenticated tenant member |
| `POST` | `/api/v1/forecasting/forecasts/{forecast_id}/cancel` | Cancel an active `queued` or `running` forecast job; returns `409 Conflict` when already completed or cancelled. | `ADMIN` / `OWNER` (`200` / `409`) |
| `POST` | `/api/v1/forecasting/forecasts/{forecast_id}/to-simulation-assumption` | Export explicit user-selectable Phase 7 simulation assumptions tagged `source_type="user_input"` and `source_reference="phase9_forecast:{id}"` without mutating simulation history. | Authenticated tenant member |

## 3. Model Registry & Rolling-Origin Backtesting

| Method | Path | Description | Auth / Role |
|---|---|---|---|
| `GET` | `/api/v1/forecasting/models` | List all 7 registered deterministic forecasting models (`model_key`, `model_version`, `validation_status`, minimum thresholds, hyperparameters, limitations). | Authenticated tenant member |
| `GET` | `/api/v1/forecasting/models/{model_id}` | Inspect single registered model metadata. | Authenticated tenant member |
| `GET` | `/api/v1/forecasting/models/{model_id}/evaluations` | List historical rolling-origin `ForecastEvaluation` records for one model (`limit` `1..100`). | Authenticated tenant member |
| `POST` | `/api/v1/forecasting/backtests` | Run rolling-origin backtesting for eligible models vs Naive baseline and persist metrics to `forecast_evaluations`. | `ADMIN` / `OWNER` (`201`) |
| `GET` | `/api/v1/forecasting/backtests` | List persisted evaluations scoped by organization and optional `product_id`. | Authenticated tenant member |
| `GET` | `/api/v1/forecasting/backtests/{backtest_id}` | Retrieve single persisted `ForecastEvaluation` breakdown (`mae`, `rmse`, `mape`, `mape_note`, `smape`, `wape`, `mean_bias`, `pi_coverage`, `beats_baseline`, `validation_status`). | Authenticated tenant member (`403` cross-tenant) |

## 4. Anomaly Detection & Triage

| Method | Path | Description | Auth / Role |
|---|---|---|---|
| `POST` | `/api/v1/forecasting/anomalies/scan` | Run deterministic statistical and quality scan (`window_days` `7..365`), deduplicate in PostgreSQL, and bridge `high`/`critical` findings to Phase 5 `AlertEvent`. | `ADMIN` / `OWNER` (`201`) |
| `GET` | `/api/v1/forecasting/anomalies` | List persisted anomalies with optional `status`, `severity`, and `refresh` filters. | Authenticated tenant member |
| `GET` | `/api/v1/forecasting/anomalies/{anomaly_id}` | Get full anomaly evidence, z-score, MAD, percentage delta, and reference mean/median. | Authenticated tenant member (`403` cross-tenant) |
| `PATCH` | `/api/v1/forecasting/anomalies/{anomaly_id}/status` | Triage anomaly (`open`, `acknowledged`, `resolved`, `dismissed`) with optional `resolution_note`. | `ADMIN` / `OWNER` (`200`) |

## 5. Multi-Dimensional Trend Intelligence

| Method | Path | Description | Auth / Role |
|---|---|---|---|
| `GET` | `/api/v1/forecasting/trends/prices` | Chronological product price direction, annualized volatility estimates, and sufficiency eligibility per SKU (`window_days` `7..365`). | Authenticated tenant member |
| `GET` | `/api/v1/forecasting/trends/competitors` | Competitor price level stability, volatility, direction, and validated match-group counts without fabricating strategic intent claims. | Authenticated tenant member |
| `GET` | `/api/v1/forecasting/trends/discounts` | Historical discount observation frequency, average/maximum discount percentages, and explicit unavailable states (`NO_DISCOUNTS_OBSERVED`). | Authenticated tenant member |
| `GET` | `/api/v1/forecasting/trends/availability` | Historical availability transitions (`in_stock`, `out_of_stock`, etc.), freshness SLA telemetry, and forecast readiness status. | Authenticated tenant member |
