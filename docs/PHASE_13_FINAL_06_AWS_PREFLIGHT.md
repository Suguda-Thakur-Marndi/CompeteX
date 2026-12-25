# CompeteX AI — Phase 13 Final 06: AWS Preflight

**Date:** `2026-12-23`  
**Status:** **`BLOCKED`**  
**Preflight Script:** `backend\.venv\Scripts\python.exe infrastructure\cloud\aws_preflight.py` -> **`PREFLIGHT_EXIT=2`** (`ready_for_aws_plan: false`)

## 1. CLI Tooling Availability
| Tool | Requirement | Status | Observed |
|---|---|---|---|
| `aws` | AWS CLI v2 | **MISSING** | Not found on PATH or standard install directories |
| `terraform` / `tofu` | Terraform `>= 1.7.0` | **MISSING** | Not found on PATH or standard install directories |
| `gh` | GitHub CLI (optional) | **MISSING** | Not found on PATH |
| `trivy` | Container vulnerability scanner | **MISSING** | Not found locally (enforced in GitHub Actions `ci.yml`/`deploy.yml`) |
| `docker` | Docker Engine | **READY** | `29.9.3` (Docker Desktop `4.100.1` running) |
| `docker-compose` | Compose v2+ | **READY** | Plugin exe at `C:\Program Files\Docker\Docker\resources\cli-plugins\docker-compose.exe` |
| `node` / `npm` | Frontend toolchain | **READY** | Present (`tsc`, `eslint`, `vitest`, `vite build` passed) |
| `python` (venv) | Backend Python 3.12 | **READY** | `backend\.venv\Scripts\python.exe` (host default is Python `3.15`) |
| `xmlsec1` (host) | SAML XML-DSig | **MISSING on host** | Installed and verified inside `competex-backend:p13-complete` container |

## 2. AWS Account & Credential Environment Presence (Values Never Printed)
- `AWS_ACCESS_KEY_ID`: `false`
- `AWS_SECRET_ACCESS_KEY`: `false`
- `AWS_SESSION_TOKEN`: `false`
- `AWS_PROFILE`: `false`
- `AWS_REGION`: `false`
- `AWS_DEFAULT_REGION`: `false`
- `SENTRY_DSN`: `false`
- `aws sts get-caller-identity`: **`AWS_CLI_MISSING`** (`authenticated: false`)

## 3. Exact Installation Commands (Do Not Auto-Install Silently)
```powershell
winget install --id Amazon.AWSCLI -e
winget install --id Hashicorp.Terraform -e
winget install --id GitHub.cli -e
```
After installing, authenticate with short-lived IAM Identity Center credentials (never paste raw access keys into chat):
```powershell
aws configure sso
aws sso login --profile <staging-profile>
aws sts get-caller-identity
```

## 4. Required User Confirmations Before Provisioning
1. Target AWS Account ID (staging-only, isolated from production) and Region (template basis: `us-east-1`).
2. Explicit IAM role / permission boundary check.
3. Explicit Terraform remote state bucket name (`bootstrap/` S3 + DynamoDB lock table).
4. Explicit staging spend authorization (see [PHASE_13_FINAL_07_COST_REVIEW.md](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/docs/PHASE_13_FINAL_07_COST_REVIEW.md)).
