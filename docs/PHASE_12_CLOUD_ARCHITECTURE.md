# CompeteX AI — Phase 12 Cloud Architecture

**Phase:** 12 — Cloud Staging Cutover & Enterprise SSO/Governance (Stage 1)  
**Baseline:** Phase 11 (`ACCEPTED WITH DOCUMENTED NON-BLOCKERS`, `20261219_0013`)  
**Current Alembic Revision:** `20261219_0014` (`head`)  

## 1. Selected Reference Cloud Architecture

CompeteX AI targets a **containerized AWS ECS Fargate + RDS PostgreSQL 16 + ElastiCache Redis 7 + ALB TLS 1.3 + S3 KMS Backups + Secrets Manager** topology separating staging and production environments cleanly (portable to Cloud Run / GKE / AKS / hardened VMs via `docker-compose.prod.yml`).

```mermaid
flowchart TB
  Users["Users / Enterprise IdPs"] -->|"HTTPS TLS 1.3 (443)"| ALB["Application Load Balancer\nHTTP 80 -> 301 HTTPS 443"]
  ALB -->|"/api/*"| API["ECS Fargate: API Service\n(WEB_CONCURRENCY=4 prod / 2 staging)\nAuto-scaled 2..10 tasks"]
  ALB -->|"/*"| WEB["ECS Fargate: Frontend Nginx\n(nginx-unprivileged:1.27, :8080)"]
  API --> RDS[("RDS PostgreSQL 16\nPrivate Subnet, KMS Encrypted\nMulti-AZ (prod)")]
  API --> REDIS[("ElastiCache Redis 7\nPrivate Subnet, TLS + At-Rest Enc")]
  WORKER["ECS Fargate: Dedicated Worker\n(python -m app.worker)"] --> RDS
  WORKER --> REDIS
  API -. "IAM Task Role" .-> SM["AWS Secrets Manager"]
  WORKER -. "IAM Task Role" .-> SM
  CRON["Backup Runner"] -->|"pg_dump -Fc + Fernet"| S3[("S3 Backup Bucket\nKMS Encrypted, Versioned, Lifecycle")]
```

## 2. Environment Separation

| Resource | Staging (`10.41.0.0/16`) | Production (`10.42.0.0/16`) |
|---|---|---|
| VPC / Subnets | Dedicated 2 public + 2 private subnets + NAT | Dedicated 2 public + 2 private subnets + NAT |
| RDS PostgreSQL 16 | `db.t4g.small`, single-AZ, 7-day backups | `db.r6g.large`, **Multi-AZ**, 30-day backups, **deletion protection ON** |
| ElastiCache Redis 7 | `cache.t4g.micro`, 1 node, TLS + at-rest enc | `cache.r6g.large`, **2 nodes + auto-failover**, TLS + at-rest enc |
| API Tasks | `WEB_CONCURRENCY=2`, min `1` / max `3` | `WEB_CONCURRENCY=4`, min `2` / max `10` |
| Dedicated Workers | `1` task | `2` tasks |
| Backup Retention | `14` days | `30` days |
| Deployment Rollout | Circuit breaker + automatic rollback | Circuit breaker + automatic rollback + GitHub manual reviewer gate |

## 3. Verification Classification
- **Implemented:** Full Terraform module (`infrastructure/cloud/terraform/modules/competex_stack/`), staging root, production root, `*.tfvars.example`, and security group isolation (RDS/Redis reachable strictly from ECS tasks).
- **Locally verified:** Structural brace balance, zero hardcoded secret checks, TLS 1.3 / encryption-at-rest / autoscaling / deletion-protection assertions (`tests/test_phase12_stages1_2_7_8_infra.py`).
- **Blocked by missing external credentials or infrastructure:** `terraform validate` / `plan` / `apply` (`terraform` CLI not installed locally; no AWS credentials authorized — zero paid resources provisioned).
