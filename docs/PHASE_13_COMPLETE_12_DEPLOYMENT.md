# CompeteX AI — Phase 13 Complete 12: CI/CD & Staging Deployment

**Status:** Workflows audited & validated (`test_phase11_stage6_cicd.py`, `test_phase13_cloud_security_ops.py`, `test_phase13_1_unblock_hardening.py` PASS) | Live GitHub Actions -> AWS ECS staging deployment: **`NOT EXECUTED` (`BLOCKED`)**.  
- `ci.yml`: Ruff (incl. `0014`), `pip-audit`, migration check, `pytest`, `tsc`, `eslint`, `npm audit`, Vitest, Vite build, Docker builds, Trivy `CRITICAL,HIGH`, Terraform `fmt`/`validate`.
- `deploy.yml`: GitHub **OIDC (`id-token: write`)**, zero static AWS keys, immutable ECR tags, Trivy scan, dedicated `migrate` task gate, **`register_next()`** task-def image-URI updates, `services-stable` wait, `tls_probe.py`, auto-rollback to `PREV_*`, separate `environment: production` manual approval gate.
- No production deployment occurred.
