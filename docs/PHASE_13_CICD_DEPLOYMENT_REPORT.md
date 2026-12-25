# CompeteX AI — Phase 13 CI/CD Deployment Report

**Verification Level:** `Implemented` / `Static validation passed` — **Live GitHub Actions -> AWS ECS staging run: NOT EXECUTED** (no AWS OIDC role ARN / GitHub Environment variables provisioned).

## 1. Upgrades to [ci.yml](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/.github/workflows/ci.yml)
- Added `alembic/versions/20261219_0014_phase12_enterprise_sso_sessions_governance.py` to Ruff format and Ruff lint checks.
- Added **Trivy container vulnerability scans** (`aquasecurity/trivy-action@0.28.0`, `CRITICAL,HIGH`, `ignore-unfixed: true`, `exit-code: "1"`) for both `competex-backend:ci` and `competex-frontend:ci`.
- Added **Terraform validation** (`hashicorp/setup-terraform@v3` v1.9.8): `terraform fmt -check -recursive` + `init -backend=false` + `validate` across `bootstrap`, `environments/staging`, and `environments/production`.

## 2. Upgrades to [deploy.yml](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/.github/workflows/deploy.yml)
- Switched permissions to **`id-token: write`** (GitHub Actions **OIDC** — zero static AWS access keys!).
- **Staging Pipeline (`deploy-staging`):**
  1. Verifies `AWS_STAGING_DEPLOY_ROLE_ARN` (graceful advisory skip if unconfigured).
  2. Assumes least-privilege IAM role via `aws-actions/configure-aws-credentials@v4`.
  3. Logs in to Amazon ECR (`aws-actions/amazon-ecr-login@v2`).
  4. Builds & pushes **immutable** tagged `backend` & `frontend` images.
  5. Scans pushed ECR backend image with **Trivy** (`CRITICAL,HIGH`).
  6. Executes **dedicated ECS one-off Alembic migration task** (`aws ecs run-task` -> waits stopped -> checks `exitCode == 0`).
  7. Snapshots prior `api`/`worker`/`frontend` task definition ARNs, runs rolling `update-service`, and waits `services-stable`.
  8. Executes external HTTPS/TLS probe (`infrastructure/cloud/tls_probe.py`).
  9. On failure, **automatically rolls back** `api`, `worker`, and `frontend` to the snapshotted previous task definitions.
- **Production Pipeline (`deploy-production`):**
  - Strictly protected by GitHub Environment **`production`** (Required Reviewers manual approval gate).
  - Requires `PROD_BACKUP_ENCRYPTION_KEY` secret and passing `tls_probe.py` against `STAGING_BASE_URL` before rollout.
  - Note: Production rollout step intentionally emits checklist commands rather than running unverified live ECS mutations until AWS resources and change-control approvals are bound.

## 3. Required GitHub Variables/Secrets for Live Cutover
- **Environment `staging` variables:** `AWS_STAGING_DEPLOY_ROLE_ARN`, `AWS_REGION`, `STAGING_ECS_CLUSTER`, `STAGING_ECR_BACKEND_REPO`, `STAGING_ECR_FRONTEND_REPO`, `STAGING_MIGRATE_TASK_FAMILY`, `STAGING_PRIVATE_SUBNETS`, `STAGING_ECS_SECURITY_GROUP`, `STAGING_API_SERVICE`, `STAGING_WORKER_SERVICE`, `STAGING_FRONTEND_SERVICE`, `STAGING_BASE_URL`.
- **Environment `production` variables/secrets:** `AWS_PROD_DEPLOY_ROLE_ARN`, `PRODUCTION_BASE_URL`, `PROD_BACKUP_ENCRYPTION_KEY` (plus Required Reviewers enabled in GitHub repo settings).
