# CompeteX AI — API Reference (Phase 1 & Phase 2)

Base URL prefix: `/api/v1`

All error responses follow a unified envelope:

```json
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Request validation failed",
    "details": [],
    "request_id": "a1b2c3d4"
  }
}
```

## Health Endpoints

| Method | Endpoint | Auth | Description |
| --- | --- | --- | --- |
| `GET` | `/api/v1/health` | Public | API liveness probe |
| `GET` | `/api/v1/health/database` | Public | Executes `SELECT 1` against PostgreSQL (`503` on failure) |
| `GET` | `/api/v1/health/redis` | Public | Executes `PING` against Redis (`503` on failure) |

## Authentication & User Profile

| Method | Endpoint | Auth | Description |
| --- | --- | --- | --- |
| `POST` | `/api/v1/auth/register` | Public | Register user, create default organization & owner membership, return JWT |
| `POST` | `/api/v1/auth/login` | Public | Verify Argon2id password and return JWT access token |
| `GET` | `/api/v1/auth/me` | Bearer | Current user profile and organization memberships |
| `PATCH` | `/api/v1/auth/me` | Bearer | Update current user profile (`full_name`) |

## Organizations & Memberships

| Method | Endpoint | Auth | Description |
| --- | --- | --- | --- |
| `GET` | `/api/v1/organizations` | Bearer | List organizations for authenticated user |
| `POST` | `/api/v1/organizations` | Bearer | Create a new organization with caller as `owner` |
| `GET` | `/api/v1/organizations/{organization_id}` | Bearer | Get organization metadata (member required) |
| `PATCH` | `/api/v1/organizations/{organization_id}` | Bearer | Rename organization (`owner` or `admin` required) |
| `GET` | `/api/v1/organizations/{organization_id}/members` | Bearer | List organization members and roles |
| `POST` | `/api/v1/organizations/{organization_id}/members` | Bearer | Add existing user by email (`owner` or `admin` required) |

## Global Markets

| Method | Endpoint | Auth | Description |
| --- | --- | --- | --- |
| `GET` | `/api/v1/markets` | Bearer | List configured markets (`?active_only=true` supported; seeded with `IN`, `US`, `GB`, `DE`) |
| `POST` | `/api/v1/markets` | Bearer | Register a new regional market (`code`, `name`, `country_code`, `currency_code`, `region`) |
| `PATCH` | `/api/v1/markets/{market_id}` | Bearer | Update market metadata or `is_active` state |

## Data Sources & Collection Jobs (Phase 2)

| Method | Endpoint | Auth | Description |
| --- | --- | --- | --- |
| `GET` | `/api/v1/sources` | Bearer | Sync and list registered data acquisition sources |
| `GET` | `/api/v1/sources/{source_id}` | Bearer | Retrieve metadata for a specific configured source |
| `POST` | `/api/v1/collections` | Bearer | Create and queue a collection job (supports `idempotency_key`) |
| `GET` | `/api/v1/collections` | Bearer | List collection jobs (`?organization_id=&project_id=&status=`) |
| `GET` | `/api/v1/collections/{job_id}` | Bearer | Get collection job progress and recorded errors |
| `POST` | `/api/v1/collections/{job_id}/cancel` | Bearer | Cancel a pending, queued, or running collection job |

## Collected Products & Historical Prices (Phase 2)

| Method | Endpoint | Auth | Description |
| --- | --- | --- | --- |
| `GET` | `/api/v1/products` | Bearer | List normalized collected products (`?organization_id=&project_id=&market_id=&search=`) |
| `GET` | `/api/v1/products/{product_id}` | Bearer | Get product details, variants, specifications, and raw attributes |
| `GET` | `/api/v1/products/{product_id}/prices` | Bearer | List append-only historical price observations preserving original currency |

## Proxy Health (Phase 2)

| Method | Endpoint | Auth | Description |
| --- | --- | --- | --- |
| `GET` | `/api/v1/proxies/health` | Bearer | Sanitized DataImpulse configuration & optional `?live_probe=true&country_code=US` check (never exposes credentials) |

## Autonomous Multi-Agent Research (Phase 3)

