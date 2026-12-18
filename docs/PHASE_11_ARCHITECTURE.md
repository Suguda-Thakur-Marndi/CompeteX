# CompeteX AI — Phase 11 Production Architecture

**Phase:** 11 — Production Readiness & Enterprise Deployment (Stage 1)  
**Baseline:** Phase 10 (`ACCEPTED`, `20261217_0012`)  
**Current Alembic Revision:** `20261219_0013` (`head`)  

## 1. High-Level Production Topology

```mermaid
flowchart LR
  User["Browser / API Client"] -->|HTTPS 443| Edge["TLS Ingress / Reverse Proxy"]
  Edge --> Frontend["competex-prod-frontend\n(nginx-unprivileged:1.27, :8080)"]
  Frontend -->|"Proxy /api/*\nX-Forwarded-* & X-Request-ID"| API["competex-prod-api\n(uvicorn, non-root uid 1001, :8000)"]
  API --> PG[("PostgreSQL 16\n(Persistent Volume + Encrypted Backups)")]
  API --> Redis[("Redis 7\n(AOF + RDB Persistence)")]
  API -. "Enqueue Jobs / Executions" .-> Redis
  Worker["competex-prod-worker\n(python -m app.worker)"] --> PG
  Worker --> Redis
  Worker --> LLM["AI Providers\n(Gemini / OpenAI)"]
  Prom["Prometheus"] -->|"/api/v1/metrics\nBearer Token"| API
  Graf["Grafana"] --> Prom
```

### Separation of Concerns
- **API tier (`competex-prod-api`)**: Runs `backend/Dockerfile` (`target: production`) as unprivileged user `competex` (`uid 1001`) with `JOB_WORKER_ENABLED=false`, `AGENT_WORKER_ENABLED=false`, and `MONITORING_WORKER_ENABLED=false`. Supports horizontal scaling via `WEB_CONCURRENCY`.
- **Dedicated worker tier (`competex-prod-worker`)**: Runs `python -m app.worker` executing collection jobs, autonomous multi-agent research executions (preserving Phase 10 HITL approval gates), and monitoring schedules independently of HTTP traffic.
- **Frontend tier (`competex-prod-frontend`)**: Multi-stage Node 24 build served by `nginxinc/nginx-unprivileged:1.27-alpine` on port `8080` using `infrastructure/nginx/nginx.conf` (SPA routing, `/healthz`, gzip, immutable `/assets/`, security headers, and `/api/` reverse proxy).
- **Root `.dockerignore`**: Excludes `.git/`, `.env`, `.env.*` (except templates), `backend/`, `docs/`, `backups/`, and `frontend/node_modules/` from root-context builds (`frontend/Dockerfile.prod`).

## 2. Environment Strategy

| Environment | Template / Spec | Key Differences |
|---|---|---|
| `development` | `.env.example`, `docker-compose.yml` | Single uvicorn `--reload`, embedded workers enabled, OpenAPI `/docs` enabled, local CORS allowed. |
| `staging` | `.env.staging.example`, `docker-compose.prod.yml` | Strict `validate_runtime_configuration()`, no wildcard CORS, 32+ char JWT secret, PostgreSQL required, `production` Docker targets. |
| `production` | `.env.production.example`, `docker-compose.prod.yml` | Strictest invariants: `DB_ECHO=false`, `RATE_LIMIT_ENABLED=true`, `SECURITY_HEADERS_ENABLED=true`, distinct `CONNECTOR_SECRET_ENCRYPTION_KEY`, no `localhost` CORS, OpenAPI `/docs` & `/redoc` disabled, `/api/v1/metrics` fails closed (`403`) without `METRICS_BEARER_TOKEN`. |

## 3. Startup Configuration Validation

Implemented in `backend/app/core/config.py` (`validate_runtime_configuration`):
- Runs automatically on FastAPI startup (`lifespan` reads `app.state.settings`) and worker startup (`app.worker`) when `environment` is `staging` or `production`.
- Blocks startup (`ValueError`) on weak/placeholder `JWT_SECRET_KEY`, missing/wildcard/`localhost` `CORS_ORIGINS`, SQLite URLs, `DB_ECHO=true` in production, disabled rate limiting or security headers, missing `CONNECTOR_SECRET_ENCRYPTION_KEY`, or key reuse between JWT signing and connector encryption.
- Emits non-fatal warnings when no AI provider key is configured, SMTP configuration is partial, or `BACKUP_ENCRYPTION_KEY` is unset.

## 4. Container Hardening & Resource Limits (`docker-compose.prod.yml`)

| Service | Restart Policy | Security Options | CPU Limit | Memory Limit | Health Check |
|---|---|---|---|---|---|
| `postgres` | `unless-stopped` | `no-new-privileges:true` | `2.0` | `2G` | `pg_isready` (`10s`) |
| `redis` | `unless-stopped` | `no-new-privileges:true` | `1.0` | `512M` | `redis-cli ping` (`10s`) |
| `backend` | `unless-stopped` | `no-new-privileges:true`, non-root `competex` | `2.0` | `2G` | HTTP `GET /api/v1/health/database` (`15s`) |
| `worker` | `unless-stopped` | `no-new-privileges:true`, non-root `competex` | `2.0` | `2G` | Depends on healthy PG, Redis, API |
| `frontend` | `unless-stopped` | `no-new-privileges:true`, nginx-unprivileged | `0.5` | `256M` | `wget --spider /healthz` (`15s`) |

## 5. Key Files Added or Updated
- `backend/Dockerfile` (multi-stage `base`, `production`, `development`)
- `frontend/Dockerfile.prod` (fixed root-context copy paths for `docker-compose.prod.yml`)
- `.dockerignore` (root build context secret & artifact exclusion)
- `docker-compose.prod.yml` & `docker-compose.yml` (`target: development`)
- `infrastructure/nginx/nginx.conf` (`server_tokens off`, `client_max_body_size 10m`, security headers, `X-Request-ID` forwarding)
- `.env.staging.example`, `.env.production.example`
- `backend/app/core/config.py`, `backend/app/worker.py`, `backend/app/main.py`
- `backend/tests/test_phase11_stage1_config_and_docker.py`
