# CompeteX AI — Phase 9 Architecture
## Predictive Market Intelligence & Forecasting Engine

## 1. Architectural Overview

Phase 9 extends the existing CompeteX AI platform (Phases 1–8) with a **deterministic, cutoff-strict, reproducible Predictive Market Intelligence & Forecasting Engine**. Forecasting runs strictly inside the existing FastAPI + PostgreSQL + Redis + React/TypeScript Observatory stack with zero duplicate collection, currency, or alerting pipelines.

```
Historical Evidence (Phases 2–8)
  ├─ price_observations (append-only, data_quality_status)
  ├─ products & competitors & markets
  ├─ product_match_reviews (validated cross-source matches)
  └─ exchange_rate_observations (Frankfurter API v2)
         │
         ▼
backend/app/forecasting/
  ├─ data_preparation.py    (Cutoff SQL filter observed_at <= training_cutoff, daily aggregation, gap preservation)
  ├─ feature_engineering.py (Rolling averages, lags, volatility, discount frequency, snapshots)
  ├─ model_registry.py      (7 pure-Python reproducible statistical & baseline models)
  ├─ baselines.py           (Naive & Seasonal Naive m=7 benchmarks)
  ├─ statistical_models.py  (MA, SES, Holt Damped, Holt-Winters Additive, ARIMA(2,1,0) OLS+Ridge)
  ├─ backtesting.py         (Rolling-origin evaluation vs Naive baseline)
  ├─ prediction_intervals.py(Empirical conformal residual intervals, 1-sigma / 2-sigma quantiles)
  ├─ confidence.py          (Transparent decomposed tiers: INSUFFICIENT / LOW / MEDIUM / HIGH)
  ├─ trend_analysis.py      (Price, competitor stability, discount, availability intelligence)
  ├─ anomaly_detection.py   (Z-score, MAD, % jump, unusual discount, competitor divergence, quality guard)
  ├─ explanations.py        (Bounded Phase 3 LLM narrative + claim-guard + deterministic fallback)
  ├─ schemas.py & service.py(Tenant-isolated async execution, idempotency, semaphores, caching)
  └─ __init__.py
         │
         ├──► PostgreSQL (7 Phase 9 tables via Alembic 20261217_0011)
         ├──► Phase 5 Monitoring & Alerts (DetectedChange + AlertEvent + NotificationDispatcher)
         ├──► Phase 6 Strategic Reports (predictive_intelligence summary section)
         ├──► Phase 7 Simulations (explicit user-input assumption seeding with provenance)
         └──► Phase 3 Agents (read_persisted_forecasts_and_anomalies controlled tool)
```

## 2. Reusable Infrastructure (Zero Duplication)

- **Time-Series & Currency Integrity:** Reuses `app.analytics.currency_conversion.CurrencyConversionEngine` (`convert(amount=..., from_currency=..., to_currency=..., observation_date=...)`), `app.analytics.fx_provider.build_exchange_rate_provider` (Frankfurter API v2), `round_monetary_amount`, `ensure_utc`, `classify_freshness`, and `build_validated_match_groups` directly.
- **Alert & Notification Dispatch:** High and critical anomalies detected by `MarketAnomalyDetector` emit idempotent `DetectedChange` records under a per-organization passive `"Predictive Anomaly Sentinel"` `MonitoringConfiguration` (`frequency="manual"`, `enabled=False`) and dispatch deduplicated `AlertEvent` notifications via `app.notifications.service.NotificationDispatcher(email_provider=build_email_provider(settings))`.
- **LLM Execution & Claim Safety:** Reuses Phase 3's configurable provider factory cleanly with deterministic claim validation (`_UNSUPPORTED_FORECAST_CLAIM_RE`) and immediate deterministic fallback when AI credentials are absent or invalid.
- **Queueing, Concurrency & Caching:** Bounded via per-event-loop `asyncio.Semaphore(settings.forecast_max_concurrency)` (`4`), Redis idempotency / response cache (`forecast_cache_ttl_seconds=300`), and database-backed `ForecastJob` lifecycle tracking (`/cancel` support and terminal `409 Conflict` guards).

