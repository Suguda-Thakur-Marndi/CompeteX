# CompeteX AI — Phase 13 CI/CD & Deployment (`12`)

**Status:** Workflow hardening & YAML/structural tests **PASSED** | Remote GitHub Actions -> AWS ECS run: **`BLOCKED`** *(no AWS OIDC role ARNs or `gh`/`GITHUB_TOKEN` configured)*.

## 1. [ci.yml](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/.github/workflows/ci.yml)
- Backend: Ruff format/lint (incl. `20261219_0014`), `pip check`, `pip-audit --strict`, reversible Alembic check, `pytest`.
- Frontend: `tsc -b --noEmit`, `eslint .`, `npm audit --omit=dev --audit-level=high`, `vitest run --run`, `vite build`, dist artifact upload.
- Infrastructure: Compose validation (`PROD_C=0`, `MON_C=0`), production Docker builds, **Trivy `CRITICAL,HIGH` scans**, and **Terraform `fmt`/`validate`** across `bootstrap`, `staging`, and `production`.

## 2. [deploy.yml](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/.github/workflows/deploy.yml)
- **Zero static AWS keys:** uses GitHub **OIDC (`id-token: write`)** -> `aws-actions/configure-aws-credentials@v4`.
- **Immutable ECR rollout (`register_next()`):** Updates `.containerDefinitions[0].image = $IMG` via `jq`, registers a fresh task-definition revision, updates `api`/`worker`/`frontend`, waits `services-stable`, runs `tls_probe.py`, and rolls back to snapshotted `PREV_API`/`PREV_WORKER`/`PREV_WEB` on failure.
- **Dedicated migration gate:** Executes `aws ecs run-task` for `migrate` task family before service updates.
- **Production protection:** Separate `environment: production` requiring manual reviewer approval, `PROD_BACKUP_ENCRYPTION_KEY`, and passing staging `tls_probe.py`.
