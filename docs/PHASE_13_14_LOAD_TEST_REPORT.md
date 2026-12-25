# CompeteX AI — Phase 13 Load Test Report (`14`)

**Cloud Staging Load Test Status:** **`BLOCKED` / `NOT EXECUTED`** *(no live AWS staging ALB endpoint provisioned; local Docker figures below are **NOT** claimed as cloud staging results).*

## 1. Historical Local Docker Reference Baseline (Phase 12, `competex-backend:p12-prod`, `WEB_CONCURRENCY=4`)
| Concurrent Users | Requests | Duration | RPS | p50 (ms) | p95 (ms) | p99 (ms) | Error Rate |
|---:|---:|---:|---:|---:|---:|---:|---:|
| **10** | 60 | 0.696 s | 86.21 | 28.83 | 229.14 | 553.10 | 0.00% |
| **25** | 150 | 0.798 s | 187.93 | 75.90 | 299.73 | 385.55 | 0.00% |
| **50** | 300 | 5.042 s | 59.50 | 438.93 | 1,932.89 | 3,125.75 | 0.00% |
| **100** | 600 | 11.801 s | 50.85 | 1,116.21 | 5,448.54 | 7,536.43 | 0.00% |

## 2. Cloud Staging Load Execution Plan (Upon Provisioning)
Run `infrastructure/benchmarks/load_test.py` at `10`, `25`, `50`, and `100` concurrent users against `https://<staging-domain>/api/v1` with staging AWS Budget (`\$250/mo`), aborting immediately if 5xx `> 2%` or RDS CPU `> 85%`. Capture CloudWatch ECS CPU/memory, RDS `DatabaseConnections`, ElastiCache latency, and queue depth; add **RDS Proxy / PgBouncer** if p95 exceeds `1.5s` at 50–100 users.
