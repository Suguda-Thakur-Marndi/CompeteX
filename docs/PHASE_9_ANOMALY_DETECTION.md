# CompeteX AI — Phase 9 Market & Quality Anomaly Detection

## 1. Core Principles

`backend/app/forecasting/anomaly_detection.py` (`MarketAnomalyDetector`) detects anomalous pricing, discount, divergence, and quality events strictly from persisted observations using transparent deterministic statistics:

1. **Collection Quality Errors Isolated from Market Signals:** Observations with missing price, `price_amount <= 0`, or `data_quality_status == "invalid"` are routed immediately to **`DATA_QUALITY_ANOMALY`** (`severity="medium"`, method `"quality_and_zero_price_guard"`) and **excluded** from statistical price drop/spike baselines so scraper zero-price bugs never trigger false `PRICE_DROP` alerts.
2. **Duplicate Scrape Protection:** Exact `(observed_at, price_amount)` retries within the same `(product_id, currency)` series are deduplicated before statistical evaluation.
3. **Single-Currency Series Isolation:** Trailing reference windows (`window_days=90` default) compare observations only within the same `(product_id, currency_code)` stream, and cross-competitor comparisons normalize currencies explicitly via `CurrencyConversionEngine.convert` using date-pinned Frankfurter v2 FX quotes (`strict` fallback — skipped with limitation if FX rate is unavailable).
4. **PostgreSQL Idempotent Persistence:** Anomalies insert via `pg_insert(MarketAnomaly).on_conflict_do_nothing(constraint="uq_market_anomalies_org_dedup")`, guaranteeing repeated scans create zero duplicates.

## 2. Anomaly Types & Deterministic Triggers

| Anomaly Type | Detection Method | Default Statistical Trigger |
|---|---|---|
| `DATA_QUALITY_ANOMALY` | `quality_and_zero_price_guard` | `price_amount is None`, `price_amount <= 0`, or `data_quality_status == "invalid"`. |
| `PRICE_SPIKE` | `pct_change_threshold` / rolling Z-score / MAD | Percentage jump `>= +20.0%` vs prior observation, OR `>= +10.0%` vs trailing median coupled with `z_score >= 2.5` (when `>= 3` prior obs) or robust `mad_score >= 3.0`. |
| `PRICE_DROP` | `pct_change_threshold` / rolling Z-score / MAD | Percentage drop `<= -20.0%` vs prior observation, OR `<= -10.0%` vs trailing median coupled with `z_score <= -2.5` or `mad_score >= 3.0`. |
| `UNUSUAL_DISCOUNT` | `discount_baseline_comparison` | Observed discount `>= 25.0%` (`original_price_amount > price_amount`) AND exceeds historical discount baseline average by `>= +15.0` percentage points (`high` severity at `>= 40%`, else `medium`). |
| `COMPETITOR_DIVERGENCE` | Cross-merchant match-group median divergence | Only computed across validated `build_validated_match_groups` equivalents; triggers when normalized price diverges `>= 25.0%` from peer group median (skipping groups with unavailable historical FX). |

## 3. Phase 5 Alerting & Notification Integration

When `scan_organization(..., emit_alerts=True)` inserts a **newly detected** `MarketAnomaly` with severity `high` or `critical`:

1. Lazily ensures one passive manual-only sentinel `MonitoringConfiguration` (`name="Predictive Anomaly Sentinel"`, `target_type="market"`, `frequency="manual"`, `enabled=False`, `status="paused"`, `auto_research_enabled=False`) per organization — never triggering uncontrolled autonomous loops.
2. Inserts an idempotent Phase 5 `DetectedChange` (`uq_detected_change_org_fingerprint`, category `data_quality` or `pricing`, verified status, SHA-256 fingerprint).
3. Creates a deduplicated `AlertEvent` linked back to `MarketAnomaly.alert_event_id` and dispatches notifications through `NotificationDispatcher(email_provider=build_email_provider(settings))`.
4. Subsequent identical scans skip conflict rows cleanly, emitting zero duplicate `DetectedChange` or `AlertEvent` records.

## 4. Triage Workflow

Each anomaly tracks human review lifecycle via `PATCH /api/v1/forecasting/anomalies/{anomaly_id}/status`:
- `open` -> `acknowledged` -> `resolved` / `dismissed`
- Stores `resolution_note` cleanly in `metadata_json` (`acknowledged_at`, `resolved_at`, `reviewed_by`) with full source evidence links (`source_url`, `price_observation_id`, `evidence_id`, `z_score`, `mad_score`, `reference_mean`, `reference_median`).
