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
