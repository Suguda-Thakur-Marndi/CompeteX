# CompeteX AI — Phase 13 Final 14: Monitoring and Alerting

**Date:** `2026-12-23`  
**Live Cloud Status:** **`BLOCKED`** *(no monitoring host, Alertmanager webhook URL, CloudWatch SNS topic ARN, or `SENTRY_DSN` configured; zero live test alerts sent or Sentry events ingested).*

## 1. Offline Configurations Verified
- `docker-compose.monitoring.yml config -q` -> **`MON_COMPOSE_EXIT=0`** (`prometheus:v3.2.1`, `alertmanager:v0.28.1`, `grafana:11.6.0`, bound to `127.0.0.1`, `no-new-privileges:true`). Added to `ci.yml` validation job.
- `infrastructure/monitoring/alerts.yml`: **`15` rules** covering API 5xx, p95 latency, DB/Redis down, memory/CPU, queue/DLQ backlog, AI failure rate, auth anomaly, CSRF spike, backup freshness (>26h), app down, DB pool exhaustion (>85%), TLS expiry (<30d), and suspicious SSO/SAML activity.
- `infrastructure/monitoring/grafana-dashboard.json`: **`9` panels**.
- `backend/app/api/v1/observability.py`: `/api/v1/metrics` bearer-token auth (required in production), real DB/Redis/pool/queue/DLQ/backup/TLS gauges.
- `backend/app/core/error_tracking.py`: `scrub_sentry_event()` strips auth headers, cookies, and API keys (`send_default_pii=False`).
- `infrastructure/cloud/terraform/modules/competex_stack/main.tf`: 4 CloudWatch alarms (`alb_5xx`, `api_unhealthy_hosts`, `rds_cpu_high`, `redis_cpu_high`); `alert_sns_topic_arn` now exposed in `environments/staging/main.tf`.
- **Gap Note:** `alertmanager.yml` still points to local placeholder `http://127.0.0.1:9099/alerts/*`; `SENTRY_DSN` not yet wired in ECS `api`/`worker` task definition `secrets:` block (`sentry_dsn_secret_key` exists in `variables.tf`).

## 2. Live Verification Required (After Provisioning)
- Deploy monitoring stack on private subnet with real Alertmanager secret config + SNS topic subscription.
- Trigger a controlled test alert and confirm delivery **and** recovery (`send_resolved: true`) notification without PII/secrets.
- Trigger a controlled synthetic Sentry error event and confirm ingestion with redacted headers/cookies.
- *Configured alerts are NOT reported as delivered alerts.*
