# CompeteX AI

CompeteX AI is an autonomous global e-commerce competitor research platform designed to help brands and retail teams organize target markets, manage multi-tenant research workspaces, acquire verified product and pricing telemetry, and surface competitive intelligence.

> **Current Scope — Phase 1 + Phase 2:**
> - **Phase 1 (Foundation):** Multi-tenant FastAPI + React Observatory UI, PostgreSQL + Alembic schema, Argon2id/JWT auth, Redis readiness probes, and Docker Compose orchestration.
> - **Phase 2 (Global Data Acquisition Infrastructure):** Modular `BaseSource` connector framework (`OpenFoodFactsSource`, `PermittedJsonLdSource`), HTTPX async collector with pooling/rate limits/retries, managed Playwright browser collector, Schema.org JSON-LD extractor, DataImpulse proxy manager & health service, FoxyProxy QA guide, Redis-backed durable collection job runner, locale-aware currency/product normalization & validation, SHA-256 external raw evidence storage, and append-only historical price observations across `IN` (`INR`), `US` (`USD`), `GB` (`GBP`), and `DE` (`EUR`).
>
> Autonomous LangGraph agents, AI review sentiment analysis, forecasting, and scheduled production notifications belong to Phase 3+.

---

## Technology Stack

### Frontend
- **Framework:** React 19, TypeScript, Vite
- **Styling & Components:** Tailwind CSS v4, shadcn/ui (Radix UI primitives), Lucide icons
- **State, Routing & Visualization:** React Router v7, TanStack Query v5, Recharts
- **Testing & Linting:** Vitest, Testing Library, ESLint, TypeScript (`tsc`)

### Backend & Data Acquisition
- **API & Runtime:** Python 3.12, FastAPI, Uvicorn, Pydantic v2 (`pydantic-settings`)
- **Database & Migrations:** PostgreSQL 16, SQLAlchemy 2.0 (async `asyncpg`), Alembic
- **Queue / Coordination:** Redis 7 (`redis.asyncio`)
- **Collection & Parsing:** HTTPX (`AsyncClient`), Playwright (`async_playwright`), BeautifulSoup4
- **Proxy Integration:** DataImpulse gateway routing (`gw.dataimpulse.com`)
- **Security:** Argon2id (`argon2-cffi`), JWT (`PyJWT`)
- **Testing & Linting:** Pytest (`pytest-asyncio`), Ruff

---

## Repository Structure

```text
CompeteX/
├── backend/
│   ├── alembic/                  # Async Alembic revisions (0001 Phase 1, 0002 Phase 2)
│   ├── app/
│   │   ├── api/v1/               # Versioned HTTP routes (/health, /auth, /organizations, /markets, /projects, /sources, /collections, /products, /proxies)
│   │   ├── collectors/
│   │   │   ├── browser/          # Playwright lifecycle & isolated context collector
│   │   │   ├── extraction/       # Schema.org JSON-LD & OpenGraph extractors
│   │   │   ├── http/             # Async HTTPX client with rate-limiting, retries & cancellation
│   │   │   ├── normalization/    # Locale-aware Decimal currency & product normalizers
│   │   │   ├── sources/          # BaseSource interface, OpenFoodFactsSource, PermittedJsonLdSource
│   │   │   ├── storage/          # SHA-256 external raw evidence storage
│   │   │   ├── validation/       # Product, Price & Evidence validators
│   │   │   ├── manager.py        # End-to-end collection pipeline orchestrator
│   │   │   └── registry.py       # Dynamic source connector registry
│   │   ├── core/                 # Settings, JSON logging, Argon2/JWT, error handlers
│   │   ├── database/             # SQLAlchemy 2.0 async engine, session, Redis client
│   │   ├── jobs/                 # Durable job manager, Redis queue, status transitions & restart recovery
│   │   ├── models/               # Phase 1 + Phase 2 ORM models
│   │   ├── proxy/                # DataImpulseProxyProvider, ProxyManager, ProxyHealthService
│   │   ├── repositories/         # Async database repositories
│   │   ├── schemas/              # Pydantic v2 contracts
│   │   └── services/             # Multi-tenant business services & RBAC checks
│   ├── tests/                    # Phase 1 + Phase 2 Pytest suite
│   ├── Dockerfile
│   └── pyproject.toml
├── frontend/
│   └── src/                      # React Observatory UI (11 routes + auth)
├── infrastructure/
│   ├── postgres/init.sql
│   └── README.md
├── docs/
│   ├── architecture/
│   │   ├── data-acquisition.md
│   │   └── collection-pipeline.md
│   ├── data/
│   │   ├── data-quality.md
│   │   ├── product-schema.md
│   │   └── source-connectors.md
│   ├── proxy/
│   │   ├── dataimpulse-setup.md
│   │   ├── foxyproxy-setup.md
│   │   └── proxy-troubleshooting.md
│   ├── api.md
│   └── architecture.md
├── docker-compose.yml
├── .env.example
└── README.md
```

