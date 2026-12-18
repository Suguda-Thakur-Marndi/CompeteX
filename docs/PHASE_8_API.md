# CompeteX AI — Phase 8 Connector REST API Reference

Base Prefix: **`/api/v1/connectors`**

All endpoints enforce Bearer JWT authentication and `require_organization_membership`. Write actions (`POST`, `PATCH`, `DELETE`) require `owner`, `admin`, or `member` roles (`VIEWER` receives `403`). Secrets are encrypted via Fernet at rest and **never** returned in any response.

---

## 1. Registry & Capabilities

- `GET /api/v1/connectors/registry?organization_id=<uuid>` — Lists registered providers alongside tenant-computed lifecycle state (`NOT_CONFIGURED`..`ACTIVE`..`ERROR`).
- `GET /api/v1/connectors/registry/{connector_id}` — Single registry item details.
- `GET /api/v1/connectors/registry/{connector_id}/capabilities` — Auth requirements, permission contracts, rate limits, country scope, review capabilities, and available fields.

---

## 2. Configuration & Source Policy Management

- `POST /api/v1/connectors/configurations` (`201 Created`) — Creates tenant configuration + `SourcePolicy`; validates URLs against SSRF (`422` if blocked) and encrypts `credentials`. Initial verified state is never `ACTIVE` until tested.
- `GET /api/v1/connectors/configurations` — Lists organization configurations with `has_credentials` + masked `credential_hint`.
- `GET /api/v1/connectors/configurations/{configuration_id}` — Configuration details and policy.
- `PATCH /api/v1/connectors/configurations/{configuration_id}` — Updates settings, policy, or encrypted credentials (resets verification state to `CONFIGURED` upon credential replacement).
- `DELETE /api/v1/connectors/configurations/{configuration_id}` (`204 No Content`) — Removes tenant configuration cleanly while preserving persisted `products`, `price_observations`, and `raw_evidence_metadata`.

---

## 3. Connectivity & Health Verification

- `POST /api/v1/connectors/configurations/{configuration_id}/test` — Evaluates `SourceGovernanceEngine`, probes live provider health, records `ConnectorHealthCheck`, and updates `lifecycle_state` (`ACTIVE`, `AUTHENTICATION_REQUIRED`, `RATE_LIMITED`, `PERMISSION_REQUIRED`, or `ERROR`). Emits high-severity alert signal on failure.
- `GET /api/v1/connectors/configurations/{configuration_id}/health` — Lists latest 25 connectivity verification logs.

---

## 4. Governed Synchronization & Job Orchestration

- `POST /api/v1/connectors/configurations/{configuration_id}/sync` (`201 Created` / `403` when policy denied) — Enforces Source Policy, optional `idempotency_key` deduplication, freshness cooldown skip (`freshness_skipped=true` unless `force_refresh=true`), Redis cancellation flag, SSRF validation, bounded HTTP execution, Phase 2 evidence/product/price storage, review ingestion, candidate entity matching, and coverage refresh.
- `GET /api/v1/connectors/sync-runs` — Lists org/configuration sync runs with counters and stage events.
- `GET /api/v1/connectors/sync-runs/{run_id}` — Detailed sync run + `events`.
- `POST /api/v1/connectors/sync-runs/{run_id}/cancel` — Marks queued/running sync cancelled via PostgreSQL + Redis cancel key (`409` if already terminal).

---

## 5. Coverage & Entity Resolution

- `GET /api/v1/connectors/coverage` — Global coverage summary, markets, sources, categories, products, merchants, and missing-data explanations.
- `GET /api/v1/connectors/coverage/markets` — Country metadata (`IN`, `US`, `GB`, `DE`), `supported_languages`, `timezone`, availability states.
- `GET /api/v1/connectors/coverage/products` — Product completeness & category coverage audit.
- `GET /api/v1/connectors/coverage/sources` — Provider product/price/review/freshness counts.
- `GET /api/v1/connectors/product-matches` — Lists cross-source entity match review records (`review_status` filter).
- `POST /api/v1/connectors/product-matches/evaluate` — Runs `CrossSourceEntityResolver` across catalog and stores pending match candidates.
- `GET /api/v1/connectors/product-matches/{match_id}` — Single candidate pair details and detected conflicts.
- `PATCH /api/v1/connectors/product-matches/{match_id}/review` — Records human `approved`/`rejected`/`pending_review` decision and note.
