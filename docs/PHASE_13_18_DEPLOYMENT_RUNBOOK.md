# CompeteX AI — Phase 13 Deployment Runbook (`18`)

## 1. One-Time AWS Prerequisite Setup
1. Install `aws` CLI v2 & `terraform >= 1.7.0`, authenticate an authorized IAM role, confirm `python infrastructure/cloud/aws_preflight.py` exits `0`.
2. Explicitly authorize staging spend (~`\$198.00 / mo`; set AWS Budget alert at `\$250 / mo`).
3. Apply `infrastructure/cloud/terraform/bootstrap/main.tf` once to create the encrypted S3 remote state bucket + DynamoDB lock table.
4. Issue an ACM public TLS certificate for your real staging domain (DNS validation).
5. Create AWS Secrets Manager JSON bundle (`JWT_SECRET_KEY`, `CONNECTOR_SECRET_ENCRYPTION_KEY`, `DATABASE_URL`, `REDIS_URL`, `METRICS_BEARER_TOKEN`, `BACKUP_ENCRYPTION_KEY`, optional `GEMINI_API_KEY` / `SENTRY_DSN`) + ElastiCache Redis AUTH token secret.

## 2. Staging Provisioning & Cutover
1. Copy `environments/staging/terraform.tfvars.example` -> `terraform.tfvars` (gitignored); set real ARNs, ECR URLs, domain, `github_repository`, `route53_zone_id`.
2. Run `terraform init -backend-config=...`, `terraform validate`, `terraform plan -out=tfplan`. Review plan carefully before running `terraform apply tfplan`.
3. Configure GitHub Environment `staging` variables (`AWS_STAGING_DEPLOY_ROLE_ARN`, `AWS_REGION`, `STAGING_ECS_CLUSTER`, `STAGING_ECR_*`, `STAGING_MIGRATE_TASK_FAMILY`, `STAGING_PRIVATE_SUBNETS`, `STAGING_ECS_SECURITY_GROUP`, `STAGING_*_SERVICE`, `STAGING_BASE_URL`).
4. Trigger `.github/workflows/deploy.yml` (`target_environment=staging`, immutable `image_tag=sha-<short>`). Pipeline builds/pushes ECR, runs Trivy, executes dedicated `migrate` task, calls `register_next()`, rolls out `api`/`worker`/`frontend`, waits `services-stable`, runs `tls_probe.py`, and auto-rolls back on failure.

## 3. Production Promotion (Manual Approval Only)
Only after staging passes live E2E, live SSO, monitoring test alert, backup restore, and controlled load testing: enable GitHub Environment **`production`** Required Reviewers, bind `AWS_PROD_DEPLOY_ROLE_ARN` / `PROD_BACKUP_ENCRYPTION_KEY`, approve cost (~`\$1,082 / mo`), run `environments/production/` Terraform, and trigger `deploy.yml` (`production`).