---

## Prerequisites

- **Docker Desktop** (recommended for full-stack startup including PostgreSQL & Redis)
- Or for local non-Docker execution:
  - **Python 3.12+**
  - **Node.js 22+ / 24+** and **npm**
  - **PostgreSQL 16+**
  - **Redis 7+**
  - Optional (only if running `collection_method="browser"`): Playwright Chromium (`playwright install chromium`)

---

## Environment Configuration

1. Copy `.env.example` to `.env`:

```bash
# macOS / Linux
cp .env.example .env

# Windows PowerShell
Copy-Item .env.example .env
```

2. Update required secrets in `.env`:
   - `POSTGRES_PASSWORD`
   - `JWT_SECRET_KEY` (minimum 16 characters; use a strong random secret)
3. Optional DataImpulse proxy credentials (never committed to Git or exposed via APIs):
   - Set `DATAIMPULSE_ENABLED=true`, `DATAIMPULSE_USERNAME`, and `DATAIMPULSE_PASSWORD`.
   - See [DataImpulse Setup Guide](docs/proxy/dataimpulse-setup.md) and [FoxyProxy QA Guide](docs/proxy/foxyproxy-setup.md).

---

## Docker Startup Instructions

```bash
docker compose up --build
```

Services:
- Frontend Observatory: http://localhost:5173
- FastAPI OpenAPI Docs: http://localhost:8000/docs
- API Health: http://localhost:8000/api/v1/health
- Database Health: http://localhost:8000/api/v1/health/database
- Redis Health: http://localhost:8000/api/v1/health/redis

Stop containers (retaining `postgres_data`, `redis_data`, and `evidence_data` volumes):

```bash
docker compose down
```

---

## Local Installation (Without Docker)

### Backend Setup

```bash
cd backend
python -m venv .venv

# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

pip install --upgrade pip
pip install -e ".[dev]"
# Optional for Playwright browser collection:
playwright install chromium
```

### Frontend Setup

```bash
cd frontend
npm install
```

---

## Database Migration Commands

Run from `backend/` with `DATABASE_URL`, `REDIS_URL`, and `JWT_SECRET_KEY` configured:

```bash
alembic upgrade head
alembic downgrade -1
```

---

## Running Services Locally

```bash
# Terminal 1 (from backend/)
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

# Terminal 2 (from frontend/)
npm run dev
```

---

## Testing & Quality Verification

### Backend

```bash
cd backend
pytest -v
ruff check app tests
ruff format --check app tests
```

### Frontend

```bash
cd frontend
npm run typecheck
npm run lint
npm run test
npm run build
```

---

## Documentation Index

- [Phase 1 Architecture](docs/architecture.md)
- [Data Acquisition Architecture](docs/architecture/data-acquisition.md)
- [Collection Pipeline Lifecycle](docs/architecture/collection-pipeline.md)
- [API Reference](docs/api.md)
- [Product & Price Schema](docs/data/product-schema.md)
- [Source Connectors & Permissions](docs/data/source-connectors.md)
- [Data Quality, Normalization & Validation](docs/data/data-quality.md)
- [DataImpulse Proxy Setup](docs/proxy/dataimpulse-setup.md)
- [FoxyProxy Developer QA Guide](docs/proxy/foxyproxy-setup.md)
- [Proxy Troubleshooting](docs/proxy/proxy-troubleshooting.md)
