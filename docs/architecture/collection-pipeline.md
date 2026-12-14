# Collection Pipeline Lifecycle

## Execution Sequence

1. **Job Creation (`POST /api/v1/collections`):**
   - Authorizes caller membership (`owner`, `admin`, or `member`) in `organization_id`.
   - Enforces optional `idempotency_key` uniqueness per organization.
   - Persists `CollectionJob` in PostgreSQL (`pending` → `queued`) before pushing `job_id` to Redis (`competex:collection_jobs`).
2. **Worker Acquisition & Recovery:**
   - Consumes `job_id` via Redis `BLPOP` (with local fallback queue when Redis is offline in non-production environments).
   - On startup, `JobManager.recover_unfinished_jobs()` scans PostgreSQL for interrupted `pending`, `queued`, or `running` jobs so state is not lost across worker restarts.
3. **Source Execution (`CollectionManager.execute_job`):**
   - Validates source method and target market via `BaseSource.validate_configuration()`.
   - Resolves proxy endpoint via `ProxyManager.get_proxy(country_code=...)` when `use_proxy=True`.
   - Executes discovery, product detail extraction, and price extraction through `AsyncHttpCollectionClient` or `PlaywrightCollectionClient` with bounded concurrency and host pacing.
4. **Evidence Capture:**
   - Validates each `RawEvidencePayload` (`EvidenceValidator`), stores bytes on disk (`EvidenceStorage`), and inserts `RawEvidenceMetadata`.
5. **Normalization, Validation & Persistence:**
   - Cleans strings and GTIN/EAN/UPC formats (`ProductNormalizer`).
   - Parses locale-aware monetary amounts into `Decimal` (`CurrencyNormalizer`) preserving original currency without fabricating FX rates.
   - Validates products and prices (`ProductValidator`, `PriceValidator`) assigning `valid`, `partial`, or `invalid` quality status.
   - Upserts `Competitor` & `Product`, appends `PriceObservation` rows, and logs any failures to `collection_errors`.
6. **Final Job Status:**
   - `completed`: Zero errors recorded.
   - `partially_completed`: At least one product extracted alongside one or more stage/validation errors.
   - `failed`: Zero products extracted with stage/validation errors, or transport failure after bounded retries.
   - `cancelled`: Cancelled via `POST /api/v1/collections/{job_id}/cancel` (tracked in PostgreSQL + Redis cancellation key).
