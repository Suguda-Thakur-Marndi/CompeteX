# CompeteX AI — Frankfurter API v2 Integration & Currency Conversion Reference

**Integration Version:** Frankfurter API v2 (`2.1.1`)  
**API Base URL:** `https://api.frankfurter.dev/v2`  
**Official Documentation:** <https://frankfurter.dev> · OpenAPI: <https://api.frankfurter.dev/v2/openapi.json> · Source: <https://github.com/lineofflight/frankfurter>

---

## 1. Overview & Architecture

CompeteX AI uses **Frankfurter API v2** as its public reference foreign-exchange (FX) provider across Phase 4 (Pricing Analytics, Benchmarking, Product Comparison), Phase 5 (Change Detection & Monitoring), and Phase 6 (Pricing Strategy & Executive Reporting).

Key design guarantees:
- **Zero hardcoded exchange rates** in code; all conversions derive from live Frankfurter v2 reference quotes, durable PostgreSQL `exchange_rate_observations`, or explicitly configured operator feeds (`FX_RATES_JSON`).
- **End-to-end `Decimal` & PostgreSQL `NUMERIC` arithmetic** with `json.loads(..., parse_float=Decimal)` so FX rates never pass through binary IEEE-754 floating-point conversions.
- **No frontend dependency on Frankfurter:** React Observatory modules consume normalized values and full FX provenance exclusively through authenticated CompeteX backend APIs.

Implemented backend modules:
- Client & caching/persistence provider: [fx_provider.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/analytics/fx_provider.py)
- Deterministic validation & conversion engine: [currency_conversion.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/analytics/currency_conversion.py)
- Durable PostgreSQL model & migration: [exchange_rate.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/models/exchange_rate.py) and [20261217_0007_frankfurter_v2_exchange_rates.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/alembic/versions/20261217_0007_frankfurter_v2_exchange_rates.py)

---

## 2. Supported Frankfurter v2 Endpoints & Query Parameters

All HTTP requests are issued asynchronously via `FrankfurterExchangeRateProvider` against `FX_FRANKFURTER_BASE_URL` (default `https://api.frankfurter.dev/v2`):

| Capability | Method & Endpoint | Supported Parameters | Response Schema Handled |
| :--- | :--- | :--- | :--- |
| **Latest multi-quote rates** | `GET /rates` | `base`, `quotes` (CSV), `providers` (CSV), `expand=providers` | JSON array of `Rate` objects |
| **Single currency pair** | `GET /rate/{base}/{quote}` | `date`, `providers` (CSV) | Single `Rate` JSON object (routes to `/rates?expand=providers` when `expand_providers=True`) |
| **Historical date lookup** | `GET /rates` / `GET /rate/{base}/{quote}` | `date=YYYY-MM-DD`, `base`, `quotes`, `providers` | Historical `Rate` matched to observation date |
| **Historical time series** | `GET /rates` | `from=YYYY-MM-DD`, `to=YYYY-MM-DD`, `base`, `quotes`, `providers`, `group` (`week`\|`month`), `expand=providers` | Ordered JSON array of `Rate` points |
| **Provider-specific list** | `GET /providers/{provider}/rates` | `base`, `quotes`, `date`, `from`, `to`, `group`, `expand` | Array of provider `Rate` objects |
| **Provider-specific pair** | `GET /providers/{provider}/rate/{base}/{quote}` | `date=YYYY-MM-DD` | Single provider `Rate` object |
| **Currency metadata** | `GET /currencies` | `scope=all`, `providers` | Array of `Currency` (`iso_code`, `iso_numeric`, `name`, `symbol`, `type`, `start_date`, `end_date`) |
| **Provider metadata** | `GET /providers` | — | Array of `Provider` (`key`, `name`, `country_code`, `rate_type`, `pivot_currency`, `data_url`, `terms_url`, `publish_cadence`, `frequency`, `currencies`) |

---

## 3. Blended vs. Provider-Specific Rates

Frankfurter v2 aggregates **132 institutional & central-bank sources** alongside blended composite rates:

