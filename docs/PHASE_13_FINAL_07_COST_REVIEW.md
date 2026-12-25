# CompeteX AI — Phase 13 Final 07: Cost and Infrastructure Review

**Date:** `2026-12-23`  
**Status:** **Reviewed (No Billable Resources Created)**  
**Actual AWS Billing:** **`$0.00`** *(no AWS account connected; zero resources provisioned)*  
**Region Basis:** `us-east-1` on-demand indicative pricing (estimates, **not guaranteed charges**; verify in AWS Pricing Calculator before authorizing spend).

## 1. Terraform Architecture Inventory
- VPC (`10.41.0.0/16` staging; `10.42.0.0/16` production isolated), 2 public + 2 private subnets, IGW, 1 NAT Gateway + EIP
- Application Load Balancer (HTTP `80` -> `301 HTTPS 443`, TLS 1.2/1.3 policy)
- ECS Fargate: API (`1 vCPU / 2 GB`, min `1`, max `3`), Worker (`1 vCPU / 2 GB`, `1` task), Frontend Nginx (`0.25 vCPU / 0.5 GB`, `1` task), one-off `migrate` task (`0.5 vCPU / 1 GB`)
- ECR (`backend` + `frontend`, immutable tags, KMS encrypted, scan-on-push)
- RDS PostgreSQL 16.4 (`db.t4g.small`, `50 GB gp3`, single-AZ, 7d backup, private subnet, encrypted)
- ElastiCache Redis 7.1 (`cache.t4g.micro`, 1 node, TLS + at-rest encrypted, 7d snapshot)
- S3 backup bucket (KMS, versioning, public access blocked, HTTPS-only policy, 14d lifecycle) + KMS CMK
- CloudWatch Logs (30d retention staging) + 4 CloudWatch alarms
- Optional Route 53 Alias record + GitHub OIDC deploy IAM role + AWS Budgets (`$250/mo` staging, `$1,200/mo` production)

## 2. Indicative Monthly Cost Breakdown (from `aws_preflight.py` + Supporting Services)
| Resource / Service | Staging Estimate (`USD/mo`) | Production Ref (`USD/mo`) |
|---|---:|---:|
| VPC NAT Gateway + baseline data (~10 GB) | `$38.00` | `$48.00` |
| Application Load Balancer + low LCU | `$22.00` | `$28.00` |
| ECS Fargate — API | `$36.00` | `$144.00` |
| ECS Fargate — Worker | `$36.00` | `$144.00` |
| ECS Fargate — Frontend Nginx | `$9.00` | `$18.00` |
| RDS PostgreSQL 16 | `$32.00` | `$395.00` |
| ElastiCache Redis 7 | `$13.00` | `$270.00` |
| S3 + KMS + ECR + CloudWatch Logs/Alarms | `$12.00` | `$35.00` |
| **Core Terraform Estimate (`aws_preflight.py`)** | **`$198.00`** | **`$1,082.00`** |
| Route 53 Hosted Zone | `$0.50` | `$0.50` |
| AWS Secrets Manager (2 secrets) | `$0.80` | `$0.80` |
| Bootstrap KMS CMK (state encryption) | `$1.00` | *(shared)* |
| **Combined Baseline Estimate** | **`~$200.30 / mo`** | **`~$1,083.30+ / mo`** |

## 3. Variable Costs & Risks (Not Included in Baseline)
- LLM provider API usage (Gemini / OpenAI) and external SaaS/data connectors (SerpAPI, DataForSEO, review APIs).
- Outbound data transfer / NAT Gateway processed GB during load testing (`100` concurrent users) or crawling.
- Optional RDS Proxy / PgBouncer (`~$11–22/mo`), optional private monitoring VM (`~$15–20/mo`), domain registration (`~$12–15/yr`).
- **AWS Budget Caveat:** The `$250/mo` staging budget (`50%` actual, `80%` actual, `100%` forecast) is an **alerting mechanism only**, NOT a hard spending cap or automatic shutdown.
- **Cost Gate:** Combined staging baseline (`~$200.30/mo`) is below the `$250/mo` budget threshold, but **zero billable resources may be provisioned until explicit user spend authorization is received**.
