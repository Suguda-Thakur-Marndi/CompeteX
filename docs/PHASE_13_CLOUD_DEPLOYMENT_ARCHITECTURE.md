# CompeteX AI — Phase 13 Cloud Deployment Architecture

**Phase:** 13 — Live Cloud Deployment & Enterprise Integration  
**Target Platform:** AWS ECS Fargate + RDS PostgreSQL 16 + ElastiCache Redis 7 + ALB TLS 1.3 + ECR + S3 KMS + Secrets Manager  
**Alembic Revision:** `20261219_0014` (`head`)  
**Verification Level:** `Implemented` / `Static validation passed` / `Local Docker verified` — **`Cloud infrastructure provisioned: NO`** (awaiting explicit authorization, AWS CLI/Terraform, and AWS credentials).

```mermaid
flowchart TB
  GH["GitHub Actions CI/CD\n(OIDC id-token: write)"] -->|"AssumeRoleWithWebIdentity"| IAM["Least-Privilege Deploy Role\n(scoped to environment)"]
  GH -->|"Push immutable sha-*"| ECR["Amazon ECR\n(KMS encrypted, scan_on_push, immutable)"]
  Users["Users & Enterprise IdPs\n(Entra ID / Google / Okta)"] -->|"HTTPS TLS 1.3 (443)"| R53["Route 53 Alias (optional)"]
  R53 --> ALB["Application Load Balancer\nHTTP 80 -> 301 HTTPS 443"]
  ALB -->|"/api/*"| API["ECS Fargate: API\n(WEB_CONCURRENCY=4 prod / 2 staging)\nRUN_MIGRATIONS_ON_STARTUP=false"]
  ALB -->|"/*"| WEB["ECS Fargate: Frontend\n(nginx-unprivileged:1.27, lazy DNS)"]
  MIG["ECS One-Off Task: Migrate\n(alembic upgrade head)"] --> RDS
  API -->|"TLS DB_SSL_MODE=require"| RDS[("RDS PostgreSQL 16\nPrivate Subnets, KMS, Multi-AZ prod")]
  API -->|"rediss:// TLS"| REDIS[("ElastiCache Redis 7\nPrivate Subnets, At-Rest + Transit Enc")]
  WORKER["ECS Fargate: Worker\n(python -m app.worker)"] --> RDS
  WORKER --> REDIS
  API -. "IAM Task Role" .-> SM["AWS Secrets Manager"]
  WORKER -. "IAM Task Role" .-> SM
  CRON["Backup Runner\n(backup_and_ship.sh)"] -->|"pg_dump -Fc + Fernet"| S3[("S3 Backup Bucket\nKMS, HTTPS-only Policy, Lifecycle")]
```

## Key Phase 13 Architectural Improvements Over Phase 12
1. **Added missing Frontend ECS Fargate service & task definition** (`aws_ecs_task_definition.frontend` / `aws_ecs_service.frontend`) attached to `aws_lb_target_group.frontend`.
2. **Fixed standalone Nginx ECS boot bug** in [nginx.conf](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/infrastructure/nginx/nginx.conf) (lazy DNS resolution via `resolver 127.0.0.11` so Frontend boots cleanly even when `backend` DNS does not exist behind an ALB).
3. **Eliminated multi-task migration races** by introducing `aws_ecs_task_definition.migrate` and `RUN_MIGRATIONS_ON_STARTUP=false` on ECS API/Worker tasks (keeping `true` default for local Compose).
4. **Added immutable, KMS-encrypted ECR repositories** (`scan_on_push = true`, retain last 20 images), **S3 remote state bootstrap + DynamoDB locking**, **GitHub Actions OIDC IAM role**, **S3 HTTPS-only bucket policy**, and **4 CloudWatch alarms**.
5. **Baked `xmlsec1 1.2.41`, `libxml2-utils`, `boto3 1.45.5`, and `sentry-sdk 2.78.0`** directly into `competex-backend:p13-prod`, with Playwright Chromium cached **before** `COPY app ./app`.
