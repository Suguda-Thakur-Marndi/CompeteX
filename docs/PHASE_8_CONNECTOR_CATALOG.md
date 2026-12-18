# CompeteX AI — Phase 8 Connector Catalog

**Document Version:** 1.0  
**Registry Builder:** `backend/app/connectors/registry.py` (`build_unified_connector_registry`)  
**Catalog Size:** 10 Registered Adapters (4 Reused Phase 2 Bridges + 1 Reused Phase 6.1 FX Bridge + 5 Commercial / Licensed Adapters)

---

## 1. Classification Legend

Each connector in CompeteX AI is tracked independently across build verification, automated test coverage, and live execution:

| Classification | Meaning |
| :--- | :--- |
| **LIVE VERIFIED** | Executed against real live upstream HTTP endpoints through the running Docker stack (`competex-backend`) with persisted PostgreSQL rows and zero fabricated responses. |
| **AUTOMATED TEST VERIFIED** | Executed in deterministic pytest integration/unit tests using mocked/local fixture payloads (never reported as live external API verification). |
| **CONFIGURATION REQUIRED** | Adapter, schema validation, permission governance, SSRF guard, and lifecycle enforcement are implemented and tested, while live upstream credentials or compliance configuration (`OPENFOODFACTS_CONTACT_EMAIL`, commercial API keys) are absent in `.env`. |

---

## 2. Master Connector Matrix

| Connector Key | Provider | Category | Auth Requirements | Target URL Required | Rate Limit (RPM) | Freshness SLA | Legacy Bridge | Verification Status |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `open_food_facts` | Open Food Facts | `product_catalog` | None (requires configured `OPENFOODFACTS_CONTACT_EMAIL` for User-Agent) | No | 10 | 48h | `open_food_facts` | `AUTOMATED TEST VERIFIED` / `CONFIGURATION REQUIRED` (`OPENFOODFACTS_CONTACT_EMAIL` unset in `.env`) |
| `shopify_public_catalog` | Shopify Storefront | `product_catalog` | None | Yes | 30 | 24h | `shopify_public_catalog` | **`LIVE VERIFIED`** (`https://store.figma.com/products.json`, HTTP 200, 20 items normalized, 20 prices recorded) |
| `merchant_product_feed` | Merchant Feeds | `merchant_feed` | None | Yes | 30 | 24h | `merchant_product_feed` | `AUTOMATED TEST VERIFIED` |
| `permitted_jsonld` | Schema.org JSON-LD | `product_catalog` | None | Yes | 20 | 24h | `permitted_jsonld` | `AUTOMATED TEST VERIFIED` |
| `serpapi_shopping` | SerpApi | `search_shopping` | `["api_key"]` | No | 30 | 12h | — | `AUTOMATED TEST VERIFIED` / `CONFIGURATION REQUIRED` |
| `dataforseo_shopping` | DataForSEO | `search_shopping` | `["login", "password"]` | No | 20 | 12h | — | `AUTOMATED TEST VERIFIED` / `CONFIGURATION REQUIRED` |
| `trustpilot_business` | Trustpilot | `review_intelligence` | `["api_key"]` | No | 20 | 24h | — | `AUTOMATED TEST VERIFIED` / `CONFIGURATION REQUIRED` |
| `yotpo_reviews` | Yotpo | `review_intelligence` | `["app_key"]` | No | 30 | 24h | — | `AUTOMATED TEST VERIFIED` / `CONFIGURATION REQUIRED` |
| `bazaarvoice_conversations` | Bazaarvoice | `review_intelligence` | `["passkey"]` | No | 30 | 24h | — | `AUTOMATED TEST VERIFIED` / `CONFIGURATION REQUIRED` |
| `frankfurter_v2_fx` | Frankfurter API v2 | `currency_geo` | None (public institutional reference API) | No | 60 | 24h | — (wraps Phase 6.1 `FrankfurterExchangeRateProvider`) | **`LIVE VERIFIED`** (`https://api.frankfurter.dev/v2`, HTTP 200, 200 currencies, 132 providers, FX observation persisted) |

All 10 adapters support `IN`, `US`, `GB`, and `DE` country scopes. Global environment timeouts default to `connector_default_timeout_seconds`, freshness defaults to `connector_default_freshness_hours`, and feed parsing caps at `connector_max_feed_bytes`.

---

## 3. Detailed Provider Specifications

### 3.1 Product Information Providers

#### `open_food_facts` — Open Food Facts v3.6 (Food & Grocery Catalog)
- **Implementation:** `backend/app/connectors/adapters/legacy_bridges.py` (`OpenFoodFactsConnector`) wrapping Phase 2 collector (`open_food_facts`)
- **Base / Docs URL:** `https://world.openfoodfacts.org` / `https://openfoodfacts.github.io/openfoodfacts-server/api/`
- **Supported Data Categories:** `products`, `prices`, `availability`
- **Available Fields:** `barcode`, `product_name`, `brands`, `categories`, `image_urls`, `nutriscore_grade`, `open_prices_observations`
- **Review Support:** `supports_reviews = false`, `supports_individual_reviews = false`
- **Governance & Restrictions:** Requires configured contact email for User-Agent `CompeteXAI/1.0 (<email>)`. Strictly scoped to food, beverage, and consumer packaged grocery items; must not be treated as a general e-commerce catalog. Enforces 15 product reads/min and 10 search requests/min.
- **License & Terms:** ODbL-1.0 (Open Database License), DbCL-1.0 (Database Contents License), Images CC-BY-SA. Open Food Facts API v3.6.

