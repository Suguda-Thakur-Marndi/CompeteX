# CompeteX AI — Phase 13 Activation 05: Secrets Configuration

**Status:** **`BLOCKED`** *(no AWS Secrets Manager entries created or populated; zero secret values printed or committed)*

## 1. Required Staging Secret Bundles (AWS Secrets Manager)
1. **`competex/staging` JSON bundle (`var.secrets_arn`):**
   - `JWT_SECRET_KEY` (32+ char CSPRNG, distinct from encryption key)
   - `CONNECTOR_SECRET_ENCRYPTION_KEY` (valid Fernet key)
   - `DATABASE_URL` (`postgresql+asyncpg://...` pointing to private RDS)
   - `REDIS_URL` (`rediss://...` pointing to private ElastiCache TLS)
   - `METRICS_BEARER_TOKEN` (CSPRNG bearer token for `/api/v1/metrics`)
   - `BACKUP_ENCRYPTION_KEY` (distinct Fernet key for encrypted dumps)
   - Optional: `GEMINI_API_KEY`, `OPENAI_API_KEY`, `SENTRY_DSN`
2. **Redis AUTH Token secret (`var.redis_auth_token_secret_arn`).**

## 2. Validated Security Invariants
- Zero plaintext secrets in Terraform, Docker images, Git, logs, or ECS `environment[]` blocks.
- `SSO_CALLBACK_BASE_URL` = `https://${var.domain_name}/api/v1` (no localhost fallback on ECS).
- `BACKUP_OFFSITE_REGION` = `var.aws_region`.
- `DB_SSL_MODE = "require"`, `COOKIE_SECURE = "true"`, `CSRF_PROTECTION_ENABLED = "true"`, `ENFORCE_HTTPS_REDIRECT = "true"`.
- Runtime secret audit wired at startup (`audit_and_load_runtime_secrets()` in `main.py`).
