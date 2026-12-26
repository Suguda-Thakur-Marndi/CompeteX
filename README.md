# CompeteX AI

CompeteX AI is a multi-tenant global e-commerce competitive intelligence and autonomous research platform built with FastAPI, React 19, PostgreSQL 16, Redis 7, LangGraph, Playwright, Docker, and AWS Terraform IaC.

> **Current Implementation Scope — Phases 1 through 13 (Local Full-Stack `ACCEPTED` / Cloud Activation `BLOCKED` on External Prerequisites)**
> - **Phase 1 (Foundation):** Multi-tenant FastAPI + React Observatory UI, PostgreSQL 16 + Alembic schema, Argon2id/JWT auth, Redis health probes, Docker Compose.
> - **Phase 2 (Global Data Acquisition):** Modular `BaseSource` framework (`OpenFoodFactsSource` v3.6, `PermittedJsonLdSource`, `MerchantProductFeedSource`, `ShopifyPublicCatalogSource`), async HTTPX client with rate limits/retries/circuit breaker, managed Playwright Chromium collector, DataImpulse proxy manager, Redis-backed job runner, SHA-256 raw evidence storage, append-only historical price observations (`IN`, `US`, `GB`, `DE`).
> - **Phase 3 (Autonomous Multi-Agent Research):** LangGraph `StateGraph` (`planner`, `discovery`, `product`, parallel `pricing`/`reviews`, `matching`, `quality`, `market`, `persist`), durable PostgreSQL checkpointing (`AsyncPostgresSaver` / `ThreadBridgedPostgresSaver`), Redis-backed `ResearchExecutionManager`, Gemini/OpenAI providers with token/cost budgets, SSE streaming.
> - **Phase 4 (Competitive Intelligence & Analytics):** Deterministic `Decimal` pricing analytics & Historical Pricing Index (`Base = 100`), Frankfurter API v2 FX conversion with provenance & strict `unavailable` guards (zero hardcoded rates), competitor benchmarking, review sentiment/topics, product comparisons, supply-side opportunities, Data Quality/Trust Score.
> - **Phase 5 (Continuous Monitoring, Alerts & Auto-Research):** `MonitoringManager` with PostgreSQL `SKIP LOCKED` + lease coordination, FX-aware `ChangeDetectionEngine`, threshold/cooldown `AlertEngine`, In-App + SMTP `NotificationDispatcher`, loop-safe automated research triggers.
> - **Phase 6 & 6.1 (Strategic Intelligence & Executive Reports):** Deterministic competitor/pricing/positioning/customer analyzers (tri-state feature matrices, unobserved indicator exclusions), evidence-weighted recommendations, bounded AI interpreter, Markdown/HTML/JSON/ReportLab PDF exports.
> - **Phase 7 (Strategy Simulation & What-If Planning):** 7 deterministic `Decimal` scenario types, archival deletion preserving historical runs (`ON DELETE RESTRICT`), `observed_at`-pinned FX provenance, sensitivity sweeps, currency-aligned comparisons.
> - **Phase 8 (Multi-Source Connector Ecosystem):** 10 registered adapters, Fernet `SecretVault`, DNS/IP SSRF firewall, `SourceGovernanceEngine`, cross-source entity resolution (`POSSIBLE_MATCH` human triage), coverage & quality dashboards.
> - **Phase 9 (Predictive Market Intelligence & Forecasting):** Pure-Python forecasting suite (`naive`, `moving_average`, `simple_exponential_smoothing`, `holt_trend`, `seasonal_naive`, `holt_winters`, `arima_210`), cutoff-strict anti-leakage eligibility gating, rolling-origin backtesting, anomaly detection bridged to Phase 5 alerts.
> - **Phase 10 (Autonomous Decision Agents & HITL Governance):** Conditional 9-agent LangGraph topology (`phase10_v1`), 4-class epistemic taxonomy (`OBSERVED_FACT`, `CALCULATED_RESULT`, `ASSUMPTION`, `AI_INTERPRETATION`), 5 LangGraph `interrupt()` HITL approval gates (`plan_scope`, `budget_exceeded`, `scope_change`, `consequential_action`, `strategic_recommendation`), `FOR UPDATE` concurrency safety, anti-replay, expiry, Separation of Duties, immutable audit history.
> - **Phase 11 (Production Readiness & Reliability):** Strict runtime config validation, multi-stage non-root Dockerfiles, hardened Nginx, OWASP security headers, payload limits (`413`), tiered Redis rate limits (`429`), JWT `jti` revocation, composite DB indexes (`0013`), Prometheus `/api/v1/metrics` + `/api/v1/health/details`, encrypted backup/restore (`app.ops.backup_restore`), distributed leases/retries/DLQ, dedicated `app.worker`, GitHub Actions CI/CD, frontend `ErrorBoundary`/`NetworkStatusBanner`.
> - **Phase 12 (Cloud Architecture, Enterprise SSO & Session Security):** AWS Terraform module & isolated `staging`/`production` roots, Nginx TLS 1.3 config, pluggable Secrets Manager (`env`/AWS/GCP), optional PII-scrubbed Sentry, Enterprise SSO (OIDC PKCE `S256` / RSA JWKS / MFA `amr` / SAML 2.0 XML-DSig), HttpOnly cookie sessions + double-submit CSRF + refresh-token rotation/reuse detection + `logout-all`, organization security policies & immutable enterprise audit trail (`0014`), `React.lazy` code splitting, Prometheus/Alertmanager/Grafana Compose stack, off-site S3/GCS backup adapters.
> - **Phase 13 (Live Cloud Deployment & Enterprise Integration — Local Full-Stack `ACCEPTED` / Cloud `BLOCKED` on External Prerequisites):** Remote state bootstrap (S3+DynamoDB lock), GitHub OIDC deploy IAM role, immutable ECR repos + `@sha256:` digest-pinned rollout (`deploy.yml` incl. digest-pinned `migrate` task), least-privilege ElastiCache Redis 7 IAM RBAC (`aws_elasticache_user`/`user_group`, zero passwords in Terraform state, `ElastiCacheIamCredentialProvider`), opt-in `SENTRY_DSN` secret wiring & deep PII scrubbing (backend + frontend `errorTracking.ts`), conditional ALB HSTS in Nginx, `xmlsec1 1.2.41` baked into backend image, SAML XSW/StatusCode/required-claim hardening, opt-in AWS Budgets (`$250/mo` staging / `$1,200/mo` prod — alerts only, not a hard cap), `aws_preflight.py`, `tls_probe.py`. **Local `2026-12-26` verification passed: `171/171` backend pytest, `51/51` frontend Vitest, `xmlsec1 1.2.41` `10/10`, live Playwright E2E (`33/10/10` viewport routes), `12/12` API security checks, live `gemini-2.5-flash` probe, `1,110/1,110` HTTP `200` load test (`10/25/50/100` users), Docker restart recovery + `20/20` DB integrity audit, and `Terraform v1.17.3` `fmt`/`validate` across `bootstrap/`, `staging/`, and `production/`. Live AWS provisioning, ACM TLS staging, live IdP SSO, live alert delivery, cloud DR, and cloud load testing remain `BLOCKED` pending AWS STS auth, spend approval, domain/ACM cert, and an Enterprise IdP tenant.**
>
> *Architecture Note on MCP:* CompeteX AI implements agent tooling via LangGraph + a least-privilege Python `AgentToolRegistry` allowlist (`backend/app/autonomous_research/tool_registry.py`), not an MCP server.

