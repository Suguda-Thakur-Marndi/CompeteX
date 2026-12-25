# CompeteX AI — Phase 13 Cloud Preflight (`02`)

**Machine-Readable Report:** [phase13_preflight.json](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/infrastructure/cloud/phase13_preflight.json)  
**Overall Cloud Readiness:** **`BLOCKED`** (`PREFLIGHT_EXIT=2`)

## 1. Tool Availability & Observed Versions
| Tool | Status | Version / Note |
|---|---|---|
| Docker Engine | `READY` | `29.9.3` |
| Docker Compose | `READY` | `v5.7.1` |
| Backend Python venv | `READY` | `3.12.10` *(system default `python` is `3.15.2`)* |
| Node.js / npm | `READY` | `v24.22.3` / `11.19.1` |
| Git | `READY` | `main` tracking `origin` |
| Playwright | `READY` | `1.66.0` |
| `xmlsec1` (Docker backend) | `READY` | `1.2.41 (openssl)` |
| AWS CLI v2 | `MISSING` | Not installed on host `PATH` |
| Terraform >= 1.7 / OpenTofu | `MISSING` | Not installed on host `PATH` *(validated in CI)* |
| GitHub CLI (`gh`) / Trivy / OpenSSL / host `xmlsec1` | `MISSING` | Not installed on host `PATH` |

## 2. Cloud, DNS, Secrets, IdP & GitHub Status
- **AWS Authentication / Account / Region:** Unauthenticated (`AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_SESSION_TOKEN`, `AWS_PROFILE`, `AWS_REGION`, `AWS_DEFAULT_REGION` unset; `~/.aws/credentials` & `~/.aws/config` absent).
- **Existing Terraform State:** None (no backend configured or provisioned).
- **Domain & ACM Certificate:** Unset (`STAGING_DOMAIN`, `ACM_CERTIFICATE_ARN`, `TF_VAR_*` unset).
- **Secrets Manager / Sentry / IdP Credentials:** Unset (`SENTRY_DSN`, `COMPETEX_ENTRA_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_ID`, `OKTA_CLIENT_ID` unset).
- **GitHub Environment OIDC:** `BLOCKED` (`GITHUB_TOKEN` / `gh` absent; no AWS role ARNs issued).
- **Docker Dev Stack:** All 4 services (`competex-postgres`, `competex-redis`, `competex-backend`, `competex-frontend`) **`Up (healthy)`**.
- **Production Images:** `competex-backend:p13-1` (`2.5GB`), `competex-frontend:p13-prod` (`75.8MB` — **9.5× smaller** than dev `723MB`).
- **Indicative Monthly Spend (`us-east-1` on-demand):** Staging **`\$198.00 / mo`**, Production **`\$1,082.00 / mo`** — spend **not authorized**.
