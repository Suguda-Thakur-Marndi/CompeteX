# CompeteX AI — Phase 13 Database, Redis & Secrets (`06`)

**Status:** Local PostgreSQL 16 + Redis 7 + TLS helpers + secrets audit **PASSED** | Live AWS RDS / ElastiCache / Secrets Manager: **`BLOCKED`** *(no staging infrastructure provisioned)*.

## 1. PostgreSQL 16 & ElastiCache Redis 7 Cloud Readiness
- **[session.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/database/session.py) & [alembic/env.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/alembic/env.py):**
  - `normalize_asyncpg_url()` strips libpq `?sslmode=` preventing `asyncpg` startup crashes on AWS RDS.
  - `build_asyncpg_connect_args()` configures Python `ssl.SSLContext` honoring `disable|prefer|require|verify-ca|verify-full` and `DB_SSL_CA_FILE`.
  - `build_redis_connection_kwargs()` enables `ssl_cert_reqs="required"`, `ssl_ca_certs`, and `retry_on_timeout=True` for `rediss://`.
- **Separate Migration Execution:** `RUN_MIGRATIONS_ON_STARTUP=false` on ECS `api` & `worker` tasks; `aws_ecs_task_definition.migrate` runs `alembic upgrade head` once before rolling out services.
- **Connection Pooling:** `pool_pre_ping=True`, configurable `DB_POOL_SIZE`/`DB_MAX_OVERFLOW`; RDS Proxy / PgBouncer recommended above `2` API tasks × `4` workers.
- **Queue Reliability:** Redis-backed `DistributedLease`, `DelayedRetryQueue` with capped exponential backoff, and capped redacted `DeadLetterQueue` (`app/jobs/reliability.py`).

## 2. Secrets Management ([secrets.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/core/secrets.py))
- `EnvSecretProvider`, `AwsSecretsManagerProvider` (`boto3 1.45.5` installed in `competex-backend:p13-1`, tracks `version_id` without logging values), and `GcpSecretManagerProvider`.
- `audit_and_load_runtime_secrets()` invoked during `lifespan()` in `staging`/`production`, failing fast on missing required keys (`JWT_SECRET_KEY`, `DATABASE_URL`, `REDIS_URL`, `CONNECTOR_SECRET_ENCRYPTION_KEY`).
- ECS `ecs_execution_secrets` IAM policy grants `secretsmanager:GetSecretValue` strictly on the staging secret ARNs.
- `/api/v1/health/details` exposes non-secret `secrets` metadata only; zero secret leakage verified.
