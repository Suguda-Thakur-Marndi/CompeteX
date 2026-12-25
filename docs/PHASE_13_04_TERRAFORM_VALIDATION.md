# CompeteX AI — Phase 13 Terraform Validation (`04`)

**Status:** Static review & Python invariant checks **PASSED** | Live `terraform fmt`/`init`/`validate`/`plan`/`apply`: **`BLOCKED`** *(host `terraform` CLI missing; AWS credentials unset; spend unauthorized)*.

## 1. Audited Terraform Files
- [bootstrap/main.tf](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/infrastructure/cloud/terraform/bootstrap/main.tf): KMS-encrypted versioned S3 state bucket (`prevent_destroy = true`, `aws:SecureTransport=false` deny) + DynamoDB `LockID` table with PITR.
- [modules/competex_stack/main.tf](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/infrastructure/cloud/terraform/modules/competex_stack/main.tf):
  - Isolated VPC, public/private subnets, NAT gateway, strict least-privilege SGs (RDS/Redis accept traffic strictly from `ecs_app` SG).
  - Immutable KMS-encrypted ECR repositories (`scan_on_push = true`, retain 20 images).
  - `aws_iam_role_policy.ecs_execution_secrets` (Phase 13.1 fix) & `aws_iam_role_policy.ecs_secrets_and_backups`.
  - `aws_ecs_task_definition.{api,worker,frontend,migrate}` + `aws_ecs_service.{api,worker,frontend}` with circuit-breaker rollback & CPU target-tracking autoscaling on `api`.
  - `SSO_CALLBACK_BASE_URL = "https://${var.domain_name}/api/v1"` and `BACKUP_OFFSITE_REGION = var.aws_region` added to `api` (this pass).
  - `aws_s3_bucket_policy.backups_https_only` + 4 CloudWatch alarms (`alb_5xx`, `api_unhealthy_hosts`, `rds_cpu_high`, `redis_cpu_high`).
- [modules/competex_stack/github_oidc.tf](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/infrastructure/cloud/terraform/modules/competex_stack/github_oidc.tf): Environment-scoped OIDC trust policy (`sts:AssumeRoleWithWebIdentity`), zero static AWS keys.
- `environments/{staging,production}/main.tf` — remote S3 encrypted backend (`encrypt = true`).

## 2. State Recovery Procedure
Versioned S3 state bucket enables point-in-time state rollback via S3 object versions; DynamoDB `LockID` prevents concurrent applies (`terraform force-unlock <LOCK_ID>` strictly after verifying no active CI run).