| Method | Endpoint | Auth | Description |
| --- | --- | --- | --- |
| `POST` | `/api/v1/agent-research` | Bearer | Launch autonomous multi-agent research run (`202 Accepted`, returns execution ID immediately) |
| `GET` | `/api/v1/agent-research` | Bearer | List autonomous research executions (`?organization_id=&project_id=&status=`) |
| `GET` | `/api/v1/agent-research/competitors` | Bearer | List evidence-backed discovered competitors across the caller's organizations |
| `GET` | `/api/v1/agent-research/insights` | Bearer | List market intelligence briefs (`?organization_id=&insight_type=`) |
| `GET` | `/api/v1/agent-research/{research_id}` | Bearer | Full execution detail (plan, agent runs, competitors, matches, insights, evidence) |
| `POST` | `/api/v1/agent-research/{research_id}/cancel` | Bearer | Cancel a pending, queued, or running autonomous research workflow |
| `POST` | `/api/v1/agent-research/{research_id}/resume` | Bearer | Resume a failed, cancelled, or partial workflow from its LangGraph checkpoint |
| `GET` | `/api/v1/agent-research/{research_id}/agents` | Bearer | Per-agent execution telemetry, token usage, retries, and event log |
| `GET` | `/api/v1/agent-research/{research_id}/insights` | Bearer | List insights generated by this execution (`?insight_type=&qa_status=`) |
| `GET` | `/api/v1/agent-research/{research_id}/evidence` | Bearer | List traceable source URLs and Phase 2 raw evidence links |
| `GET` | `/api/v1/agent-research/{research_id}/stream` | Bearer | Server-Sent Events (SSE) stream for live agent progress updates |

## Competitive Intelligence & Analytics (Phase 4)

All analytics endpoints require Bearer auth and valid `organization_id` membership (`403 Forbidden` for cross-tenant access). Every response includes calculation `methodology`, `limitations`, and FX source provenance when currency conversion is requested (`?target_currency=USD`).

| Method | Endpoint | Auth | Description |
| --- | --- | --- | --- |
| `GET` | `/api/v1/analytics/pricing` | Bearer | Per-product pricing statistics (min/max/mean/median/discount/movement), missing-price audit, and validated match competitor/country differentials |
| `GET` | `/api/v1/analytics/pricing/history` | Bearer | Daily historical price points & equal-weight normalized Historical Pricing Index (`Base = 100.0000`) |
| `GET` | `/api/v1/analytics/competitors` | Bearer | Deterministic competitor benchmarks (breadth, variants, spec coverage, price rank, ratings, availability, regions) |
| `GET` | `/api/v1/analytics/reviews` | Bearer | Verified review sentiment, 8 deterministic topic classifications, repeated complaints, feature requests, rating distribution, and trends (`unavailable` when absent) |
| `GET` | `/api/v1/analytics/product-comparison` | Bearer | Side-by-side aligned product comparison matrix (brand, model, SKU/GTIN, specs, variants, features, ratings, warranty) flagging `"missing"` fields |
| `GET` | `/api/v1/analytics/opportunities` | Bearer | Deterministic supply-side market opportunities (negative review topics, price dispersion, stockout windows, spec gaps, regional catalog gaps) |
| `GET` | `/api/v1/analytics/insights` | Bearer | Structured strategic briefs (`measured_facts`, `interpretations`, `evidence_urls`, `data_limitations`, confidence, `generated_at`) |
| `GET` | `/api/v1/analytics/data-quality` | Bearer | Composite Trust Score, reliability/freshness/completeness/match/conflict metrics, missing-field audit, and GTIN conflicts |
| `POST` | `/api/v1/analytics/refresh` | Bearer (`owner`/`admin`/`analyst`) | Queues background materialization of Phase 4 analytics snapshots (`202 Accepted`) |

## Continuous Monitoring, Alerts & Notifications (Phase 5)

All monitoring, change, alert, and notification routes require Bearer authentication and organization authorization. Mutations require `owner`, `admin`, or `member` (`viewer` is read-only aside from reading/updating personal notification preferences or read flags cleanly).

