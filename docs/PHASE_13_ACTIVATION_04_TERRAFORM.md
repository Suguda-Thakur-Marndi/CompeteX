# CompeteX AI — Phase 13 Activation 04: Terraform Validation & Bootstrap

**Status:** **`BLOCKED`** *(host `terraform` CLI missing; AWS credentials unset; **no `terraform apply` or bootstrap apply executed**)*

## 1. Static Checks Executed
- `budgets.tf` added with unambiguous HCL `format("user:Environment$%s", var.environment)` (caught and fixed `$$` double-dollar escaping bug prior to testing!), balanced braces, and opt-in email gating (`count = 0` by default).
- All Terraform roots audited: `bootstrap/main.tf` (versioned KMS S3 state + DynamoDB `LockID` PITR + `prevent_destroy = true`), `environments/staging/main.tf` (`db_multi_az = false`, `monthly_budget_limit_usd = 250`), `environments/production/main.tf` (`db_multi_az = true`, `db_deletion_protection = true`).
- Least-privilege IAM confirmed: `ecs_execution_secrets` (Secrets Manager pull + KMS decrypt), `ecs_secrets_and_backups`, and `github_oidc.tf` (environment-scoped OIDC).

## 2. Exact Approval Sequence (When Unblocked)
1. **Bootstrap (`bootstrap/`):** Run `terraform fmt -check`, `init`, `validate`, `plan`. Bootstrap creates 1 KMS key (`\$1/mo`), 1 encrypted versioned S3 state bucket, and 1 `PAY_PER_REQUEST` DynamoDB table. Obtain explicit approval before `terraform apply` (never `-auto-approve`).
2. **Staging (`environments/staging/`):** Run `terraform init -backend-config=...`, `validate`, `plan -out=tfplan` (verify zero production references and zero unexpected deletions). Obtain explicit approval of the plan & `~\$200/mo` spend before `terraform apply tfplan`.
