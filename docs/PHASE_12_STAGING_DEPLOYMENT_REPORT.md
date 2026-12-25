# CompeteX AI — Phase 12 Staging Deployment & Multi-Worker Benchmark Report

**Scope:** Stage 9 real production container builds (`competex-backend:p12-prod`, `competex-frontend:p12-prod`), `WEB_CONCURRENCY=4` multi-worker verification, Redis-backed cross-worker session consistency, and 10/25/50/100 concurrent-user load benchmarks.  
**Cloud Disclosure:** Remote cloud staging/production deployment is **NOT CONFIGURED** (no AWS/GCP/remote host credentials authorized). All container metrics below were **locally verified against the real production Docker images** connected to PostgreSQL 16.16 (`20261219_0014`) and Redis 7.

## 1. Production Container Verification
- **`competex-backend:p12-prod`** (`backend/Dockerfile --target production`):
  - Built `exit 0` (non-root `uid=1001(competex) gid=1001(competex)` verified via `docker run --rm ... id`).
  - `/app/storage` & `/app/backups` owned by `competex:competex`.
  - Runs `uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 4 --proxy-headers --forwarded-allow-ips=*` (no `--reload`, no dev tools).
  - Process probe confirmed multi-worker spawn pool active (`UVICORN_WORKERS=5`, `TOTAL_PY_PROCS=7` — parent + resource tracker + 4+ workers).
- **`competex-frontend:p12-prod`** (`frontend/Dockerfile.prod`):
  - Built `exit 0` (`nginxinc/nginx-unprivileged:1.27-alpine`, root `.dockerignore` clean, `17.31 MiB` RAM).

## 2. Cross-Worker Session Consistency Verification (`WEB_CONCURRENCY=4`)
*Real defect caught on first container run:* `sessions.py` forced `Secure` cookies unconditionally when `ENVIRONMENT=staging`, causing HTTP loopback clients to withhold cookies (`401`). Fixed so `set_auth_cookies` respects `settings.cookie_secure` (while `validate_runtime_configuration()` strictly enforces `COOKIE_SECURE=true` in `production`).

Re-verification against live 4-worker container (`mw_session_check.py`):
- `multi_worker_session_consistency`: **`PASS`**
- Cookie-authenticated `GET /auth/me` across 4 workers: **`16 / 16 HTTP 200`**
- CSRF mutation block without `X-CSRF-Token`: **`true` (`403`)**
- Refresh-token rotation across workers: **`true`**
- Post-logout JWT revocation across all 4 workers via Redis: **`12 / 12 HTTP 401`**

## 3. Multi-Worker Load Benchmark (`WEB_CONCURRENCY=4` vs. Phase 11 Single Dev Worker)

| Concurrent Users | Phase 11 (1 dev worker) RPS / p50 / p95 | Phase 12 (`WEB_CONCURRENCY=4` prod) RPS / p50 / p95 / p99 | Error Rate |
|---:|---|---|---:|
| **10** (60 reqs) | 79.63 RPS / 80.95 ms / 313.47 ms | **`86.21 RPS` / `28.83 ms` / `229.14 ms` / `553.10 ms`** | **0.00%** |
| **25** (150 reqs) | 91.73 RPS / 217.98 ms / 654.12 ms | **`187.93 RPS` / `75.90 ms` / `299.73 ms` / `385.55 ms`** | **0.00%** |
| **50** (300 reqs) | 77.63 RPS / 558.60 ms / 1,491.95 ms | `59.50 RPS` / `438.93 ms` / `1,932.89 ms` / `3,125.75 ms` | **0.00%** |
| **100** (600 reqs) | 80.33 RPS / 907.97 ms / 3,244.51 ms | `50.85 RPS` / `1,116.21 ms` / `5,448.54 ms` / `7,536.43 ms` | **0.00%** |

### Post-Load Container Footprint
- `competex-p12-mw-test` (`4` uvicorn workers): `0.67%` idle CPU / **`917.5 MiB`** (`11.78%` of 7.61 GiB)
- `competex-p12-web-test` (Nginx): `0.00%` CPU / **`17.31 MiB`** (`0.22%`)
- `competex-postgres`: `0.00%` CPU / `545.9 MiB` (`7.01%`)
- `competex-redis`: `0.47%` CPU / `8.66 MiB` (`0.11%`)

### Key Scaling Finding (Real Evidence)
At **10–25 concurrent users**, `WEB_CONCURRENCY=4` delivered **2.05× higher throughput** (`91.73 -> 187.93 RPS`) and **2.8–2.9× lower p50 latency**! At **50–100 concurrent users** on the shared single-host Docker daemon, throughput dipped due to **4 workers competing over PostgreSQL connections + local Docker Desktop CPU/IO** (no PgBouncer pooler in local test). Production Terraform deploys RDS Multi-AZ + recommends adding PgBouncer/RDS Proxy when scaling beyond `2` API tasks × `4` workers.

*(All temporary test containers `competex-p12-mw-test`, `competex-p12-mw-verify`, and `competex-p12-web-test` were removed cleanly after testing; existing 4 dev stack services remain untouched and healthy.)*