## 3. PostgreSQL Data Model (`20261217_0011_phase9_forecasting_engine.py`)

Added seven additive tenant-isolated tables without altering existing Phases 1–8 schema semantics:

1. `forecast_model_registry` — Canonical registered deterministic models, versioning (`model_key`, `model_version`), minimum sample thresholds, hyperparameters, and limitations.
2. `forecast_jobs` — Execution queue/job lifecycle (`queued`, `running`, `completed`, `insufficient_data`, `failed`, `cancelled`), idempotency keys (`uq_forecast_jobs_org_idemp`), and cancellation state.
3. `forecast_runs` — Immutable snapshot of each forecast run: `training_cutoff`, `window_days`, `horizon_days`, `currency_code`, `fx_fallback_policy`, `fx_provenance_summary`, `eligibility_status`, `confidence_tier`, `confidence_factors_json`, frozen `historical_series_json`, `backtest_summary_json`, and `limitations_json`.
4. `forecast_predictions` — Step-by-step Decimal predictions (`step_index`, `target_date`, `predicted_price`, `lower_bound`, `upper_bound`, `currency_code`, `is_baseline_reference`).
5. `forecast_evaluations` — Persisted rolling-origin backtesting results (`mae`, `rmse`, `mape`, `mape_note`, `smape`, `wape`, `mean_bias`, `pi_coverage`, `baseline_model_key`, `baseline_mae`, `baseline_rmse`, `beats_baseline`, `validation_status`).
6. `forecast_feature_snapshots` — Auditable chronological feature vectors captured per cutoff window (`rolling_mean_7d`, `rolling_std_7d`, `discount_frequency_30d`, lag ratios, missing-period counts).
7. `market_anomalies` — Deduplicated statistical and quality anomalies (`uq_market_anomalies_org_dedup`), provenance (`price_observation_id`, `evidence_id`, `source_url`), Phase 5 alert link (`alert_event_id`), and triage workflow (`open`, `acknowledged`, `resolved`, `dismissed`).

## 4. Runtime Configuration (`backend/app/core/config.py`)

- `FORECAST_MAX_HORIZON_DAYS` (default `90`)
- `FORECAST_MAX_WINDOW_DAYS` (default `365`)
- `FORECAST_MAX_PRODUCTS_PER_REQUEST` (default `20`)
- `FORECAST_MAX_CONCURRENCY` (default `4`)
- `FORECAST_CACHE_TTL_SECONDS` (default `300`)
- `FORECAST_STALE_DAYS` (default `30`)
- `FORECAST_AI_ENABLED` (default `True`)

## 5. Observatory Frontend Structure (`frontend/src/`)

- `types/forecasting.ts` — Strongly typed Phase 9 DTOs and status enums.
- `services/forecastingService.ts` — Typed REST client calling `/api/v1/forecasting/*` via `apiRequest`.
- `hooks/useForecasting.ts` — TanStack Query hooks with cache invalidation across forecasts, backtests, and anomaly triage.
- `modules/forecasting/`:
  - `ForecastBadges.tsx` — Status pills for Eligibility, Confidence Tier, Model Validation, and Anomaly Severity.
  - `ForecastOverviewModule.tsx` — Sufficiency gate KPIs, model validation status, recent runs, and recent anomalies.
  - `PriceForecastingModule.tsx` — Cutoff-strict forecaster, Recharts `ComposedChart` with `90%` empirical bands, decomposed confidence panel, and Phase 7 simulation handoff.
  - `CompetitorForecastModule.tsx` — Competitor stability, trend direction, and validated match-group summary.
  - `DiscountIntelligenceModule.tsx` — Discount cadence, observed discount depths, and availability transitions.
  - `AnomalyCenterModule.tsx` — Statistical/quality scanner, filters, and Acknowledge/Resolve/Dismiss workflow.
  - `ModelPerformanceModule.tsx` — Registry matrix and rolling-origin backtesting table vs Naive baseline.
- `pages/`: Six lazy-friendly route pages (`/forecasting`, `/forecasting/prices`, `/forecasting/competitors`, `/forecasting/discounts`, `/forecasting/anomalies`, `/forecasting/models`) integrated into `App.tsx` and `AppLayout.tsx`.
