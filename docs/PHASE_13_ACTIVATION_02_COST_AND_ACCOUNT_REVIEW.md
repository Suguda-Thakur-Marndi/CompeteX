# CompeteX AI — Phase 13 Activation 02: Cost & AWS Account Review

**Status:** **`BLOCKED`** *(AWS account, region, and spend authorization not yet provided; **no billable resources created**)*  
**Detailed Estimate:** [staging_cost_estimate.md](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/infrastructure/cloud/staging_cost_estimate.md)

## 1. Cost Review Against `$250 / mo` Ceiling (`us-east-1` On-Demand Indicative)
- **Core Staging Terraform Baseline:** **`\$198.00 / mo`** (`NAT Gateway \$38`, `ALB \$22`, `API 1×1vCPU/2GB \$36`, `Worker 1×1vCPU/2GB \$36`, `Frontend 1×0.25vCPU/0.5GB \$9`, `RDS db.t4g.small 50GB \$32`, `ElastiCache cache.t4g.micro \$13`, `S3/KMS/ECR/CloudWatch \$12`).
- **Small Supporting Charges:** Route 53 Hosted Zone `\$0.50/mo`, Secrets Manager (`2` secrets) `\$0.80/mo`, Bootstrap KMS key `\$1.00/mo` -> **total `~\$200.30 / mo`** (well under `\$250/mo`).
- **Optional Add-Ons:** RDS Proxy (`~\$11–22/mo`), Private Monitoring VM (`~\$15–20/mo`), Domain registration (`~\$12–15/yr`). ACM public cert is `\$0.00`.
- **Free-Tier Check:** Zero AWS free-tier assumptions are used (estimates assume full on-demand billing).
- **Production Reference:** **`~\$1,082.00 / mo`** (Multi-AZ RDS `db.r6g.large`, 2-node Redis `cache.r6g.large`, 2× API + 2× Worker `2vCPU/4GB`).

## 2. Opt-In AWS Budgets Resource Added (Zero Hardcoded Emails)
Added [budgets.tf](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/infrastructure/cloud/terraform/modules/competex_stack/budgets.tf) and `monthly_budget_limit_usd` / `budget_alert_email` in [variables.tf](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/infrastructure/cloud/terraform/modules/competex_stack/variables.tf) & [staging/main.tf](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/infrastructure/cloud/terraform/environments/staging/main.tf):
- Ceiling: **`\$250 / mo`** (`cost_filter` tagged `format("user:Environment$%s", var.environment)`).
- Alerts: **`50%` ACTUAL (`\$125`)**, **`80%` ACTUAL (`\$200`)**, **`100%` FORECASTED (`\$250`)**.
- Gated strictly by `count = var.budget_alert_email != "" ? 1 : 0` — no notification address invented.
- **Required Before Provisioning:** Confirm AWS Account ID, Region, `budget_alert_email`, and authorize `~\$200/mo` staging spend.
