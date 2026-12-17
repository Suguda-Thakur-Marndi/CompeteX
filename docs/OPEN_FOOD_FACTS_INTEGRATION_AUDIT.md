# CompeteX AI — Open Food Facts API v3.6 Compliance & Integration Audit

**Audit Date:** 2026-12-17  
**Audited Scope:** `open_food_facts` source connector ([open_food_facts.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/collectors/sources/open_food_facts.py)), HTTP transport & rate policy ([client.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/collectors/http/client.py), [rate_limiter.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/collectors/http/rate_limiter.py)), validation & analytics consumers ([price_validator.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/collectors/validation/price_validator.py), [pricing.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/analytics/pricing.py), [pricing_tools.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/agents/tools/pricing_tools.py)), and runtime configuration ([config.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/core/config.py)).

---

## 1. Compliance Classification Matrix

| Requirement Area | Classification | Findings & Evidence |
| :--- | :--- | :--- |
| **API v3.6 Product Read Endpoint & Staging/Prod Hosts** | `AUTOMATED TEST VERIFIED` | Migrated product barcode reads from legacy `/api/v2/product/{code}.json` to **`GET /api/v3/product/{barcode}`** with v3.6 `fields` (`tags_sources`, `completeness`, etc.), configurable `staging` (`https://world.openfoodfacts.net`) vs `production` (`https://world.openfoodfacts.org`), and no v2 `/api/v2/search` assumption. Verified in [test_openfoodfacts_compliance.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/tests/test_openfoodfacts_compliance.py). |
| **Request Identification (`CompeteXAI/1.0 (CONTACT_EMAIL)`)** | `LIVE VERIFIED` (Guard) / `CONFIGURATION REQUIRED` (Live Contact Email) | Removed hardcoded `research-collector@competex.local` default across [config.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/core/config.py), [.env.example](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/.env.example), and [backend/.env.example](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/.env.example). Live `competex-backend` execution with unset `OPENFOODFACTS_CONTACT_EMAIL` cleanly blocked outbound collection (`SOURCE_CONFIGURATION_ERROR`) without fabricating an email. Automated tests verified outgoing `CompeteXAI/1.0 (CONTACT_EMAIL)` header formatting. |
| **Centralized Rate Limiting, Jittered Backoff & Circuit Breaker** | `AUTOMATED TEST VERIFIED` | Implemented process-wide [rate_limiter.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/collectors/http/rate_limiter.py) with FIFO-queued `SlidingWindowRateLimiter` (**`15 req/min`** product reads, **`10 req/min`** searches), `Settings` upper-bound validators (`<=15`, `<=10`), equal-jitter exponential backoff + `Retry-After` parsing, `15s` request timeouts, HTTP `429`/`503` retries, `CircuitBreaker` (`OPEN`/`HALF_OPEN`/`CLOSED`), `<2`-char search-as-you-type rejection, and `>100`-item bulk-export enforcement (`openfoodfacts-products.jsonl.gz`, `en.openfoodfacts.org.products.csv.gz`). |
| **Data Quality, Provenance & Unverified Price Separation** | `LIVE VERIFIED` (DB Pipeline) / `AUTOMATED TEST VERIFIED` | Eliminated fabricated `availability="in_stock"` on Open Prices items (`availability=None`). Added `is_verified_market_price=False` and `price_provenance="community_crowdsourced_open_prices"` in `PriceValidator`, persisting `PriceObservation.data_quality_status="partial"`, surfaced in `PricingAnalyticsService` (`unverified_price_observations_count`, `is_verified_market_price`) and `read_historical_prices`. Product `raw_attributes["_competex_provenance"]` records `source_identifier`, `source_url`, `retrieval_timestamp`, `api_version`, `barcode`, `missing_optional_fields_not_assumed_absent`, and license metadata. |
| **Licensing, Attribution & API Usage Form** | `CONFIGURATION REQUIRED` | Documented `ODbL-1.0` (database Share-Alike), `DbCL-1.0` (contents), and `CC-BY-SA` (product images attribution/share-alike) across connector descriptors, [source-connectors.md](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/docs/data/source-connectors.md), and [source-coverage.md](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/docs/analytics/source-coverage.md). Manual organizational submission of the [Open Food Facts API usage form](https://forms.gle/hwaeqBfs8ywwhbTg8) remains pending operator action. |
| **Live External Staging/Production HTTP Verification** | `NOT VERIFIED` | Live requests against `world.openfoodfacts.net` and `world.openfoodfacts.org` were intentionally withheld because `OPENFOODFACTS_CONTACT_EMAIL` is unconfigured (`CONFIGURATION REQUIRED`), avoiding unidentified requests or fabricated emails. |

---

## 2. Pre-Audit Gaps Identified vs. Remediations Implemented

1. **Legacy API v2 Product Endpoint:** `OpenFoodFactsSource._discover_by_barcode` previously called `/api/v2/product/{barcode}.json` solely against `world.openfoodfacts.org`.
   - **Fix:** Switched to `GET /api/v3/product/{barcode}` (`api_version="3.6"`) with configurable `OPENFOODFACTS_ENVIRONMENT` (`staging` -> `https://world.openfoodfacts.net`, `production` -> `https://world.openfoodfacts.org`), optional staging Basic Auth, explicit v3.6 `fields` (`tags_sources`, `completeness`, `last_modified_t`, etc.), and structured handling of v3 HTTP `400`/`404` envelopes (`product_not_found`, `invalid_code`) preserving raw evidence bytes without crashing or fabricating products.
2. **Fabricated Default Contact Email & Non-Compliant User-Agent:** `Settings.collection_user_agent` and `.env.example` defaulted to `CompeteX-AI/0.2 (research-collector@competex.local)`.
   - **Fix:** Replaced defaults with `CompeteXAI/1.0`, introduced `OPENFOODFACTS_CONTACT_EMAIL` (default `None`), formatted `CompeteXAI/1.0 (CONTACT_EMAIL)` per request when configured, and enforced `SourceConfigurationError` when `require_contact_email=True` (all non-`test` environments) if unconfigured.
3. **Permissive Rate Limits & Missing Jitter / Circuit Breaker:** Previously `AsyncHttpCollectionClient` used `0.5s` spacing (`120 req/min`), had no per-operation limits (`15/min` read vs `10/min` search), no backoff jitter, no circuit breaker, no search-as-you-type check, and docs falsely stated `100 req/min`.
   - **Fix:** Created [rate_limiter.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/collectors/http/rate_limiter.py), shared across `OpenFoodFactsSource` workers via `OpenFoodFactsRatePolicy`, enforcing `<=15 req/min` reads, `<=10 req/min` searches, jittered retries on `429`/`503`/timeouts, circuit breaking (`CIRCUIT_OPEN`), `<2`-char search rejection, and `>100`-item bulk export errors.
4. **Community Prices Treated as Verified In-Stock Retail Offers:** `_parse_price_item` previously hardcoded `availability="in_stock"`, and `PriceValidator` marked all prices `DataQualityStatus.VALID`.
   - **Fix:** Set `availability=None`, `is_verified_market_price=False`, `PriceValidator` marks unverified observations `DataQualityStatus.PARTIAL`, and analytics/agent tools expose `is_verified_market_price` and `unverified_price_observations_count`.

---

## 3. Licensing & Attribution Obligations

When CompeteX AI ingests, caches, displays, or redistributes Open Food Facts data:
- **Database (`Open Database License v1.0 — ODbL-1.0`):** Any publicly shared adapted database or derivative compilation incorporating Open Food Facts records carries ODbL attribution and Share-Alike obligations.
- **Database Contents (`Database Contents License v1.0 — DbCL-1.0`):** Individual facts/contents remain governed by DbCL-1.0 with clear source attribution preserved via `Product.source_url`, `RawEvidenceMetadata`, and `_competex_provenance`.
- **Product Images (`Creative Commons Attribution-ShareAlike — CC-BY-SA`):** URLs stored in `Product.image_urls` originate from community uploads under CC-BY-SA (noting packaging artwork may carry upstream brand copyright subject to applicable fair use/quotation rules). Any UI display or downstream sharing must preserve Open Food Facts attribution and CC-BY-SA terms.
- **API Usage Form:** Before running production traffic, submit project and contact details at `https://forms.gle/hwaeqBfs8ywwhbTg8`.
- **Large Datasets:** For `>100` products or full-catalog mirroring, ingest Open Food Facts nightly bulk dumps (`https://static.openfoodfacts.org/data/openfoodfacts-products.jsonl.gz` or `en.openfoodfacts.org.products.csv.gz`) rather than looping live REST calls.

---

## 4. Section 6 Integration Test Coverage Matrix

All automated scenarios in [test_openfoodfacts_compliance.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/tests/test_openfoodfacts_compliance.py):

| Test Scenario | Status | Verification Scope |
| :--- | :--- | :--- |
| Valid product barcode lookup (`GET /api/v3/product/3017620422003`) | `AUTOMATED TEST VERIFIED` | MockTransport v3.6 response + live `CollectionManager` PostgreSQL persistence |
| Invalid barcode (`1234`, `barcode:abc123`, `15`-digit, HTTP `400`) | `AUTOMATED TEST VERIFIED` | `SourceConfigurationError` + v3 envelope stage error |
| Missing product (`9999999999999`, HTTP `404` `product_not_found`) | `AUTOMATED TEST VERIFIED` | `OFF_PRODUCT_NOT_FOUND` + raw 404 evidence captured + `[]` products |
| Missing optional fields (`brands`, `image_url`, specs omitted) | `AUTOMATED TEST VERIFIED` | Preserved as `None`/`{}` (`PARTIAL`), recorded in `missing_optional_fields_not_assumed_absent` |
| Request timeout (`httpx.ReadTimeout`) | `AUTOMATED TEST VERIFIED` | Bounded retries + jitter + `HTTP_TIMEOUT` (`504`, `retryable=True`) |
| HTTP `429` (`Too Many Requests` + `Retry-After`) | `AUTOMATED TEST VERIFIED` | Honors `Retry-After` (`1.0s`), triggers backoff & `CircuitBreaker` failure count |
| HTTP `503` (`Service Unavailable`) & Circuit Breaker | `AUTOMATED TEST VERIFIED` | Transitions `CLOSED -> OPEN` after threshold; short-circuits subsequent calls (`CIRCUIT_OPEN`) |
| Rate limiter behavior (`15/min` reads, `10/min` search, no keystroke/bulk) | `AUTOMATED TEST VERIFIED` | `SlidingWindowRateLimiter` FIFO queueing delay verified; `Settings` RPM bounds (`16`, `11`) rejected; `"a"` & `max_items=250` rejected |
| Custom `User-Agent` (`CompeteXAI/1.0 (CONTACT_EMAIL)`) | `AUTOMATED TEST VERIFIED` & `LIVE VERIFIED` (Missing Guard) | Outgoing HTTP header verified; unconfigured `OPENFOODFACTS_CONTACT_EMAIL` blocked cleanly in live container |
| Staging (`world.openfoodfacts.net`) & Production (`world.openfoodfacts.org`) config | `AUTOMATED TEST VERIFIED` | Verified distinct hosts, Basic Auth support on staging, and strict email requirement on production |

---

## 5. Exact Backend Verification & Regression Output

Executed after all code edits (`backend/`):
- **Ruff Format Check:** `.\.venv\Scripts\ruff.exe format --check app tests` -> `215 files already formatted` (`RUFF_FORMAT_EXIT=0`).
- **Ruff Lint Check:** `.\.venv\Scripts\ruff.exe check app tests` -> `All checks passed!` (`RUFF_CHECK_EXIT=0`).
- **Full Backend Test Suite:** `.\.venv\Scripts\python.exe -m pytest -v --tb=short` -> **`83 passed in 44.79s`** (`PYTEST_EXIT=0`, `0` failed, `0` errors, `0` skipped — covering all Phase 1–6 tests plus `4` new suites in [test_openfoodfacts_compliance.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/tests/test_openfoodfacts_compliance.py)).

---

## 6. Operator Configuration Required for Live Open Food Facts Calls

1. Set a real organizational contact address in root `.env`:
   ```env
   OPENFOODFACTS_ENVIRONMENT=staging
   OPENFOODFACTS_CONTACT_EMAIL=your-team@yourdomain.com
   OPENFOODFACTS_STAGING_USERNAME=off
   OPENFOODFACTS_STAGING_PASSWORD=off
   ```
2. Submit the Open Food Facts API usage form (`https://forms.gle/hwaeqBfs8ywwhbTg8`) before switching `OPENFOODFACTS_ENVIRONMENT=production`.
3. Restart/re-run a test collection job on staging (`https://world.openfoodfacts.net`) for one known barcode before running live production product lookups.
