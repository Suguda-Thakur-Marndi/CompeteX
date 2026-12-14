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