| Method | Endpoint | Auth | Description |
| --- | --- | --- | --- |
| `POST` | `/api/v1/monitoring` | Bearer (`owner`/`admin`/`member`) | Create a continuous monitoring configuration |
| `GET` | `/api/v1/monitoring` | Bearer | List monitoring configurations (`?organization_id=&status=`) |
| `GET` | `/api/v1/monitoring/{monitoring_id}` | Bearer | Configuration detail, recent executions, checkpoints, and changes |
| `PATCH` | `/api/v1/monitoring/{monitoring_id}` | Bearer (`owner`/`admin`/`member`) | Update monitoring targets, sources, cadence, or bounds |
| `DELETE` | `/api/v1/monitoring/{monitoring_id}` | Bearer (`owner`/`admin`/`member`) | Delete monitoring configuration and checkpoints |
| `POST` | `/api/v1/monitoring/{monitoring_id}/run` | Bearer (`owner`/`admin`/`member`) | Queue immediate monitoring run (`202 Accepted`, atomic lock & quota checked) |
| `POST` | `/api/v1/monitoring/{monitoring_id}/pause` | Bearer (`owner`/`admin`/`member`) | Pause scheduled runs |
| `POST` | `/api/v1/monitoring/{monitoring_id}/resume` | Bearer (`owner`/`admin`/`member`) | Resume schedule computing next execution timestamp |
| `GET` | `/api/v1/monitoring/{monitoring_id}/history` | Bearer | Execution history and detected changes timeline |
| `GET` | `/api/v1/changes` | Bearer | Filter detected changes by competitor, product, market, category, severity, or dates |
| `GET` | `/api/v1/changes/{change_id}` | Bearer | Detailed detected change with Decimal diffs, FX provenance, and evidence URL |
| `GET` | `/api/v1/alerts` | Bearer | List generated alerts (`?organization_id=&status=&severity=`) |
| `GET` | `/api/v1/alerts/{alert_id}` | Bearer | Get single alert detail |
| `POST` | `/api/v1/alerts/{alert_id}/acknowledge` | Bearer (`owner`/`admin`/`member`) | Acknowledge alert with actor timestamp |
| `POST` | `/api/v1/alerts/{alert_id}/resolve` | Bearer (`owner`/`admin`/`member`) | Resolve alert with optional `resolution_note` |
| `GET` | `/api/v1/alerts/rules` | Bearer | List configurable organization alert rules |
| `POST` | `/api/v1/alerts/rules` | Bearer (`owner`/`admin`/`member`) | Create alert threshold & notification rule |
| `PATCH` | `/api/v1/alerts/rules/{rule_id}` | Bearer (`owner`/`admin`/`member`) | Update rule thresholds, cooldown, or auto-research flag |
| `DELETE` | `/api/v1/alerts/rules/{rule_id}` | Bearer (`owner`/`admin`/`member`) | Delete alert rule |
| `GET` | `/api/v1/notifications` | Bearer | Notification inbox, delivery statuses, and sanitized email provider state |
| `GET` | `/api/v1/notifications/preferences` | Bearer | Get user severity filter, quiet hours, timezone, and daily digest preferences |
| `PATCH` | `/api/v1/notifications/preferences` | Bearer | Update notification routing preferences |
| `POST` | `/api/v1/notifications/{notification_id}/read` | Bearer | Mark single notification read |
| `POST` | `/api/v1/notifications/read-all` | Bearer | Mark all workspace notifications read |

## Phase 6: Strategic Intelligence, Recommendations & Executive Reports

| Method | Endpoint | Auth / Role | Description |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/strategic-intelligence/refresh` | Member+ | Synthesize and persist strategic snapshot + recommendations |
| `GET` | `/api/v1/strategic-intelligence/overview` | Viewer+ | Executive summary, counts, confidence breakdown, top recommendations |
| `GET` | `/api/v1/strategic-intelligence/competitors` | Viewer+ | Module B strengths, weaknesses, and unobserved gaps |
| `GET` | `/api/v1/strategic-intelligence/pricing-strategies` | Viewer+ | Module C advisory pricing postures with FX provenance |
| `GET` | `/api/v1/strategic-intelligence/product-positioning` | Viewer+ | Module D tri-state attribute gap matrices |
| `GET` | `/api/v1/strategic-intelligence/customer-needs` | Viewer+ | Module E verified review needs with honest sample threshold state |
| `GET` | `/api/v1/strategic-intelligence/recommendations` | Viewer+ | Filterable priority recommendations |
| `PATCH` | `/api/v1/strategic-intelligence/recommendations/{id}` | Member+ | Human review triage (`open`, `reviewed`, `accepted`, `dismissed`) |
| `GET` | `/api/v1/strategic-intelligence/reports` | Viewer+ | List generated executive strategy reports |
| `POST` | `/api/v1/strategic-intelligence/reports` | Member+ | Compile and persist executive report |
| `GET` | `/api/v1/strategic-intelligence/reports/{id}` | Viewer+ | Retrieve full report brief |
| `GET` | `/api/v1/strategic-intelligence/reports/{id}/export` | Viewer+ | Export report (`?format=markdown\|html\|json\|pdf`) |
