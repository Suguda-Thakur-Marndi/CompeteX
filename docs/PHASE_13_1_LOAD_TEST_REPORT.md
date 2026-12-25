# CompeteX AI — Phase 13.1 Load Test Report

**Live AWS Staging Load Test Status:** **`BLOCKED` / `NOT EXECUTED`** *(no live AWS staging endpoint provisioned; per engineering rules, no remote performance targets are claimed without live measurements).*

## 1. Local Production-Container Reference Baseline (Measured in Phase 12 — NOT Live Cloud Staging)
Measurements below are preserved verbatim from Phase 12 `p12_mw4_tiers.json` executed against **`competex-backend:p12-prod`** (`WEB_CONCURRENCY=4`) on local single-host Docker Desktop (`competex-postgres` 16.16 + `competex-redis` 7):

| Concurrent Users | Requests | Duration | RPS | p50 (ms) | p95 (ms) | p99 (ms) | Error Rate |
|---:|---:|---:|---:|---:|---:|---:|---:|
| **10** | 60 | 0.696 s | **86.21** | 28.83 | 229.14 | 553.10 | **0.00%** |
| **25** | 150 | 0.798 s | **187.93** | 75.90 | 299.73 | 385.55 | **0.00%** |
| **50** | 300 | 5.042 s | 59.50 | 438.93 | 1,932.89 | 3,125.75 | **0.00%** |
| **100** | 600 | 11.801 s | 50.85 | 1,116.21 | 5,448.54 | 7,536.43 | **0.00%** |

## 2. Planned Controlled Staging Load Test Protocol (Once Deployed)
Using `infrastructure/benchmarks/load_test.py` against `https://<staging-domain>/api/v1` with staging AWS Budget (`\$250/mo`) and autoscaling cap (`api_max_count = 3`):
1. Run tiers `10`, `25`, `50`, and `100` concurrent users.
2. Abort immediately if HTTP 5xx rate `> 2%`, RDS CPU `> 85%`, or CloudWatch `alb_5xx` alarm triggers.
3. Capture RPS, p50/p95/p99, ECS CPU/memory, RDS `DatabaseConnections`, ElastiCache latency, and worker queue depth.
4. Add **RDS Proxy / PgBouncer** if p95 latency spikes above `1.5s` at `50–100` concurrent users.
