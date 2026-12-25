# CompeteX AI — Phase 13 Complete 06: AWS & Terraform Preflight

**Status:** **`BLOCKED`** (`aws`, `terraform`, `tofu`, `gh`, `trivy`, `openssl`, host `xmlsec1` all **`MISSING`**; zero AWS env vars or `~/.aws/*` credentials exist).  
**Windows Install Commands (not executed silently):**
- `winget install Amazon.AWSCLI`
- `winget install Hashicorp.Terraform`
- `winget install GitHub.cli`
**Safe Auth Procedure:** Use `aws configure sso --profile competex-staging` + `aws sso login` -> `aws sts get-caller-identity` (display Account ID, ARN, and Region only; never raw keys).  
**Architecture Reviewed:** VPC (`10.41.0.0/16` staging / `10.42.0.0/16` prod), private RDS PG16 + ElastiCache Redis 7, ALB TLS 1.3, ECS Fargate (`api`/`worker`/`frontend`/`migrate`), KMS ECR immutable repos, S3 KMS backups (`aws:SecureTransport=true`), Secrets Manager, CloudWatch logs + 4 alarms, optional Route 53 alias, GitHub OIDC role, opt-in AWS Budgets (`budgets.tf`).  
**Terraform CLI Validation (`fmt`/`init`/`validate`/`plan`):** **`BLOCKED`** pending `terraform` installation & AWS authentication.
