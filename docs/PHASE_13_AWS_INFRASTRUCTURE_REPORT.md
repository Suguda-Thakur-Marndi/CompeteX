# CompeteX AI — Phase 13 AWS Infrastructure Report

**Status:** `Implemented` / `Static validation passed` — **`Cloud infrastructure provisioned: NO`** (zero billable resources created; explicit authorization required before `terraform apply`).

## 1. Local Cloud Readiness Inspection (`infrastructure/cloud/aws_preflight.py`)
Directly observed output (`PREFLIGHT_EXIT=2`, `ready_for_aws_plan: false`):
- **Tools present:** `docker`, `docker-compose`, `kubectl`, `git`.
- **Tools missing on host:** `aws`, `terraform`, `tofu`, `gh`, `trivy`, `xmlsec1` (note: `xmlsec1 1.2.41` **is** installed inside `competex-backend:p13-prod`), `helm`, `gcloud`, `az`.
- **Credentials:** `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_SESSION_TOKEN`, `AWS_PROFILE`, `AWS_REGION`, `AWS_DEFAULT_REGION`, `GITHUB_TOKEN`, `SENTRY_DSN`, `COMPETEX_ENTRA_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_ID`, `OKTA_CLIENT_ID` are all unset; `~/.aws/credentials` and `~/.aws/config` do not exist.

## 2. Terraform Modules & State Locking
- **Remote State Bootstrap:** [bootstrap/main.tf](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/infrastructure/cloud/terraform/bootstrap/main.tf) — KMS-encrypted, versioned, public-access-blocked S3 bucket (`prevent_destroy = true`, `aws:SecureTransport=false` deny policy) + DynamoDB `LockID` table with PITR.
- **Core Stack Module:** [modules/competex_stack/main.tf](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/infrastructure/cloud/terraform/modules/competex_stack/main.tf) + [variables.tf](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/infrastructure/cloud/terraform/modules/competex_stack/variables.tf) + [outputs.tf](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/infrastructure/cloud/terraform/modules/competex_stack/outputs.tf)
  - Isolated VPC (`10.41.0.0/16` staging, `10.42.0.0/16` production), 2 public + 2 private subnets, NAT gateway, least-privilege security groups (RDS/Redis reachable strictly from ECS tasks).
  - Immutable KMS-encrypted ECR repositories (`backend`, `frontend`) with `scan_on_push = true` & lifecycle policy (retain 20 images).
  - RDS PostgreSQL 16 (`storage_encrypted = true`, `manage_master_user_password = true`, `publicly_accessible = false`, Multi-AZ + deletion protection ON in production).
  - ElastiCache Redis 7 (`at_rest_encryption_enabled = true`, `transit_encryption_enabled = true`, auto-failover in production).
  - ECS Fargate: `api`, `worker`, **`frontend`** (new Phase 13 addition), and **`migrate`** one-off task (new Phase 13 addition), circuit-breaker rollback, CPU target-tracking autoscaling on `api`.
  - Optional Route 53 alias record (`aws_route53_record.app`) gated by `var.route53_zone_id`.
  - S3 backup bucket enforcing `aws:SecureTransport=true` via bucket policy + KMS key rotation.
  - 4 CloudWatch metric alarms: `alb_5xx`, `api_unhealthy_hosts`, `rds_cpu_high`, `redis_cpu_high`.
- **GitHub Actions OIDC IAM:** [github_oidc.tf](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/infrastructure/cloud/terraform/modules/competex_stack/github_oidc.tf) — `sts:AssumeRoleWithWebIdentity` scoped to `repo:<owner/repo>:environment:<staging|production>`, ECR push/pull, cluster-scoped ECS deploy/run-task, `iam:PassRole` restricted to `ecs-tasks.amazonaws.com`, and CloudWatch log reads.

## 3. Indicative Monthly Cost Estimates (`us-east-1` On-Demand)
*Verify exact pricing in AWS Pricing Calculator before authorizing provisioning (excludes LLM API usage & Route 53 hosted zone fees).*

| Component | Staging (`USD/mo`) | Production (`USD/mo`) |
|---|---:|---:|
| NAT Gateway & Data | \$38.00 | \$48.00 |
| Application Load Balancer | \$22.00 | \$28.00 |
| ECS Fargate API | \$36.00 (`1× 1vCPU/2GB`) | \$144.00 (`2× 2vCPU/4GB`) |
| ECS Fargate Worker | \$36.00 (`1× 1vCPU/2GB`) | \$144.00 (`2× 2vCPU/4GB`) |
| ECS Fargate Frontend | \$9.00 (`1× 0.25vCPU/0.5GB`) | \$18.00 (`2× 0.25vCPU/0.5GB`) |
| RDS PostgreSQL 16 | \$32.00 (`db.t4g.small`, single-AZ) | \$395.00 (`db.r6g.large`, Multi-AZ) |
| ElastiCache Redis 7 | \$13.00 (`cache.t4g.micro`, 1 node) | \$270.00 (`cache.r6g.large`, 2 nodes) |
| S3 / KMS / ECR / CloudWatch | \$12.00 | \$35.00 |
| **Total Indicative Monthly** | **\$198.00** | **\$1,082.00** |

## 4. Exact Prerequisites to Provision Staging
1. Install `aws` CLI v2 and `terraform >= 1.7.0` on an authorized operator workstation or runner.
2. Authenticate IAM role/SSO session and verify `python infrastructure/cloud/aws_preflight.py` exits `0`.
3. Provision `bootstrap/main.tf` once to create the encrypted Terraform state S3 bucket & DynamoDB lock table.
4. Issue ACM certificate for your real staging domain (via DNS validation), populate Secrets Manager JSON bundle (`JWT_SECRET_KEY`, `CONNECTOR_SECRET_ENCRYPTION_KEY`, `DATABASE_URL`, `REDIS_URL`, `METRICS_BEARER_TOKEN`, `BACKUP_ENCRYPTION_KEY`), and run `terraform init/validate/plan` in `environments/staging/`.
5. Approve cost & plan before executing `terraform apply`.