- **Blended Rates (`rate_type="blended"`, `provider_key="blended"`):**
  - Returned by default from `GET /rates` and `GET /rate/{base}/{quote}` when `providers` is omitted (`FX_FRANKFURTER_PROVIDERS=""`).
  - Labeled `Frankfurter API v2 (Blended)` in `fx_source`.
  - Blended rates combine participating sources for the target date and may update slightly intraday or on trailing dates as additional institution observations publish.
- **Provider-Specific Rates (`rate_type="provider_specific"`):**
  - Requested via `providers=["ECB"]` (`?providers=ECB`) or path `/providers/{provider}/...` (or configured globally via `FX_FRANKFURTER_PROVIDERS`).
  - Labeled `{KEY} / Frankfurter API v2` (e.g. `ECB / Frankfurter API v2`).
  - When `expand_providers=True` (`?expand=providers` on `/rates`), the quote stores per-institution entries (`key`, `date`, `rate`, `excluded`) inside `provider_attribution`.
  - Provider publication calendars differ from blended availability (for example, live probe on `2026-12-17` returned `EUR/USD` date `2026-12-17` `1.0737` from blended vs. `2026-12-16` `1.0704` from `ECB`).

---

## 4. Historical Conversion Methodology & Immutability

CompeteX converts monetary values using strict deterministic multiplication:

$$\text{converted\_amount} = \text{original\_amount} \times \text{exchange\_rate}$$