---

## Technology Stack

- **Frontend:** React 19, TypeScript 5.9, Vite 8 (`React.lazy` code splitting), Tailwind CSS v4, Radix UI / shadcn, React Router v7, TanStack Query v5, Recharts, Vitest, ESLint.
- **Backend:** Python 3.12, FastAPI, Uvicorn, Pydantic v2, SQLAlchemy 2.0 (async `asyncpg`), Alembic (`0001`–`0014`), Redis 7, LangGraph (`StateGraph`, `AsyncPostgresSaver`), LangChain (`langchain-google-genai`, `langchain-openai`), HTTPX, Playwright Chromium, BeautifulSoup4, ReportLab, Argon2id, PyJWT, Cryptography (Fernet), `xmlsec1` (in container image), optional `boto3` & `sentry-sdk` (`[cloud]` extra).
- **Infrastructure & CI/CD:** Docker & Docker Compose (`dev`, `prod`, `monitoring`), Nginx unprivileged 1.27, Terraform (`>= 1.7.0`, AWS ECS Fargate, RDS PostgreSQL 16, ElastiCache Redis 7, ALB TLS 1.2/1.3, ECR, S3/KMS, Secrets Manager, CloudWatch, Route 53, Budgets), Prometheus/Alertmanager/Grafana, GitHub Actions (OIDC, Trivy, `pip-audit`, `npm audit`, Terraform `fmt`/`validate`).

