# CompeteX AI — Phase 1 Architecture

## Overview

CompeteX AI Phase 1 establishes the foundational multi-tenant web application, API service, relational schema, caching/broker connectivity, and container topology.

## System Topology

```
+-----------------------+       HTTP / JSON       +------------------------+
|  React + Vite Client  | ----------------------> |   FastAPI Backend      |
|  (frontend :5173)     |   /api/v1/* + Bearer    |   (backend :8000)      |
+-----------------------+                         +-----------+------------+
                                                              |
                                         +--------------------+--------------------+
                                         |                                         |
                                         v                                         v
                           +---------------------------+             +---------------------------+
                           |   PostgreSQL 16           |             |   Redis 7                 |
                           |   (postgres :5432)        |             |   (redis :6379)           |
                           |   Users, Orgs, Markets,   |             |   Health & future cache/  |
                           |   Research Projects       |             |   queue foundation        |
                           +---------------------------+             +---------------------------+
```

## Backend Layering

- `app/core/`: Environment settings (`pydantic-settings`), structured logging, Argon2 password hashing, JWT token handling, and global error handlers.
- `app/database/`: Async SQLAlchemy 2.0 engine, session lifecycle, and declarative base.
- `app/models/`: SQLAlchemy ORM models using UUID primary keys and timezone-aware timestamps.
- `app/schemas/`: Pydantic v2 request/response contracts.
- `app/repositories/`: Focused data-access queries over `AsyncSession`.
- `app/services/`: Business logic and authorization checks (registration transaction, membership validation, health probes).
- `app/api/v1/`: Versioned HTTP routes and FastAPI dependencies (`get_current_user`).

## Database Schema (Phase 1)

```mermaid
erDiagram
    USERS ||--o{ ORGANIZATIONS : owns
    USERS ||--o{ ORGANIZATION_MEMBERSHIPS : holds
    ORGANIZATIONS ||--o{ ORGANIZATION_MEMBERSHIPS : contains
    ORGANIZATIONS ||--o{ RESEARCH_PROJECTS : scopes
    MARKETS ||--o{ RESEARCH_PROJECTS : targets
    USERS ||--o{ RESEARCH_PROJECTS : creates

    USERS {
        uuid id PK
        string email UK
        string full_name
        string password_hash
        boolean is_active
        timestamptz created_at
        timestamptz updated_at
    }
    ORGANIZATIONS {
        uuid id PK
        string name
        string slug UK
        uuid owner_id FK
        timestamptz created_at
        timestamptz updated_at
    }
    ORGANIZATION_MEMBERSHIPS {
        uuid id PK
        uuid organization_id FK
        uuid user_id FK
        string role
        timestamptz created_at
        timestamptz updated_at
    }
    MARKETS {
        uuid id PK
        string code UK
        string name
        string country_code
        string currency_code
        string region
        string marketplace_domain
        boolean is_active
        timestamptz created_at
        timestamptz updated_at
    }
    RESEARCH_PROJECTS {
        uuid id PK
        uuid organization_id FK
        uuid market_id FK
        uuid created_by_id FK
        string name
        string slug
        text description
        string target_category
        string status
        timestamptz created_at
        timestamptz updated_at
    }
```

## Phase 1 Scope Boundaries

Phase 1 intentionally excludes autonomous agents, web scraping, proxy infrastructure, competitor discovery, pricing extraction, review collection, and scheduled research pipelines. Module pages for downstream domains render explicit empty states until Phase 2+ data collection pipelines are implemented.

## Multi-Phase System Evolution (Phases 2–5)

- **Phase 2 (Acquisition & Normalization):** Authorized connector registry (`open_food_facts`, `permitted_jsonld`, `merchant_product_feed`, `shopify_public_catalog`), Redis-backed `JobManager`, Schema.org extractors, `Decimal` normalization, DataImpulse proxy routing, and SHA-256 raw evidence tracking ([Data Acquisition](architecture/data-acquisition.md)).
- **Phase 3 (Autonomous Multi-Agent Research):** 8-agent LangGraph `StateGraph` orchestrated by `ResearchExecutionManager` with `AsyncPostgresSaver` checkpoints, bounded token/cost ledgers, and follow-up scheduler ([Agent Architecture](agents/agent-architecture.md)).
- **Phase 4 (Competitive Intelligence & Analytics):** Deterministic pricing stats, Historical Pricing Index (`Base = 100`), non-hardcoded FX conversion, competitor benchmarking, 8-topic review intelligence, feature comparisons, opportunity detection, and trust scoring ([Phase 4 Analytics](analytics/architecture.md)).
- **Phase 5 (Continuous Monitoring, Alerts & Automated Research):** `MonitoringManager` hooked into the unified `_scheduler_loop` with PostgreSQL `SKIP LOCKED` + lease locking, deterministic `ChangeDetectionEngine` with SHA-256 fingerprint deduplication, threshold/cooldown `AlertEngine`, provider-independent `NotificationDispatcher` (in-app + optional SMTP), and quota-bounded non-recursive `AutomatedResearchTriggerService` ([Monitoring Architecture](monitoring/architecture.md)).
- **Phase 6 (Strategic Intelligence, Recommendations & Executive Reports):** Deterministic `StrategicIntelligenceEngine` fusing Phase 4 analytics + Phase 5 change signals into evidence-backed competitor strengths/weaknesses, Decimal pricing postures, tri-state product positioning matrices, PII-safe customer needs with sample thresholds, priority recommendations with review triage, optional bounded `StrategicInterpreter`, and exportable executive briefs ([Strategic Intelligence Architecture](strategic_intelligence/architecture.md)).
