# CompeteX AI — Phase 11 CI/CD & Quality Gates Guide

**Scope:** Stage 6 GitHub Actions CI & deployment workflows, branch protection guidance, artifact publishing, health verification, and rollback procedures.

## 1. Workflows Implemented
1. **Continuous Integration ([ci.yml](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/.github/workflows/ci.yml))**
   - Triggers on `pull_request` and `push` to `main` and `develop`.
   - Least-privilege `permissions: contents: read` and workflow concurrency cancellation.
   - **`backend` job**: Python 3.12 with `postgres:16-alpine` & `redis:7-alpine` service containers:
     - `ruff format --check`
     - `ruff check`
     - `pip check`
     - `pip-audit --strict --progress-spinner off`
     - Reversible migration test (`alembic upgrade head && alembic downgrade 20261217_0012 && alembic upgrade head`)
     - Full `pytest -v --tb=short --junitxml=pytest-report.xml` + JUnit XML artifact upload
   - **`frontend` job**: Node.js 24:
     - `npm ci`
     - `npm run typecheck`
     - `npm run lint`
     - `npm audit --omit=dev --audit-level=high`
     - `npm test -- --run`
     - `npm run build` (`VITE_API_BASE_URL=/api/v1`) + `frontend-dist` artifact upload (14-day retention)
   - **`infrastructure` job** (depends on `backend` & `frontend`):
     - `docker compose -f docker-compose.yml config -q`
     - `docker compose -f docker-compose.prod.yml config -q` (synthetic validation secrets)
     - `docker build --target production -t competex-backend:ci -f backend/Dockerfile backend`
     - `docker build -t competex-frontend:ci -f frontend/Dockerfile.prod .`

2. **Controlled Deployment ([deploy.yml](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/.github/workflows/deploy.yml))**
   - Triggered strictly via manual `workflow_dispatch` (`target_environment`: `staging` | `production`, `image_tag`). Never auto-deploys on `push`.
   - **`deploy-staging`**: targets GitHub Environment `staging`, validates Compose spec, verifies `/api/v1/health`, `/health/database`, `/health/redis`, includes failure rollback instructions.
   - **`deploy-production`**: targets GitHub Environment `production` (**manual Required Reviewers approval gate**), verifies pre-deploy `PROD_BACKUP_ENCRYPTION_KEY` backup gate, runs readiness probe checks, prints/runs failure rollback checklist.

## 2. Recommended GitHub Branch Protection & Environment Rules
Configure in repository settings:
- Protect `main` and `develop`:
  - Require pull request with at least 1 approving review.
  - Require status checks to pass: `Backend Quality, Security & Tests`, `Frontend Typecheck, Lint, Tests & Build`, `Docker & Configuration Validation`.
  - Dismiss stale reviews on new commits; disallow force-pushes and branch deletion.
- GitHub Environment `production`:
  - Enable **Required reviewers** (principal engineer / release manager).
  - Restrict deployment branches to `main` or release tags only.
  - Populate environment secrets: `PROD_POSTGRES_PASSWORD`, `PROD_JWT_SECRET_KEY`, `PROD_CONNECTOR_KEY`, `PROD_BACKUP_ENCRYPTION_KEY`, and variable `PROD_CORS_ORIGINS`, `PRODUCTION_BASE_URL`.

## 3. Automated Validation Status
- Both workflow YAML files validated structurally in `backend/tests/test_phase11_stage6_cicd.py`.
- Note: GitHub Actions live execution and cloud target rollout are **NOT CONFIGURED** locally (no remote GitHub runner/cloud target secrets available in workspace).
