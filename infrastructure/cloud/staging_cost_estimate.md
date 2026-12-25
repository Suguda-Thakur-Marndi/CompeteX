# CompeteX AI — Staging AWS Cost Estimate, Budget Alerts & Cleanup Guide

**Region Basis:** `us-east-1` on-demand indicative pricing (verify exact rates in AWS Pricing Calculator before authorizing spend).  
**Excluded Variable Costs:** LLM provider API tokens (Gemini/OpenAI), external SerpAPI/DataForSEO/review SaaS usage, outbound internet data egress beyond baseline, and domain registration.

## 1. Monthly Recurring Staging Cost Breakdown

| AWS Resource | Selected Terraform Config (`environments/staging/main.tf`) | Indicative Monthly Cost (USD) |
|---|---|---:|
| VPC NAT Gateway (`1× AZ` + ~10 GB processed) | `aws_nat_gateway.nat` (`$0.045/hr × 730 + data`) | \$38.00 |
| Application Load Balancer (1 ALB + low LCU) | `aws_lb.main` | \$22.00 |
| ECS Fargate — API Service (`1` task, `WEB_CONCURRENCY=2`) | `1 vCPU / 2 GB` (`$0.04048/vCPU-hr + $0.004445/GB-hr`) | \$36.00 |
| ECS Fargate — Dedicated Worker (`1` task) | `1 vCPU / 2 GB` | \$36.00 |
| ECS Fargate — Frontend Nginx (`1` task) | `0.25 vCPU / 0.5 GB` | \$9.00 |
| RDS PostgreSQL 16 (`single-AZ`, 7d backups) | `db.t4g.small`, `50 GB gp3` encrypted | \$32.00 |
| ElastiCache Redis 7 (`1` node, TLS + at-rest enc) | `cache.t4g.micro` | \$13.00 |
| S3 Backup Bucket + KMS Keys (2 CMKs) + ECR + CloudWatch Logs (30d) + Alarms | `competex-staging-*` | \$12.00 |
| **Total Recurring Staging Baseline** | *(Before optional Route 53 hosted zone)* | **\$198.00 / mo** |

### Optional Add-On Recurring Costs
- **Route 53 Hosted Zone:** `\$0.50 / mo` + `\$0.40 / million` DNS queries.
- **AWS Secrets Manager (`2` secrets):** `\$0.80 / mo` (`\$0.40 / secret`).
- **RDS Proxy / PgBouncer (recommended above 25 concurrent users):** `~\$11–22 / mo` for small RDS instance.
- **One-Off ECS Migration Task:** `< \$0.05 / deploy` (`0.5 vCPU / 1 GB`, ~1–2 min runtime).
- **Private Monitoring VM (optional t3.small for Prometheus/Grafana/Alertmanager):** `~\$15–20 / mo`.
- **Production Stack Reference (`environments/production/main.tf`):** `~\$1,082.00 / mo` (Multi-AZ RDS `db.r6g.large`, 2-node Redis `cache.r6g.large`, 2× API + 2× Worker `2vCPU/4GB`, 2× Frontend).

## 2. One-Time / Setup Charges
- **Terraform Bootstrap (`S3` + `DynamoDB PAY_PER_REQUEST` + `KMS`):** `\$1.00 / mo` KMS key + pennies for state storage & lock requests.
- **Domain Registration (if new):** `~\$12–15 / yr` (Route 53 Registrar or external DNS).
- **ACM Public TLS Certificate:** **`\$0.00`** (free via DNS validation).

## 3. Recommended AWS Budgets & Cost Guardrails
1. Create a **monthly staging AWS Budget** set to **`\$250.00`**:
   - Alert at **50% actual (`\$125`)** -> email notification.
   - Alert at **80% actual (`\$200`)** -> email + Slack/SNS.
   - Alert at **100% forecasted (`\$250`)** -> stop autoscaling tests & review CloudWatch/NAT egress.
2. Enable **AWS Cost Anomaly Detection** scoped to tag `Environment=staging`.
3. Never leave idle load-test scaled tasks running (`api_max_count = 3` caps staging runaway compute).

## 4. Safe Staging Teardown & Cleanup Checklist
*(Run strictly after user authorizes destroying staging; never run against `production`!)*
1. Verify `terraform workspace show` / directory is `infrastructure/cloud/terraform/environments/staging/`.
2. Export final staging backup if data must be retained: `aws s3 sync s3://<staging-backup-bucket>/ ./final-staging-backup/`.
3. Empty versioned S3 backup & ECR repositories if Terraform reports non-empty buckets/repos.
4. Run `terraform destroy` **strictly in `environments/staging/`** (note: `db_deletion_protection = false` on staging allows clean teardown while `skip_final_snapshot = false` preserves a final RDS snapshot).
5. Retain `bootstrap/` state bucket + DynamoDB table if future deployments are planned.
6. Confirm zero orphaned NAT gateways, EIPs, ALBs, or RDS snapshots incurring surprise charges.