---

## Repository Structure

```text
CompeteX/
├── backend/
│   ├── alembic/versions/         # 14 migrations: 20261214_0001 .. 20261219_0014 (head)
│   ├── app/
│   │   ├── agents/               # Phase 3 LangGraph agents, LLM providers, tools
│   │   ├── analytics/            # Phase 4 pricing, Frankfurter v2 FX, benchmarks, reviews, quality
│   │   ├── api/v1/               # Versioned FastAPI routers (auth, enterprise, observability, ...)
│   │   ├── autonomous_research/  # Phase 10 9-agent DAG, HITL interrupt gates, tool allowlist, reports
│   │   ├── collectors/           # Phase 2 BaseSource collectors, HTTPX/Playwright, rate limiter, evidence
│   │   ├── connectors/           # Phase 8 10 adapters, Fernet vault, SSRF firewall, entity resolution
│   │   ├── core/                 # Config, secrets, error tracking, security middleware, observability
│   │   ├── database/             # Async SQLAlchemy engine (TLS SSLContext), Redis client (rediss://)
│   │   ├── forecasting/          # Phase 9 7 statistical models, backtesting, anomaly detection
│   │   ├── jobs/                 # Durable queues, leases, delayed retries, DLQ, research manager
│   │   ├── models/               # SQLAlchemy ORM models (Phases 1–12)
│   │   ├── monitoring/           # Phase 5 scheduler, change detection, alerts, auto-research triggers
│   │   ├── notifications/        # In-App + configurable SMTP notification dispatcher
│   │   ├── ops/                  # Encrypted backup/restore, off-site S3/GCS shipping, 20-table integrity audit
│   │   ├── proxy/                # DataImpulse proxy provider & health service
│   │   ├── repositories/         # Async data access repositories
│   │   ├── schemas/              # Pydantic v2 contracts
│   │   ├── services/             # Auth, HttpOnly sessions, Enterprise SSO, governance, orgs/projects
│   │   ├── simulation/           # Phase 7 deterministic Decimal simulation engine
│   │   ├── strategic_intelligence/ # Phase 6 strategy analyzers, recommendations, ReportLab PDF export
│   │   └── worker.py             # Dedicated background worker entrypoint
│   ├── tests/                    # 51 pytest modules (unit, integration, security, infra, Playwright)
│   ├── Dockerfile                # Multi-stage dev/prod image (xmlsec1, Chromium, uid=1001)
│   └── pyproject.toml
├── frontend/
│   ├── Dockerfile.prod           # Multi-stage Node 24 -> nginx-unprivileged 1.27
│   └── src/                      # 35 lazy-loaded page modules, HttpOnly cookie + CSRF apiClient
├── infrastructure/
│   ├── backup/                   # PostgreSQL backup/restore scripts, S3/cron wrappers
│   ├── benchmarks/               # Controlled HTTP load test script (load_test.py)
│   ├── cloud/                    # aws_preflight.py, tls_probe.py, cost estimate, Terraform roots
│   │   └── terraform/            # bootstrap/, modules/competex_stack/, environments/{staging,production}/
│   ├── monitoring/               # Prometheus, 15 alert rules, Alertmanager, Grafana provisioning/dashboard
│   ├── nginx/                    # nginx.conf (ALB HSTS map + lazy DNS) & nginx-tls.conf (standalone TLS 1.3)
│   └── postgres/init.sql
├── .github/workflows/            # ci.yml & deploy.yml (OIDC, ECR, Trivy, migrate gate, rollback)
├── docker-compose.yml            # Local development stack
├── docker-compose.prod.yml       # Local/VM production stack validation
├── docker-compose.monitoring.yml # Prometheus + Alertmanager + Grafana stack
├── .env.example / .env.staging.example / .env.production.example
└── docs/                         # Phase 1–13 specs, runbooks, audits & final acceptance reports
```

