# CompeteX AI — Phase 13.1 AWS Readiness & Cost Report

**Status:** **`BLOCKED`** *(no AWS account/credentials or spend authorization provided; zero resources created)*  
**Cost Estimate Detail:** [staging_cost_estimate.md](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/infrastructure/cloud/staging_cost_estimate.md)

## 1. Real IAM Defect Caught & Fixed in Phase 13.1
While auditing [main.tf](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/infrastructure/cloud/terraform/modules/competex_stack/main.tf), we discovered a **deployment-blocking IAM bug**:
- `aws_iam_role.ecs_execution` only attached `AmazonECSTaskExecutionRolePolicy`, which **does NOT grant `secretsmanager:GetSecretValue`**. Because `api`, `worker`, and `migrate` task definitions use `secrets = [{ valueFrom = "${var.secrets_arn}:..." }]`, ECS Fargate would have failed every task launch with `ResourceInitializationError: AccessDeniedException`.
- **Fix Applied:** Added least-privilege **`aws_iam_role_policy.ecs_execution_secrets`** attached strictly to `aws_iam_role.ecs_execution.id`, granting `secretsmanager:GetSecretValue` solely on `[var.secrets_arn, var.redis_auth_token_secret_arn]` and `kms:Decrypt` solely on `aws_kms_key.backups.arn`.

## 2. IAM Role & Security Posture Audit
- **`ecs_execution` role:** Managed ECR pull + CloudWatch logs + scoped `secretsmanager:GetSecretValue` + `kms:Decrypt`.
- **`ecs_task` role:** Scoped `secretsmanager:GetSecretValue` + S3 backup bucket `PutObject`/`GetObject`/`ListBucket` + backup KMS key `Encrypt`/`Decrypt`/`GenerateDataKey`.
- **`github_deploy` role ([github_oidc.tf](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/infrastructure/cloud/terraform/modules/competex_stack/github_oidc.tf)):** `sts:AssumeRoleWithWebIdentity` locked to `repo:<owner/repo>:environment:<staging|production>`, ECR push/pull on the 2 app repos only, cluster-scoped ECS deploy/run-task, `iam:PassRole` restricted to `ecs-tasks.amazonaws.com`, and CloudWatch log reads. *(Note: `ecs:DescribeTaskDefinition`/`ecs:RegisterTaskDefinition` require `Resource = "*"` per AWS IAM specification.)*
- **Network Separation:** Staging (`10.41.0.0/16`) and Production (`10.42.0.0/16`) use distinct VPCs, clusters, RDS instances, Redis groups, KMS keys, and S3 buckets. RDS & Redis sit strictly in private subnets with zero public IP exposure.
- **Cost Summary:** Staging baseline **`\$198.00 / mo`** indicative (`us-east-1` on-demand, excl. LLM APIs & Route 53); Production reference **`\$1,082.00 / mo`**. Recommended staging AWS Budget: **`\$250 / mo`** with 50%/80%/100% alerts.
