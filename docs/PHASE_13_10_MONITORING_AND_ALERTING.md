# CompeteX AI — Phase 13 Monitoring & Alerting (`10`)

**Status:** Configurations, alert rules, dashboard panels & metric emission **VERIFIED** | Live private-subnet Prometheus/Grafana/Alertmanager & paging webhook/`SENTRY_DSN`: **`BLOCKED`** *(no AWS monitoring host or external paging destination configured)*.

## 1. Prometheus Alert Rules (15 Total — [alerts.yml](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/infrastructure/monitoring/alerts.yml))
1. `CompeteXApiErrorSpike` (critical)
2. `CompeteXHighResponseLatencyP95` (warning)
3. `CompeteXDatabaseUnavailable` (critical)
4. `CompeteXRedisUnavailable` (critical)
5. `CompeteXMemoryExhaustionRisk` (warning)
6. `CompeteXCpuSaturation` (warning)
7. `CompeteXQueueBacklog` (warning)
8. `CompeteXAiProviderFailures` (warning)
9. `CompeteXAuthAnomalySpike` (warning)
10. `CompeteXSessionCsrfOrReuseAlert` (critical)
11. `CompeteXBackupFailure` (critical)
12. `CompeteXApplicationDown` (critical)
13. `CompeteXDbPoolExhaustion` (warning)
14. `CompeteXCertificateExpiringSoon` (warning)
15. `CompeteXSuspiciousSsoActivity` (critical)

## 2. Grafana Dashboard (9 Panels — [grafana-dashboard.json](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/infrastructure/monitoring/grafana-dashboard.json))
Covers API req/s, p50/p95/p99 latency, Postgres/Redis health, DB pool utilization, queue/retry/DLQ depths, AI provider outcomes, security events, **backup age + TLS cert expiry**, and **SSO/CSRF/SAML replay events**.

## 3. Protection, Sentry & CloudWatch
- `/api/v1/metrics` requires `Authorization: Bearer <METRICS_BEARER_TOKEN>` (`401` unauth verified; prod fail-closed `403`).
- `sentry-sdk 2.78.0` installed inside `competex-backend:p13-1`; `send_default_pii=False` and `scrub_sentry_event()` strip auth headers, cookies, CSRF tokens, and key patterns.
- Terraform defines 4 CloudWatch alarms: `alb_5xx`, `api_unhealthy_hosts`, `rds_cpu_high`, `redis_cpu_high`.
- `docker-compose -f docker-compose.monitoring.yml config -q` -> **`MON_C=0`**.