---

## Quick Start (Local Development with Docker)

1. Copy `.env.example` to `.env` and populate strong values for `POSTGRES_PASSWORD` and `JWT_SECRET_KEY` (never commit `.env`).
2. Start the development stack:
   ```powershell
   docker compose up --build
   ```
   *(If `docker compose` plugin lookup fails in PowerShell, invoke `C:\Program Files\Docker\Docker\resources\cli-plugins\docker-compose.exe` directly.)*
3. Endpoints:
   - Frontend Observatory: `http://localhost:5173` *(use `localhost`, not `127.0.0.1`, so `SameSite=Lax` HttpOnly cookies match `VITE_API_BASE_URL=http://localhost:8000/api/v1`)*
   - FastAPI OpenAPI Docs (non-production): `http://localhost:8000/docs`
   - Health / Readiness: `/api/v1/health`, `/api/v1/health/database`, `/api/v1/health/redis`, `/api/v1/health/details`
   - Prometheus Metrics (bearer-token gated in prod): `/api/v1/metrics`

---

## Local Testing & Verification

### Backend (use Python 3.12 virtualenv)
```powershell
cd backend
.\.venv\Scripts\ruff.exe format --check app tests alembic/versions/20261217_0012_phase10_autonomous_decision_agents.py alembic/versions/20261219_0013_phase11_performance_indexes.py alembic/versions/20261219_0014_phase12_enterprise_sso_sessions_governance.py
.\.venv\Scripts\ruff.exe check app tests alembic/versions/20261217_0012_phase10_autonomous_decision_agents.py alembic/versions/20261219_0013_phase11_performance_indexes.py alembic/versions/20261219_0014_phase12_enterprise_sso_sessions_governance.py
.\.venv\Scripts\pytest.exe -q --tb=short
.\.venv\Scripts\python.exe -m app.ops.integrity_audit
```
*Note:* `backend/tests/conftest.py` automatically isolates `pytest` Redis traffic onto DB `/15` when `TEST_REDIS_URL` targets the same local Redis instance and DB `/0` as `REDIS_URL` (normalizing `localhost`, `127.0.0.1`, and `::1`), preventing a running `competex-backend` container from stealing test jobs.

### Frontend
```powershell
cd frontend
npm run typecheck
npm run lint
npm test -- --run
npm run build
npm audit --omit=dev --audit-level=high
```

### Infrastructure & Cloud Preflight (Read-Only)
```powershell
docker-compose -f docker-compose.yml config -q
docker-compose -f docker-compose.prod.yml config -q
docker-compose -f docker-compose.monitoring.yml config -q
backend\.venv\Scripts\python.exe infrastructure\cloud\aws_preflight.py
```

---

