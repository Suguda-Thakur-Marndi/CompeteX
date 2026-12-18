# CompeteX AI — Phase 11 Performance & High-Concurrency Report

**Scope:** Stage 3 profiling, indexing, pooling, SQL optimization, frontend bundle splitting, and **real live load & soak testing** against running Docker services (`competex-backend`, `competex-postgres`, `competex-redis`).  
**Note:** All metrics below were directly measured in this session via `infrastructure/benchmarks/load_test.py`, PostgreSQL `EXPLAIN ANALYZE`, Redis `INFO stats`, and `docker stats --no-stream`. No numbers are extrapolated or fabricated.

## 1. Benchmark Environment
- **Target:** `http://127.0.0.1:8000/api/v1` (single-worker dev `competex-backend` running uvicorn `--reload` — conservative lower bound relative to production multi-worker `WEB_CONCURRENCY=2..4` without reload polling).
- **Endpoint mix (round-robin):**
  - `GET /health`
  - `GET /health/database`
  - `GET /autonomous-research/dashboard?organization_id={org_id}`
  - `GET /autonomous-research/projects?organization_id={org_id}&limit=20&offset=0`
  - `GET /autonomous-research/executions?organization_id={org_id}&limit=20&offset=0`
- **Database:** PostgreSQL 16.16 at revision `20261219_0013` with 5 composite Phase 11 indexes.
- **Redis:** Redis 7 Alpine (`appendonly=yes`, `maxmemory-policy=noeviction`).

## 2. Multi-Tier Concurrency Load Results

| Concurrent Users | Req / User | Total Requests | Duration (s) | Throughput (RPS) | p50 (ms) | p95 (ms) | p99 (ms) | Mean (ms) | Max (ms) | Errors | Error Rate |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **10** | 6 | 60 | 0.753 | **79.63** | 80.95 | 313.47 | 445.34 | 115.49 | 445.34 | 0 | **0.00%** |
| **25** | 6 | 150 | 1.635 | **91.73** | 217.98 | 654.12 | 808.93 | 250.07 | 877.47 | 0 | **0.00%** |
| **50** | 6 | 300 | 3.865 | **77.63** | 558.60 | 1,491.95 | 1,708.64 | 583.05 | 1,988.99 | 0 | **0.00%** |
| **100** | 6 | 600 | 7.469 | **80.33** | 907.97 | 3,244.51 | 4,031.50 | 1,130.19 | 4,592.51 | 0 | **0.00%** |

All `1,110` tiered requests returned HTTP `200` with **`0` errors**.

## 3. Sustained Soak Test (25 Concurrent Users × 20 Requests = 500 Requests)

| Run | Context | Duration (s) | RPS | p50 (ms) | p95 (ms) | p99 (ms) | Max (ms) | Errors | Notes |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| Run 1 (interrupted) | Concurrent edit to `database/session.py` triggered uvicorn `--reload` mid-run | 23.913 | 20.91 | 210.50 | 592.50 | 20,206.87 | 20,383.74 | 2 (`RemoteProtocolError`, 0.40%) | Disclosed for transparency; caused solely by dev auto-reload restart |
| **Run 2 (clean uninterrupted)** | No edits during test; steady state | **4.164** | **120.09** | **201.44** | **417.42** | **527.50** | **591.10** | **0 (0.00%)** | `500/500 HTTP 200` |

Server-side telemetry snapshot (`/api/v1/health/details`) post-soak:
- `total_requests`: `874`, `errors_4xx`: `0`, `errors_5xx`: `0` (`0.00%`)
- Server `p50_ms`: `180.53 ms`, `p95_ms`: `380.30 ms`, `p99_ms`: `507.60 ms`

## 4. Infrastructure Resource Utilization (`docker stats --no-stream`)

| Container | Baseline Idle CPU / Mem | Post-Load CPU / Mem | Limit (% Used) |
|---|---|---|---|
| `competex-backend` | 104.95%* / 111.3 MiB | 3.69% / 254.2 MiB | 7.61 GiB (3.26%) |
| `competex-frontend` | 25.28% / 186.5 MiB | 17.49% / 201.3 MiB | 7.61 GiB (2.58%) |
| `competex-postgres` | 0.00% / 427.6 MiB | 3.31% / 461.2 MiB | 7.61 GiB (5.92%) |
| `competex-redis` | 0.55% / 9.04 MiB | 0.44% / 9.09 MiB | 7.61 GiB (0.12%) |

*\*Baseline spike occurred during uvicorn `--reload` filesystem scan on Windows bind mount right after editing Python files; production image disables `--reload`.*

### Redis Performance Telemetry (`INFO stats`)
- `total_commands_processed`: `62,150`
- `instantaneous_ops_per_sec`: `102`
- `rejected_connections`: `0`
- Live ping latency (`/api/v1/health/details`): `0.28–1.40 ms`

## 5. Database Optimizations & Query Plan Verification

### Alembic Revision `20261219_0013` Composite Indexes
1. `ix_research_exec_org_ver_created` on `research_executions (organization_id, workflow_version, created_at)`
2. `ix_agent_events_org_created` on `agent_execution_events (organization_id, created_at)`
3. `ix_research_approvals_pending_exp` on `research_approvals (status, expires_at)`
4. `ix_research_approvals_org_created` on `research_approvals (organization_id, created_at)`
5. `ix_products_org_collected` on `products (organization_id, collected_at)`

### Live `EXPLAIN ANALYZE` Highlights
- `products` by org ordered by `collected_at DESC LIMIT 20`: **`Index Scan Backward using ix_products_org_collected`**, execution time **`0.259 ms`**.
- `research_approvals` pending expiration query (`5` rows total): `Seq Scan` chosen by planner due to tiny table size, **`0.548 ms`**.
- `research_executions` by `workflow_version` (`26` rows total): `Seq Scan` + quicksort, **`0.216 ms`** (composite index triggers automatically as row volume grows).

### Application & Pool Optimizations
- `backend/app/autonomous_research/workspace.py`: Replaced full Python fetch of all `ResearchFinding.confidence_score` rows with single SQL `CASE` + `AVG` aggregate query.
- `backend/app/database/session.py`: Tuned `pool_size`, `max_overflow`, `pool_timeout`, `pool_recycle`, `pool_pre_ping=True`, asyncpg `command_timeout`, Redis `max_connections=50`, and real-time `get_db_pool_metrics()` (clamping `overflow` to `>= 0`).
- `frontend/vite.config.ts`: Production bundle split into `vendor` (`257.21 kB`, `82.43 kB` gzip), `charts` (`472.96 kB`, `132.61 kB` gzip), and `index` (`653.27 kB`, `155.67 kB` gzip).

## 6. Bottlenecks, Findings & Limitations
- At **50–100 concurrent users** on a single dev worker, throughput plateaus around `77–80 RPS` and `p95` grows from `654 ms` -> `1.49 s` -> `3.24 s`, indicating CPU/event-loop queueing under single-worker uvicorn. Production `docker-compose.prod.yml` addresses this via `WEB_CONCURRENCY=2..4`, dedicated `worker` container, and larger DB pools (`DB_POOL_SIZE=15`, `DB_MAX_OVERFLOW=30`).
- Live external LLM provider throughput/rate-limit soak testing was **NOT MEASURED** to avoid uncontrolled billing/quota spikes against Gemini/OpenAI; AI latency was verified in Phase 10 (`7.8–9.4 s` end-to-end single execution).
- **Non-blocker**: `index-*.js` chunk exceeds Vite's default `500 kB` advisory (`653 kB` minified / `155 kB` gzip); route-level `React.lazy` splitting can further shrink initial download in a future pass.