Rules enforced by [currency_conversion.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/analytics/currency_conversion.py) and Phase 4–6 analytics consumers:
1. **Observation-Date Matching:** Historical `PriceObservation` points (`observed_at` UTC date earlier than today's UTC date) request exact historical FX rates via `date=YYYY-MM-DD` rather than applying today's FX rate.
2. **Strict No-Silent-Today-Substitution:**
   - Under the default `FX_HISTORICAL_FALLBACK_POLICY=strict`, if the requested observation date has no rate or returns a different date, conversion is marked `conversion_status="unavailable"` with explicit `unavailable_reason`.
   - Later/future dates relative to the observation (`quote.observation_date > requested_date`) are **always rejected** — even when `fallback_policy="prior_available"` is explicitly enabled — guaranteeing historical prices never absorb future rates.
   - Under explicit opt-in `prior_available`, only an earlier date (`quote.observation_date < requested_date`) may be applied, setting `fallback_applied=True` and recording the substituted date inside `fallback_reason`.
3. **Immutable Historical Persistence:**
   - Newly fetched live rates are inserted into `exchange_rate_observations` with `ON CONFLICT DO NOTHING` against unique constraint `uq_fx_obs_pair_date_provider_type` `(base_currency, quote_currency, observation_date, provider_key, rate_type)`.
   - Existing `PriceObservation.normalized_price_amount` values and historical analytics snapshots are never overwritten when newer exchange rates arrive.
4. **Phase 5 False-Alert Prevention:**
   - Product price change detection compares native currency prices (`prev_curr == new_curr`) directly without FX conversion, and guards identical `last_observation_id` baselines so external FX movements or FX cache refreshes cannot emit false merchant price alerts. Cross-currency baseline comparisons label `change_basis="converted_currency_comparison"` distinctly from `native_merchant_price`.

---

## 5. Input Validation & Currency Rounding Rules

1. **Currency Code Validation (`validate_currency_code`):** Strips whitespace, uppercases, and requires a strict 3-letter ASCII alphabetic ISO-4217 code (`^[A-Z]{3}$`). Malformed inputs (`"US"`, `"USDD"`, `"123"`, `"US$"`) are rejected immediately without hitting external HTTP APIs.
2. **Monetary & Rate Validation (`validate_monetary_amount`, `validate_positive_finite_rate`):** Rejects `bool`, `None`, `NaN`, `Infinity`, non-numeric text, negative prices (`allow_negative=False`), and non-positive rates (`<= 0`).
3. **Currency-Specific Rounding (`round_monetary_amount` using `ROUND_HALF_UP`):**
   - **0 decimal places (`1`):** `BIF`, `CLP`, `DJF`, `GNF`, `ISK`, `JPY`, `KMF`, `KRW`, `PYG`, `RWF`, `UGX`, `VND`, `VUV`, `XAF`, `XOF`, `XPF`.
   - **3 decimal places (`0.001`):** `BHD`, `IQD`, `JOD`, `KWD`, `LYD`, `OMR`, `TND`.
   - **2 decimal places (`0.01`):** All other ISO-4217 currencies (`USD`, `EUR`, `GBP`, `INR`, `CHF`, `CAD`, `AUD`, etc.).
   - Analytics/database persistence additionally retains `0.0001` (`Numeric(14, 4)`) intermediate analytics values (`converted_amount_analytics` / `converted_current_price`) alongside rounded display strings (`converted_display_price`).

---

## 6. Multi-Tier Caching, Singleflight & Failure Handling

### Lookup Hierarchy (`get_rate`)
1. **Identity short-circuit:** `from_currency == to_currency` returns `1.00000000` (`rate_type="identity"`) immediately.
2. **Per-key Asyncio Singleflight Lock (`_inflight_locks`):** Prevents redundant upstream calls when parallel pricing/analytics requests query the same pair/date concurrently.
3. **In-Memory Cache + Redis (`competex:fx:v2:*`):**
   - Latest quotes: `FX_CACHE_TTL_SECONDS` (default `3600` seconds / 1h).
   - Historical dates (`date < today`): `FX_HISTORICAL_CACHE_TTL_SECONDS` (default `2592000` seconds / 30d).
   - `/currencies` & `/providers` metadata: `FX_METADATA_CACHE_TTL_SECONDS` (default `86400` seconds / 24h).
   - All Redis reads/writes wrap exceptions cleanly so Redis outages never block FX lookups.
4. **PostgreSQL Durable Historical Store (`exchange_rate_observations`):** Exact historical date queries hit PostgreSQL when memory/Redis miss, avoiding repeat network traffic for persisted historical dates.

### HTTP Status & Error Policy (`_request_json`)
| HTTP / Network Condition | Client Action | Caller Outcome |
| :--- | :--- | :--- |
| `200 OK` | Parse directly with `json.loads(..., parse_float=Decimal)` and validate positive finite rate | `is_available=True`, persisted to Redis & PostgreSQL |
| `400 Bad Request` | **Do not retry** | `is_available=False`, `http_status=400`, explicit `unavailable_reason` |
| `404 Not Found` | **Do not retry** (e.g. invalid provider or pre-coverage date) | `is_available=False`, `http_status=404` |
| `422 Unprocessable Entity` | **Do not retry** (e.g. invalid currency or date format) | `is_available=False`, `http_status=422` |
| `429 Too Many Requests` | Honor numeric `Retry-After` header (bounded `0.05s–5.0s`), retry up to `fx_max_retries` | Succeeds on retry or returns `is_available=False` (`http_status=429`) |
| `5xx` / Timeout / Transport Error | Bounded exponential backoff + random jitter up to `fx_max_retries` | Succeeds on retry or graceful `is_available=False` |
| Malformed / non-JSON body | Fail cleanly without crash | `is_available=False` |

---

## 7. Terms, Provider Attribution & Limitations

- **Access & Terms:** Frankfurter v2 requires **no API key** (`api.frankfurter.dev/v2`) and encourages caching. While Frankfurter itself is open, **provider-specific series remain governed by each underlying central bank or institutional provider's licensing/redistribution terms**, discoverable via `GET /providers` (`terms_url`, `data_url`). Always preserve `fx_source`, `provider_key`, `rate_type`, and `observation_date` when surfacing converted comparisons.
- **Limitations:**
  1. **Indicative Reference Rates Only:** Frankfurter rates represent reference middle/official closing rates rather than executable live market trading, interbank settlement, or retail FX execution quotes. Cross-border e-commerce price differences exclude merchant FX markups, card fees, import duties, VAT/GST, and shipping costs.
  2. **Publication Calendar Gaps:** Individual central banks do not publish on weekends, national/bank holidays, or dates before institution coverage began (`start_date`/`end_date` in `/currencies` & `/providers`). Under default `strict` fallback, unavailable dates remain explicitly un-converted rather than filled with stale or future rates.
  3. **Intraday Blended Revisions:** Frankfurter v2 blended rates for the current UTC date may refine slightly as late-reporting providers publish observations later in the day.
