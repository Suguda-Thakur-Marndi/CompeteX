# CompeteX AI — Phase 11 Deployment Guide

**Scope:** Staging and production deployment using `docker-compose.prod.yml`, PostgreSQL 16, Redis 7, Nginx reverse proxy, and dedicated worker process.

## 1. Prerequisites
- Docker Engine & Docker Compose (`docker-compose` v5.7.1 verified locally; GitHub Actions uses `docker compose`).
- TLS termination at an ingress / load balancer / cloud proxy in front of `competex-prod-frontend:8080`.
- Secrets stored in a secret manager or CI/CD environment secrets — never commit `.env` files.

## 2. Required Production Secrets & Environment Variables

Copy `.env.production.example` (or `.env.staging.example` for staging) to your deployment secret injector and supply strong cryptographic values:

| Variable | Requirement |
|---|---|
| `POSTGRES_PASSWORD` | Strong unique database password (matches `DATABASE_URL`). |
| `JWT_SECRET_KEY` | Random secret, minimum 32 chars (64+ recommended), no placeholder markers. |
| `CONNECTOR_SECRET_ENCRYPTION_KEY` | Distinct Fernet / 32+ char key (must differ from `JWT_SECRET_KEY`). |
| `CORS_ORIGINS` | Explicit HTTPS origins only (no `*`, no `localhost`/`127.0.0.1` in production). |
| `METRICS_BEARER_TOKEN` | Required in production for `/api/v1/metrics` and `/api/v1/health/details`. |
| `BACKUP_ENCRYPTION_KEY` | Strong secret for Fernet-encrypted PostgreSQL backups. |
| `TRUSTED_PROXY_HOPS` | Set to exact reverse-proxy hop count (`1` behind a single Nginx proxy) to prevent spoofed `X-Forwarded-For` headers. |
| `GEMINI_API_KEY` / `OPENAI_API_KEY` | Optional AI provider credentials (loaded strictly from environment). |

## 3. Configuration Validation (Pre-Deploy Gate)

```bash
# Development spec
docker-compose -f docker-compose.yml config -q

# Production spec (validated exit 0 in Phase 11)
docker-compose -f docker-compose.prod.yml config -q
```

## 4. Build & Deploy Procedure

1. **Create a pre-deployment encrypted backup** (for existing databases):
   ```bash
   BACKUP_ENCRYPTION_KEY="$PROD_BACKUP_KEY" \
   DOCKER_CONTAINER=competex-prod-postgres \
     sh infrastructure/backup/backup_postgres.sh
   ```
2. **Build immutable production images**:
   ```bash
   docker build --target production -t competex-backend:${IMAGE_TAG} -f backend/Dockerfile backend
   docker build -t competex-frontend:${IMAGE_TAG} -f frontend/Dockerfile.prod .
   ```
3. **Start the production stack** (backend container automatically runs `alembic upgrade head` before starting `uvicorn`):
   ```bash
   docker-compose -f docker-compose.prod.yml --env-file .env.production up -d
   ```
4. **Verify readiness probes**:
   ```bash
   curl -fsS http://127.0.0.1:8000/api/v1/health
   curl -fsS http://127.0.0.1:8000/api/v1/health/database
   curl -fsS http://127.0.0.1:8000/api/v1/health/redis
   curl -fsS http://127.0.0.1:8080/healthz
   curl -fsS -H "Authorization: Bearer ${METRICS_BEARER_TOKEN}" http://127.0.0.1:8000/api/v1/health/details
   ```
5. **Run read-only integrity audit**:
   ```bash
   python -m app.ops.integrity_audit --check-phase10-baseline
   ```

## 5. Rollback Procedure

1. Re-deploy previous immutable backend, worker, and frontend image tags.
2. If Alembic revision `20261219_0013` must be rolled back (additive indexes only, zero data loss):
   ```bash
   alembic downgrade 20261217_0012
   ```
3. If schema or data corruption occurred during an upgrade, restore the verified pre-deploy encrypted backup using `infrastructure/backup/restore_postgres.sh` (see [PHASE_11_BACKUP_AND_RECOVERY.md](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/docs/PHASE_11_BACKUP_AND_RECOVERY.md)).
4. Re-verify `/api/v1/health`, `/health/database`, `/health/redis`, and `app.ops.integrity_audit`.

## 6. Deployment Verification Status

- `docker-compose.yml` & `docker-compose.prod.yml` syntax validation: **VERIFIED (`exit 0`)**.
- Live local Docker Compose stack (`competex-postgres`, `competex-redis`, `competex-backend`, `competex-frontend`): **Up (healthy)**.
- External cloud production deployment (ECS/GKE/Cloud Run/remote host): **NOT CONFIGURED** (no cloud target credentials present; workflow templates provided in `.github/workflows/deploy.yml`).
