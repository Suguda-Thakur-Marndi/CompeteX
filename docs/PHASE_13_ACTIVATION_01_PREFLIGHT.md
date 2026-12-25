# CompeteX AI — Phase 13 Activation 01: Preflight Report

**Timestamp:** `2026-12-19T23:46:00+05:30`  
**Repository:** `C:\Users\sugud\OneDrive\Documents\CompeteX` (`main`, `119` modified/untracked files preserved)  
**Overall Activation Status:** **`BLOCKED`**

## 1. Fresh Read-Only Tool & Environment Checks
| Check | Result | Notes |
|---|---|---|
| `aws --version` | **MISSING** | Install AWS CLI v2 (`winget install Amazon.AWSCLI`) |
| `terraform version` / `tofu` | **MISSING** | Install Terraform `>= 1.7` (`winget install Hashicorp.Terraform`) |
| `gh --version` | **MISSING** | Install GitHub CLI (`winget install GitHub.cli`) if configuring repo vars via CLI |
| `trivy` / `openssl` / host `xmlsec1` | **MISSING** | `trivy` runs in CI; `xmlsec1 1.2.41` is baked into `competex-backend:p13-1` |
| `docker` / `docker-compose` | **FOUND / DAEMON STOPPED** | Compose CLI `v5.7.1` present; Docker Desktop engine pipe unavailable after server restart (`npipe:////./pipe/dockerDesktopLinuxEngine`) |
| AWS IAM/STS credentials | **UNSET** | `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_SESSION_TOKEN`, `AWS_PROFILE`, `AWS_REGION`, `AWS_DEFAULT_REGION` unset; `~/.aws/credentials` & `~/.aws/config` absent |
| External Activation Env Vars | **UNSET** | `GITHUB_TOKEN`, `STAGING_BASE_URL`, `STAGING_DOMAIN`, `ACM_CERTIFICATE_ARN`, `SENTRY_DSN`, `COMPETEX_ENTRA_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_ID`, `OKTA_CLIENT_ID`, `TF_VAR_*`, `BUDGET_ALERT_EMAIL` all unset |

## 2. How to Configure AWS Credentials Safely (No Raw Keys in Chat)
Use **IAM Identity Center (SSO)** or an approved short-lived IAM role:
```powershell
aws configure sso --profile competex-staging
$env:AWS_PROFILE = "competex-staging"
aws sso login --profile competex-staging
aws sts get-caller-identity
```
Verify only Account ID, ARN, and Region — never print access keys or session tokens. No software was silently installed and no guessed credentials were used.