## Key Environment Variable Groups
See `.env.example`, `.env.staging.example`, and `.env.production.example` for full lists:
- **Core / Security:** `ENVIRONMENT`, `JWT_SECRET_KEY` (32+ chars in staging/prod), `CONNECTOR_SECRET_ENCRYPTION_KEY` (distinct from JWT), `COOKIE_SECURE`, `COOKIE_SAMESITE`, `CSRF_PROTECTION_ENABLED`, `ENFORCE_HTTPS_REDIRECT`, `CORS_ORIGINS`, `TRUSTED_PROXY_HOPS`.
- **Database / Redis:** `DATABASE_URL`, `DB_SSL_MODE`, `DB_SSL_CA_FILE`, `RUN_MIGRATIONS_ON_STARTUP` (`false` on multi-task ECS), `REDIS_URL` (`rediss://` in cloud), `REDIS_SSL_CA_FILE`.
- **Cloud / Secrets / Observability:** `SECRETS_PROVIDER`, `AWS_SECRETS_MANAGER_SECRET_ID`, `SSO_CALLBACK_BASE_URL` (mandatory non-localhost `https://` in staging/prod), `BACKUP_ENCRYPTION_KEY`, `BACKUP_S3_BUCKET`, `BACKUP_OFFSITE_REGION`, `METRICS_BEARER_TOKEN`, `SENTRY_DSN`, `TLS_PROBE_STATUS_FILE`.
- **AI & External Connectors (Optional):** `LLM_PROVIDER`, `GEMINI_API_KEY`, `OPENAI_API_KEY`, `OPENFOODFACTS_CONTACT_EMAIL`, `FX_PROVIDER_MODE`, `SMTP_*`, `DATAIMPULSE_*`.

---

## Key Documentation Index
- **Master Completion & Acceptance:**
  - [FINAL_SYSTEM_VERIFICATION_REPORT.md](docs/FINAL_SYSTEM_VERIFICATION_REPORT.md)
  - [FINAL_PROJECT_COMPLETION_MASTER_PLAN.md](docs/FINAL_PROJECT_COMPLETION_MASTER_PLAN.md)
  - [FINAL_PROJECT_ACCEPTANCE_MATRIX.md](docs/FINAL_PROJECT_ACCEPTANCE_MATRIX.md)
  - [FINAL_PROJECT_COMPLETION_REPORT.md](docs/FINAL_PROJECT_COMPLETION_REPORT.md)
  - [PHASE_13_FINAL_19_ACCEPTANCE.md](docs/PHASE_13_FINAL_19_ACCEPTANCE.md)
- **Operations, Deployment, Monitoring & DR:**
  - [Operations Runbook](docs/PHASE_13_17_OPERATIONS_RUNBOOK.md)
  - [Deployment & Rollback Runbook](docs/PHASE_13_18_DEPLOYMENT_RUNBOOK.md)
  - [Disaster Recovery Runbook](docs/PHASE_13_19_DISASTER_RECOVERY_RUNBOOK.md)
  - [Monitoring Guide](docs/PHASE_12_MONITORING_GUIDE.md)
  - [Enterprise SSO Guide](docs/PHASE_12_SSO_IMPLEMENTATION.md)
  - [Session Security Guide](docs/PHASE_12_SESSION_SECURITY.md)
  - [Cloud Staging Cost Estimate](infrastructure/cloud/staging_cost_estimate.md)
- **Core Architecture & APIs:**
  - [API Reference](docs/api.md) (Phases 1–6; see `PHASE_7_API.md`, `PHASE_8_API.md`, `PHASE_9_API.md`, `PHASE_10_API_REFERENCE.md`, `PHASE_10_APPROVAL_API.md`, and live `/docs` for Phases 7–12)
  - [Architecture Overview](docs/architecture.md)
  - [Phase 10 Agent Methodology & Governance](docs/PHASE_10_APPROVAL_GOVERNANCE.md)
  - [Phase 11 Security Audit](docs/PHASE_11_SECURITY_AUDIT.md)
  - [Phase 13 Final Security Audit](docs/PHASE_13_FINAL_05_SECURITY.md)
