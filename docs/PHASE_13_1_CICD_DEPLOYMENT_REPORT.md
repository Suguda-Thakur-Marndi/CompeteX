# CompeteX AI — Phase 13.1 CI/CD & Staging Deployment Report

**Status:** Workflow hardening & YAML/structural tests **PASSED** | Live GitHub Actions AWS staging execution: **`BLOCKED`** *(no `AWS_STAGING_DEPLOY_ROLE_ARN`, ECR repos, ECS cluster, or `gh`/`GITHUB_TOKEN` configured)*.

## 1. Real Immutable-Tag Rollout Defect Caught & Fixed
In Phase 13's [deploy.yml](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/.github/workflows/deploy.yml), `aws ecs update-service --force-new-deployment` re-pulled the **existing** task definition image URI instead of the newly pushed **immutable** `image_tag`!
- **Phase 13.1 Fix Applied:** Added `register_next()` helper using `aws ecs describe-task-definition` + `jq` (updating `.containerDefinitions[0].image = $IMG` and stripping read-only fields) -> `aws ecs register-task-definition` -> `aws ecs update-service --task-definition "$NEW_*"` for `api`, `worker`, and `frontend`, while preserving automatic rollback to `PREV_API` / `PREV_WORKER` / `PREV_WEB`!
- Verified structurally by `test_phase13_1_unblock_hardening.py` (alongside `aws_iam_role_policy.ecs_execution_secrets`).

## 2. CI/CD Pipeline Gates
- **[ci.yml](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/.github/workflows/ci.yml):** Ruff format/lint (incl. `0014`), `pip check`, `pip-audit`, reversible Alembic migration check, `pytest`, TypeScript, ESLint, `npm audit`, Vitest, Vite build, Docker builds, **Trivy `CRITICAL,HIGH` scans**, and **Terraform `fmt`/`validate`** across `bootstrap`, `staging`, and `production`.
- **[deploy.yml](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/.github/workflows/deploy.yml):** GitHub **OIDC (`id-token: write`)**, immutable ECR push, Trivy scan, dedicated one-off ECS migration task, immutable task-def rollout, `tls_probe.py`, auto-rollback, and separate **`environment: production`** manual reviewer gate.
- **No production resources modified**; **no GitHub Actions workflow run executed remotely** (`gh` CLI / `GITHUB_TOKEN` absent).
