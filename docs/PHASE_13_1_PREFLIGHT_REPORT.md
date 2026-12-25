# CompeteX AI — Phase 13.1 Preflight Report

**Generated:** `2026-12-19`  
**Repository:** `C:\Users\sugud\OneDrive\Documents\CompeteX` (`main`)  
**Alembic Head:** `20261219_0014`  
**Machine-Readable Report:** [phase13_1_preflight.json](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/infrastructure/cloud/phase13_1_preflight.json)

## 1. Prerequisite Summary (`READY: 8 | MISSING: 12 | INVALID: 0 | BLOCKED: 4`)

| Prerequisite | Status | Observed Detail |
|---|---|---|
| Docker Engine | **READY** | `29.9.3` |
| Docker Compose | **READY** | `v5.7.1` |
| Backend Python venv | **READY** | `3.12.10` *(note: host default `python` is `3.15.2` — always invoke `backend\.venv\Scripts\python.exe`)* |
| Node.js / npm | **READY** | `v24.22.3` / `11.19.1` |
| Git | **READY** | `main` tracking `origin` |
| Dev Compose Stack | **READY** | `competex-postgres`, `competex-redis`, `competex-backend`, `competex-frontend` all `Up (healthy)` |
| Backend Prod Image | **READY** | `competex-backend:p13-1` (`uid=1001`, `xmlsec1 1.2.41`, `boto3 1.45.5`, `sentry-sdk 2.78.0`, 49s cached rebuild) |
| Frontend Prod Image | **READY** | `competex-frontend:p13-prod` (`nginx-unprivileged 1.27`, lazy DNS, Google Fonts CSP) |
| AWS CLI v2 | **MISSING** | Not installed on `PATH` |
| Terraform >= 1.7 / OpenTofu | **MISSING** | Not installed on `PATH` *(validated in GitHub Actions `ci.yml`)* |
| Trivy / GitHub CLI (`gh`) / OpenSSL | **MISSING** | Not installed on Windows host |
| Host `xmlsec1` | **MISSING** | Absent on Windows host; **installed & verified (`1.2.41`) inside backend Docker image** |
| AWS IAM/STS Credentials & Region | **MISSING** | `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_SESSION_TOKEN`, `AWS_PROFILE`, `AWS_REGION`, `AWS_DEFAULT_REGION` unset; `~/.aws/` absent |
| Staging Domain & Route 53 | **MISSING** | `STAGING_DOMAIN` / `TF_VAR_domain_name` unset |
| ACM Certificate ARN | **MISSING** | `ACM_CERTIFICATE_ARN` / `TF_VAR_acm_certificate_arn` unset |
| Secrets Manager ARN | **MISSING** | `TF_VAR_secrets_arn` unset |
| Live IdP Tenant Credentials | **MISSING** | `COMPETEX_ENTRA_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_ID`, `OKTA_CLIENT_ID` unset |
| Sentry DSN & Alerting Webhook | **MISSING** | `SENTRY_DSN` unset; Alertmanager webhooks remain placeholders |
| GitHub Environment OIDC Vars | **BLOCKED** | No `GITHUB_TOKEN` / `gh` CLI or AWS IAM role ARNs |
| Explicit Spend Authorization | **BLOCKED** | Required prior to ~\$198/mo staging provisioning |
| Live Staging `terraform apply` | **BLOCKED** | Pending cloud CLIs, credentials, domain/ACM, secrets, and spend approval |
| Live HTTPS Staging E2E / Load Test | **BLOCKED** | Pending deployed staging HTTPS endpoint |

No guessed credentials or unauthorized installs were attempted.
