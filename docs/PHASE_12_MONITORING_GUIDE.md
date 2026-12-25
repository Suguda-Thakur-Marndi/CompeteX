# CompeteX AI — Phase 12 Cloud Monitoring & Alerting Guide

**Scope:** Stage 7 deployment-ready Prometheus + Alertmanager + Grafana stack, dashboard/datasource provisioning, new Phase 12 security/backup alert rules, and optional Sentry error-tracking integration.

## 1. Monitoring Stack (`docker-compose.monitoring.yml`)
Validated with `docker-compose -f docker-compose.monitoring.yml config -q` (`MON_COMPOSE_EXIT=0`):
- **Prometheus `v3.2.1`** (`127.0.0.1:9090`, 30d TSDB retention, `no-new-privileges`, `512M` limit)
  - Scrape config: [prometheus.yml](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/infrastructure/monitoring/prometheus.yml)
  - Alert rules: [alerts.yml](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/infrastructure/monitoring/alerts.yml)
- **Alertmanager `v0.28.1`** (`127.0.0.1:9093`, `no-new-privileges`, `256M` limit)
  - Routing config: [alertmanager.yml](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/infrastructure/monitoring/alertmanager.yml) (replace placeholder webhook URLs via mounted secret file before live paging!)
- **Grafana `11.6.0`** (`127.0.0.1:3000`, sign-up disabled, `GF_ADMIN_PASSWORD` required from env)
  - Provisioned datasource: `infrastructure/monitoring/grafana/provisioning/datasources/prometheus.yml`
  - Provisioned dashboard provider: `infrastructure/monitoring/grafana/provisioning/dashboards/competex.yml`
  - Dashboard JSON: [grafana-dashboard.json](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/infrastructure/monitoring/grafana-dashboard.json)

## 2. Alert Rules (11 Total)
All 9 Phase 11 rules plus 2 new Phase 12 rules:
- `CompeteXApiErrorSpike` (critical)
- `CompeteXHighResponseLatencyP95` (warning)
- `CompeteXDatabaseUnavailable` (critical)
- `CompeteXRedisUnavailable` (critical)
- `CompeteXMemoryExhaustionRisk` (warning)
- `CompeteXCpuSaturation` (warning)
- `CompeteXQueueBacklog` (warning)
- `CompeteXAiProviderFailures` (warning)
- `CompeteXAuthAnomalySpike` (warning)
- **`CompeteXSessionCsrfOrReuseAlert`** (critical — repeated CSRF rejections / origin mismatches)
- **`CompeteXBackupFailure`** (critical — no successful encrypted backup in > 26 hours)

## 3. Sentry Error Tracking (`backend/app/core/error_tracking.py`)
- Activated strictly when `SENTRY_DSN` is configured and `sentry-sdk` is installed (graceful no-op otherwise).
- `send_default_pii=False` and `before_send=scrub_sentry_event` strip `Authorization`, `Cookie`, `X-CSRF-Token`, `X-API-Key`, request cookies, and any token/key patterns via `redact_sensitive_text()` before leaving the process.

## 4. Verification Status
- **Implemented & Locally verified:** `docker-compose.monitoring.yml` config check (`exit 0`), YAML alert rule validation, `scrub_sentry_event` unit test (`test_phase12_stages1_2_7_8_infra.py`), live `/api/v1/metrics` & `/api/v1/health/details`.
- **Not running / Not configured locally:** Live Prometheus/Alertmanager/Grafana containers were not launched to conserve local resources, and external Alertmanager paging webhooks / `SENTRY_DSN` / `sentry-sdk` are not configured in this workspace.
