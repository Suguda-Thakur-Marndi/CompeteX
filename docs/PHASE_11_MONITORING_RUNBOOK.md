# CompeteX AI — Phase 11 Monitoring & Observability Runbook

**Scope:** Stage 4 structured JSON logging, secret redaction, correlation/trace IDs, Prometheus metrics, operational health details, Grafana dashboard, and alerting rules.

## 1. Endpoints & Scrape Security

| Endpoint | Format | Auth Behavior | Contents |
|---|---|---|---|
| `GET /api/v1/health` | JSON | Public | Lightweight liveness check (service, version, env, timestamp). |
| `GET /api/v1/health/database` | JSON | Public | Live PostgreSQL `SELECT 1` readiness & latency. |
| `GET /api/v1/health/redis` | JSON | Public | Live Redis `PING` readiness & latency. |
| `GET /api/v1/health/details` | JSON | Protected by `METRICS_BEARER_TOKEN` in production when set | DB latency + pool metrics, Redis latency/memory/AOF, queue/DLQ depths, worker running flags, AI config status (no keys), HTTP p50/p95/p99, security counts, last 10 sanitized errors. |
| `GET /api/v1/metrics` | Prometheus `0.0.4` | `METRICS_BEARER_TOKEN` (`hmac.compare_digest`); fails closed (`403`) in production if unset | Counters, latency histogram, security/AI metrics, RSS memory, DB pool, queue/DLQ gauges. |

## 2. Structured JSON Logging & Correlation Context
Implemented in `backend/app/core/logging.py` and `backend/app/main.py`:
- Every log record emits single-line JSON with `timestamp`, `level`, `logger`, `request_id`, `trace_id`, `span_id`, `message`, optional `exception`, and allow-listed structured fields (`http_method`, `http_path`, `status_code`, `duration_ms`, `event_type`, `organization_id`, `user_id`, `component`, `attempt`).
- Accepts incoming `X-Request-ID`, W3C `traceparent`, and `X-Trace-ID` headers; mints safe identifiers when omitted; echoes `X-Request-ID`, `X-Trace-ID`, and `traceparent` on every HTTP response.
- **Automatic secret redaction (`redact_sensitive_text`)**: Scrubs `Bearer` tokens, `postgresql://user:pass@`, `redis://:pass@`, `sk-*`, `AIza*`, `AQ.*`, and `password/secret/api_key/token/encryption_key` fields across logs, error ring buffer, and DLQ records.

## 3. Dashboards & Alert Rules
- Prometheus scrape config: [prometheus.yml](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/infrastructure/monitoring/prometheus.yml)
- Alert rules (all 9 categories validated YAML): [alerts.yml](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/infrastructure/monitoring/alerts.yml)
- Grafana dashboard (7 panels): [grafana-dashboard.json](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/infrastructure/monitoring/grafana-dashboard.json)

### Alert Triage Guide

| Alert Name | Severity | Trigger | First Response |
|---|---|---|---|
| `CompeteXApiErrorSpike` | critical | 5xx ratio > 2% for 3m | Inspect `/api/v1/health/details` `recent_errors`, correlate `request_id`/`trace_id` in logs, check DB/Redis status. |
| `CompeteXHighResponseLatencyP95` | warning | p95 > 1.5s for 5m | Check `competex_db_pool_checked_out`, slow query stats, and worker CPU; consider increasing `WEB_CONCURRENCY`. |
| `CompeteXDatabaseUnavailable` | critical | `competex_db_healthy == 0` for 1m | Verify `postgres` container health, disk space, connection limit, and network path. |
| `CompeteXRedisUnavailable` | critical | `competex_redis_healthy == 0` for 1m | Check `redis` container health, AOF disk usage, and memory policy (`noeviction`); API falls back safely for rate limits/revocation. |
| `CompeteXMemoryExhaustionRisk` | warning | RSS > 1.5 GiB for 5m | Inspect active agent tasks and Playwright browser instances; recycle worker cleanly if leaking. |
| `CompeteXCpuSaturation` | warning | CPU > 1.7 cores for 5m | Scale API replicas horizontally and verify background workers are separated onto `competex-prod-worker`. |
| `CompeteXQueueBacklog` | warning | Queues > 50 or DLQ > 0 for 5m | Inspect worker running flags, Redis DLQ entries (`competex:collection_jobs:dlq`, `competex:agent_research_jobs:dlq`), and upstream errors. |
| `CompeteXAiProviderFailures` | warning | AI error/timeout/429 > 10% for 3m | Check Gemini/OpenAI quotas, API key validity, and upstream service status. |
| `CompeteXAuthAnomalySpike` | warning | auth failures/lockouts/429 > 1/s for 2m | Investigate brute-force traffic; confirm `TRUSTED_PROXY_HOPS` matches ingress topology. |

## 4. Live External Stack Status
- Prometheus / Grafana / Alertmanager **containers are NOT deployed locally** (configs are validated artifacts ready for monitoring stack attachment). External error-tracking SaaS (e.g., Sentry) is **NOT CONFIGURED**; sanitized in-process ring buffer (`recent_errors`) + structured JSON stdout logs are live and verified.