#### `shopify_public_catalog` — Shopify Public Storefront (`/products.json`)
- **Implementation:** `backend/app/connectors/adapters/legacy_bridges.py` (`ShopifyCatalogConnector`) wrapping Phase 2 collector (`shopify_public_catalog`)
- **Base / Docs URL:** `https://shopify.dev/docs/api/ajax/reference/product`
- **Supported Data Categories:** `products`, `prices`, `availability`, `variants`
- **Available Fields:** `title`, `brand`, `sku`, `variants`, `price`, `compare_at_price`, `availability`, `image_urls`
- **Review Support:** `supports_reviews = false`, `supports_individual_reviews = false`
- **Governance & Restrictions:** Requires explicit caller-supplied `target_url` permitted under `SourcePolicy`. Public `/products.json` storefronts only; validated through SSRF DNS/IP inspection (`validate_external_url`).
- **Live Verification Evidence:** Verified on `https://store.figma.com/products.json` — health check returned `ACTIVE` (`HTTP 200`, `510ms`), sync completed with `items_normalized=20` and `prices_recorded=20`.

#### `merchant_product_feed` — Merchant Product Feed (XML / RSS / Atom / JSON / CSV)
- **Implementation:** `backend/app/connectors/adapters/legacy_bridges.py` (`MerchantFeedConnector`) wrapping Phase 2 collector (`merchant_product_feed`)
- **Base / Docs URL:** `https://support.google.com/merchants/answer/7052112`
- **Supported Data Categories:** `products`, `prices`, `availability`
- **Available Fields:** `id`, `title`, `brand`, `gtin`, `price`, `currency`, `availability`, `link`
- **Review Support:** `supports_reviews = false`, `supports_individual_reviews = false`
- **Governance & Restrictions:** Requires explicit caller-supplied feed URL approved by `SourcePolicy`. Guards against XXE / XML entity expansion, enforces `connector_max_feed_bytes`, and blocks internal/loopback/link-local targets.

#### `permitted_jsonld` — Permitted Structured Webpage (Schema.org JSON-LD)
- **Implementation:** `backend/app/connectors/adapters/legacy_bridges.py` (`PermittedJsonLdConnector`) wrapping Phase 2 collector (`permitted_jsonld`)
- **Base / Docs URL:** `https://schema.org/Product`
- **Supported Data Categories:** `products`, `prices`, `availability`, `reviews`
- **Available Fields:** `title`, `brand`, `sku`, `gtin`, `price`, `availability`, `aggregateRating`
- **Review Support:** `supports_reviews = true`, `supports_individual_reviews = false` (aggregate rating summary only; never fabricates individual review text)
- **Governance & Restrictions:** Executes only against explicitly permitted caller-supplied URLs without bypassing paywalls, login walls, or CAPTCHAs.

---

### 3.2 Commercial Search & Shopping Intelligence Providers

#### `serpapi_shopping` — SerpApi Commercial Shopping Intelligence
- **Implementation:** `backend/app/connectors/adapters/search_shopping.py` (`SerpApiShoppingConnector`)
- **Base / Docs URL:** `https://serpapi.com` / `https://serpapi.com/google-shopping-api`
- **Auth Requirements:** `["api_key"]` (encrypted via Fernet `SecretVault` per tenant or environment `SERPAPI_API_KEY`)
- **Supported Data Categories:** `search_shopping`, `products`, `prices`
- **Available Fields:** `search_result_title`, `product_title`, `product_url`, `merchant_name`, `displayed_price`, `currency`, `availability`, `rating_summary`
- **Review Support:** `supports_reviews = false`, `supports_individual_reviews = false`
- **Governance & Restrictions:** Commercial SerpApi subscription contract & per-search credit quotas apply. Provenance strictly marks records as `search_snippet` / provider-supplied rather than complete merchant live catalogs.
- **Live Verification Status:** `CONFIGURATION REQUIRED` (no `SERPAPI_API_KEY` provisioned in `.env`; permission enforcement verified live returning HTTP `403` when `permission_granted=false`, lifecycle enforces `AUTHENTICATION_REQUIRED` when keys are absent).

