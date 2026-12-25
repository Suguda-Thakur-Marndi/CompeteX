# CompeteX AI — Phase 13 Monitoring & Alerting Report

**Verification Level:** `Implemented` / `Static validation passed` / `Local Docker verified` — **Live Prometheus/Grafana/Alertmanager containers & external alert paging destination: NOT DEPLOYED** (no external Slack/PagerDuty/SNS webhook or `SENTRY_DSN` configured).

## 1. Real Metrics Gaps Closed in Phase 13
Previously, `alerts.yml` referenced `competex_last_backup_success_timestamp_seconds`, but `/api/v1/metrics` did not emit it.
- **[observability.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/api/v1/observability.py):**
  - `_collect_backup_and_tls_status()` reads `latest_backup_status.json` (or newest `competex_backup_*.manifest.json`) from `BACKUP_DIR` and emits **`competex_last_backup_success_timestamp_seconds`** & **`competex_last_backup_size_bytes`**.
  - Reads optional `TLS_PROBE_STATUS_FILE` JSON (written by `tls_probe.py --json-out`) and emits **`competex_tls_cert_expiry_days`**.
  - Surfaces non-secret `secrets`, `backups`, and `tls` blocks on `/api/v1/health/details`.
- **Live Verified (`p13_prod_verify.py`):**
  - Unauthenticated `GET /api/v1/metrics` -> HTTP **`401`**.
  - Authenticated `GET /api/v1/metrics` -> HTTP **`200`**, **`competex_last_backup_success_timestamp_seconds` present**.
  - `sentry-sdk 2.78.0` installed inside `competex-backend:p13-prod` (`send_default_pii=False`, `scrub_sentry_event`).

## 2. Prometheus Alert Rules (15 Total — [alerts.yml](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/infrastructure/monitoring/alerts.yml))
All 11 Phase 11–12 rules plus **4 new Phase 13 rules**:
1. `CompeteXApplicationDown` (critical — API target down > 1m)
2. `CompeteXDbPoolExhaustion` (warning — checked-out / pool_size > 85% for 3m)
3. `CompeteXCertificateExpiringSoon` (warning — TLS cert expiry < 30 days)
4. `CompeteXSuspiciousSsoActivity` (critical — > 5 SSO/SAML failures/replays/XXE/invalid sigs in 10m)

## 3. Grafana Dashboard (9 Panels — [grafana-dashboard.json](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/infrastructure/monitoring/grafana-dashboard.json))
Added Panel 8 (*Backup Age (hours) & TLS Cert Expiry (days)*) and Panel 9 (*SSO / CSRF / SAML Replay Security Events*).

## 4. Compose Validation & Remaining Steps
- `docker-compose -f docker-compose.monitoring.yml config -q` -> **`exit 0`**.
- **Remaining:** Deploy monitoring stack on a private subnet/VPN (never publicly unauthenticated), replace placeholder Alertmanager webhook URLs, set `SENTRY_DSN` in Secrets Manager, and trigger a synthetic test alert to verify delivery.
