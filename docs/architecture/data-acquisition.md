# Data Acquisition Architecture (Phase 2)

## Overview

Phase 2 establishes CompeteX AI's modular global data acquisition layer on top of the Phase 1 multi-tenant SaaS foundation.

## Component Boundaries

```
+----------------------------+
|  FastAPI v1 Routes         |  /collections, /sources, /products, /proxies/health
+-------------+--------------+
              |
              v
+----------------------------+
|  JobManager & Worker       |  PostgreSQL durable job state + Redis queue (BLPOP/RPUSH)
+-------------+--------------+
              |
              v
+----------------------------+
|  CollectionManager         |  Orchestration: Source -> Proxy -> Evidence -> Normalize -> Validate -> DB
+---+---------+----------+---+
    |         |          |
    |         |          +--> EvidenceStorage (SHA-256 external file store + metadata row)
    |         +-------------> ProxyManager -> DataImpulseProxyProvider (optional, env-configured)
    v
+----------------------------+
|  SourceRegistry            |  OpenFoodFactsSource (API), PermittedJsonLdSource (HTTP/Playwright)
+---+--------------------+---+
    |                    |
    v                    v
AsyncHttpCollectionClient   PlaywrightCollectionClient
(HTTPX pooling, rate-limit) (Isolated BrowserContext, no stealth)
```

## Design Rules

- **Proxy separation:** Individual source connectors never select proxies or read proxy credentials; `CollectionManager` requests endpoints from `ProxyManager` only when configured and requested.
- **Credential isolation:** Proxy usernames/passwords live only in environment variables (`DATAIMPULSE_USERNAME`, `DATAIMPULSE_PASSWORD`) and are never serialized to frontend APIs or structured logs.
- **Historical price immutability:** `price_observations` is strictly append-only (`INSERT` only); previous prices are never overwritten.
- **External raw evidence:** Raw HTTP/HTML/JSON payloads are saved to `EVIDENCE_STORAGE_DIR` (`<org_id>/<job_id>/<sha256>.<ext>`) with SHA-256 checksums, keeping PostgreSQL rows lightweight.