#### `dataforseo_shopping` — DataForSEO Merchant & Shopping API
- **Implementation:** `backend/app/connectors/adapters/search_shopping.py` (`DataForSEOShoppingConnector`)
- **Base / Docs URL:** `https://api.dataforseo.com/v3` / `https://docs.dataforseo.com/v3/merchant/google/products/live/`
- **Auth Requirements:** `["login", "password"]`
- **Supported Data Categories:** `search_shopping`, `products`, `prices`
- **Available Fields:** `search_result_title`, `product_title`, `product_url`, `merchant_name`, `displayed_price`, `currency`, `availability`
- **Review Support:** `supports_reviews = false`, `supports_individual_reviews = false`
- **Governance & Restrictions:** Requires authorized DataForSEO API `login` & `password`. Results represent shopping SERP snapshots billed per API task.
- **Live Verification Status:** `CONFIGURATION REQUIRED` (`DATAFORSEO_LOGIN` / `DATAFORSEO_PASSWORD` absent in `.env`).

---

### 3.3 Licensed & Merchant-Authorized Review Intelligence Providers

#### `trustpilot_business` — Trustpilot Licensed Review API
- **Implementation:** `backend/app/connectors/adapters/review_providers.py` (`TrustpilotLicensedConnector`)
- **Base / Docs URL:** `https://api.trustpilot.com/v1` / `https://developers.trustpilot.com/`
- **Auth Requirements:** `["api_key"]`
- **Supported Data Categories:** `reviews`
- **Available Fields:** `aggregate_rating`, `review_count`, `individual_review_text`, `verified_order`, `review_date`
- **Review Support:** `supports_reviews = true`, `supports_individual_reviews = true`
- **Governance & Restrictions:** Requires authorized Trustpilot credentials and Business Unit ID. Strictly distinguishes aggregate TrustScore summaries from licensed individual review text via `ReviewObservation.text_access_permitted`. Trustpilot Data Licensing & API Terms prohibit unauthorized HTML scraping.
- **Live Verification Status:** `CONFIGURATION REQUIRED`.

#### `yotpo_reviews` — Yotpo Merchant-Authorized Reviews API
- **Implementation:** `backend/app/connectors/adapters/review_providers.py` (`YotpoMerchantConnector`)
- **Base / Docs URL:** `https://api.yotpo.com/v1` / `https://apidocs.yotpo.com/`
- **Auth Requirements:** `["app_key"]` (optional `secret_key`)
- **Supported Data Categories:** `reviews`
- **Available Fields:** `rating`, `title`, `content`, `verified_buyer`, `created_at`
- **Review Support:** `supports_reviews = true`, `supports_individual_reviews = true`
- **Governance & Restrictions:** Only accesses published/permitted UGC reviews with explicit verified-buyer flags.
- **Live Verification Status:** `CONFIGURATION REQUIRED`.

#### `bazaarvoice_conversations` — Bazaarvoice Conversations Review API
- **Implementation:** `backend/app/connectors/adapters/review_providers.py` (`BazaarvoiceMerchantConnector`)
- **Base / Docs URL:** `https://api.bazaarvoice.com/data` / `https://developer.bazaarvoice.com/conversations-api`
- **Auth Requirements:** `["passkey"]`
- **Supported Data Categories:** `reviews`
- **Available Fields:** `Rating`, `Title`, `ReviewText`, `IsSyndicated`, `SubmissionTime`
- **Review Support:** `supports_reviews = true`, `supports_individual_reviews = true`
- **Governance & Restrictions:** Requires licensed Bazaarvoice `passkey` and `ApiVersion=5.4` agreement. Syndicated reviews retain explicit Bazaarvoice attribution metadata.
- **Live Verification Status:** `CONFIGURATION REQUIRED`.

---

### 3.4 Currency & Geographic Metadata Providers

#### `frankfurter_v2_fx` — Frankfurter API v2 (Reference FX & Geo Metadata)
- **Implementation:** `backend/app/connectors/adapters/legacy_bridges.py` (`FrankfurterCurrencyGeoConnector`) reusing Phase 6.1 `FrankfurterExchangeRateProvider` (`backend/app/analytics/fx_provider.py`)
- **Base / Docs URL:** `https://api.frankfurter.dev/v2` / `https://frankfurter.dev`
- **Auth Requirements:** None
- **Supported Data Categories:** `currencies`, `exchange_rates`, `providers`
- **Available Fields:** `currencies`, `providers`, `historical_rates`, `country_geo_defaults`
- **Default Country Geo Metadata (`DEFAULT_COUNTRY_GEO_METADATA`):**
  - `IN`: `Asia/Kolkata`, `INR`, `["en", "hi"]`
  - `US`: `America/New_York`, `USD`, `["en"]`
  - `GB`: `Europe/London`, `GBP`, `["en"]`
  - `DE`: `Europe/Berlin`, `EUR`, `["de"]`
- **Governance & Restrictions:** Middle reference rates only (not live trading quotes); institutional provider terms apply.
- **Live Verification Evidence:** Verified live against `https://api.frankfurter.dev/v2` — health check returned `ACTIVE` (`HTTP 200`, `2039ms`, `200 currencies, 132 institutional providers`), sync completed and persisted FX observations to `exchange_rate_observations`.
