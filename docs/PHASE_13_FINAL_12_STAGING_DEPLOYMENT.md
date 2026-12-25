# CompeteX AI — Phase 13 Final 12: CI/CD and Staging Deployment

**Date:** `2026-12-23`  
**Live Deployment Status:** **`BLOCKED`** *(no staging cluster, ECR repos, GitHub OIDC variables, or `gh` CLI available; staging URL = None).*

## 1. Workflow Review ([ci.yml](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/.github/workflows/ci.yml) & [deploy.yml](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/.github/workflows/deploy.yml))
- **`ci.yml`:** Runs Ruff format/lint (incl. `0014`), `pip check`, `pip-audit`, reversible Alembic check (`upgrade head` -> `downgrade 20261217_0012` -> `upgrade head`), full `pytest`, frontend `typecheck`/`lint`/`npm audit`/`vitest`/`vite build`, dev/prod/**monitoring** Compose validation (**monitoring Compose added in this execution**), backend/frontend Docker builds, Trivy `CRITICAL,HIGH` scans, and `terraform fmt -check` + `validate` across `bootstrap`, `staging`, and `production`.
- **`deploy.yml`:**
  - `workflow_dispatch` only (never auto-deploys on push).
  - `permissions: id-token: write` (GitHub OIDC — zero static AWS access keys).
  - `environment: staging` / `environment: production` (configure Required Reviewers in GitHub).
  - Immutable ECR tags (`image_tag_mutability = "IMMUTABLE"`), Trivy scan (`exit-code: "1"`), dedicated one-off ECS `migrate` task gate checking container `exitCode == 0`.
  - Captures previous task definition ARNs, registers immutable revisions (`register_next()`), waits for `services-stable`, runs `tls_probe.py`, and triggers automatic rollback on failure.
- **Open Notes:**
  1. Staging image rollout pins immutable ECR tags rather than `@sha256:` image digests.
  2. `deploy-production` job contains approval/backup gates + `tls_probe.py` but its rollout command remains a placeholder `echo` (production deployment is out of scope for Phase 13).
  3. Rebuild `competex-backend` and `competex-frontend` images from current working tree before pushing to ECR so this execution's `nginx.conf` HSTS and `sso.py`/`enterprise.py`/`auth.py`/`config.py` fixes are included.
