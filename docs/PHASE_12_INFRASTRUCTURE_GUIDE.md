# CompeteX AI — Phase 12 Infrastructure, TLS & Secrets Management Guide

**Scope:** Stage 1 Terraform IaC provisioning procedure + Stage 2 HTTPS/TLS 1.3 termination, cloud secrets injection, rotation procedures, and local fallback.

## 1. Terraform Layout
- [versions.tf](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/infrastructure/cloud/terraform/modules/competex_stack/versions.tf)
- [variables.tf](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/infrastructure/cloud/terraform/modules/competex_stack/variables.tf)
- [main.tf](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/infrastructure/cloud/terraform/modules/competex_stack/main.tf)
- [outputs.tf](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/infrastructure/cloud/terraform/modules/competex_stack/outputs.tf)
- Environments: `infrastructure/cloud/terraform/environments/{staging,production}/{main.tf,terraform.tfvars.example}`

### Deploying When Authorized
1. Install Terraform `>= 1.7.0` and authenticate AWS IAM role with least-privilege deploy permissions.
2. Copy `terraform.tfvars.example` to `terraform.tfvars` (gitignored) and fill in issued ACM ARN, ECR image tags, and Secrets Manager ARNs.
3. Run:
   ```bash
   terraform init -backend-config="bucket=..." -backend-config="key=competex/staging.tfstate" -backend-config="region=us-east-1"
   terraform validate
   terraform plan -out=tfplan
   terraform apply tfplan
   ```
4. Repeat for `production` strictly after staging verification and change-control sign-off.

## 2. TLS Configuration
- **Managed Cloud (AWS ALB):** Enforces `ELBSecurityPolicy-TLS13-1-2-2021-06` on port `443`; port `80` redirects `301 -> HTTPS`.
- **Self-Managed VM / Nginx:** [nginx-tls.conf](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/infrastructure/nginx/nginx-tls.conf) configures HTTP/2, TLS 1.2/1.3, modern ECDHE-GCM ciphers, `ssl_session_tickets off`, `HSTS preload`, `CSP`, `X-Frame-Options: DENY`, `server_tokens off`, and `X-Forwarded-Proto https`.
- **Application Middleware:** `HttpsRedirectMiddleware` (`ENFORCE_HTTPS_REDIRECT=true`) returns `301 https://...` on plaintext `X-Forwarded-Proto: http` requests (exempting `/health*` and `/metrics` for internal probes).

## 3. Secrets Management (`backend/app/core/secrets.py`)
- Pluggable `SecretProvider` supporting:
  - `env` (`EnvSecretProvider` — safe local development fallback)
  - `aws_secrets_manager` (`AwsSecretsManagerProvider` — TTL cached JSON bundle via `boto3` + IAM role, graceful env fallback)
  - `gcp_secret_manager` (`GcpSecretManagerProvider` — TTL cached via `google-cloud-secret-manager`)
- **Strict Production Validation (`config.py`):** Blocks startup when `ENVIRONMENT=production` if `COOKIE_SECURE=false`, `CSRF_PROTECTION_ENABLED=false`, `CORS_ORIGINS` contains `http://` / `*` / `localhost`, `JWT_SECRET_KEY` < 32 chars or placeholder, `CONNECTOR_SECRET_ENCRYPTION_KEY` missing or identical to `JWT_SECRET_KEY`, `DB_ECHO=true`, or rate limiting/security headers disabled.

## 4. Secret Rotation Runbook
1. **Database password:** Rotate via RDS managed secret (`manage_master_user_password = true`); roll ECS tasks cleanly (`force-new-deployment`).
2. **Redis AUTH token:** Rotate in ElastiCache + Secrets Manager with zero-downtime dual-token transition.
3. **`JWT_SECRET_KEY`:** Coordinate with off-peak window (revokes active JWTs) or introduce `kid` keyring before rotating in zero-downtime deployments.
4. **`CONNECTOR_SECRET_ENCRYPTION_KEY`:** Re-encrypt `connector_configurations`, `organization_sso_configs.encrypted_client_secret`, and `organization_security_policies.org_encrypted_ai_keys` using old->new Fernet key before dropping the previous key.
5. **AI provider keys (`GEMINI_API_KEY` / `OPENAI_API_KEY`):** Update in Secrets Manager, invoke provider `refresh()` / redeploy ECS tasks.

## 5. Verification Status
- **Implemented & Locally verified:** `secrets.py`, `config.py` strict rules, `nginx-tls.conf`, `HttpsRedirectMiddleware`, `test_phase12_stages1_2_7_8_infra.py`.
- **Blocked by missing external credentials or infrastructure:** Live AWS Secrets Manager, ACM certificate issuance, RDS/ElastiCache TLS endpoints, and GCP Secret Manager.
