# CompeteX AI — Phase 13 Complete 07: Cost Review & Budget Guardrails

**Actual Billing:** **`\$0.00`** (no AWS account connected; zero resources provisioned).  
**Region Basis:** `us-east-1` on-demand indicative pricing (zero free-tier assumptions).

| Item | Staging (`USD/mo`) | Production Ref (`USD/mo`) |
|---|---:|---:|
| Core Terraform Baseline (NAT, ALB, ECS API/Worker/Web, RDS, Redis, S3/KMS/ECR/CW) | \$198.00 | \$1,082.00 |
| Supporting (Route 53 `\$0.50`, Secrets Manager `\$0.80`, Bootstrap KMS `\$1.00`) | \$2.30 | \$3.00+ |
| **Total Baseline** | **~\$200.30 / mo** | **~\$1,085+ / mo** |
| Optional Add-Ons (RDS Proxy `\$11–22/mo`, private monitoring VM `\$15–20/mo`, domain `\$12–15/yr`) | variable | variable |

- **AWS Budgets (`budgets.tf`):** Staging **`\$250/mo`** (`50%` actual, `80%` actual, `100%` forecasted); Production explicitly set **`\$1,200/mo`** (fixed in this audit). Opt-in strictly via `var.budget_alert_email` — **spending alerts only, NOT a hard spending cap or automatic shutdown**. Activate `Environment` Cost Allocation Tag in Billing Console.
- **Stop Gate:** Explicitly confirm AWS Account ID, Region, `budget_alert_email`, and authorize `~\$200/mo` staging spend before any `terraform apply`.
