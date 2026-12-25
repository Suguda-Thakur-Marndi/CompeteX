# CompeteX AI — Phase 13 AWS Architecture (`03`)

**Status:** `Implemented` / `Static validation passed` — **`Cloud infrastructure provisioned: NO`**  
**Region Basis:** `us-east-1` (parameterized via `var.aws_region`).  
**Cost Detail:** [staging_cost_estimate.md](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/infrastructure/cloud/staging_cost_estimate.md)

```mermaid
flowchart TB
  GH["GitHub Actions (OIDC id-token: write)"] -->|"AssumeRoleWithWebIdentity"| ROLE["gh-deploy-role"]
  GH -->|"Immutable sha-*"| ECR["ECR (KMS, Immutable, scan_on_push)"]
  U["Users / Enterprise IdPs"] -->|"HTTPS TLS 1.3 (443)"| R53["Route 53 Alias"]
  R53 --> ALB["ALB (HTTP 80 -> 301 HTTPS 443)"]
  ALB -->|"/api/*"| API["ECS Fargate API\nSSO_CALLBACK_BASE_URL=https://domain/api/v1\nDB_SSL_MODE=require\nRUN_MIGRATIONS_ON_STARTUP=false"]
  ALB -->|"/*"| WEB["ECS Fargate Frontend\nnginx-unprivileged 75.8MB"]
  MIG["ECS One-Off Task: migrate"] --> RDS
  API --> RDS[("RDS PostgreSQL 16\nPrivate, KMS, Multi-AZ prod")]
  API --> REDIS[("ElastiCache Redis 7\nPrivate, TLS + At-Rest Enc")]
  W["ECS Fargate Worker"] --> RDS
  W --> REDIS
  API -. "ecs_execution_secrets + ecs_task" .-> SM["AWS Secrets Manager"]
  BK["Backup Runner"] -->|"Fernet + KMS"| S3[("S3 Backups (HTTPS-only Policy)")]
```

## Environment Isolation
- **Staging (`10.41.0.0/16`):** Single-AZ RDS `db.t4g.small` (`7d` backups, `deletion_protection = false`), Redis `cache.t4g.micro` (`1` node), API `1..3` (`WEB_CONCURRENCY=2`), Worker `1`, Frontend `1`, `14d` S3 retention. Indicative: **`\$198.00 / mo`**.
- **Production (`10.42.0.0/16`):** Multi-AZ RDS `db.r6g.large` (`30d` backups, `deletion_protection = true`), Redis `cache.r6g.large` (`2` nodes + auto-failover), API `2..10` (`WEB_CONCURRENCY=4`), Worker `2`, Frontend `2`, `30d` S3 retention. Indicative: **`\$1,082.00 / mo`**.
