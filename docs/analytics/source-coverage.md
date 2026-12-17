# CompeteX AI — E-Commerce Source Coverage Assessment (Phase 4)

## 1. Coverage Reality Statement

CompeteX AI supports four configured regional market locales (`IN` / `INR`, `US` / `USD`, `GB` / `GBP`, `DE` / `EUR`) plus custom administrator-registered markets. **Having four market rows does not constitute global e-commerce coverage.** Real observation coverage is strictly bounded by the authorized sources configured for an organization and the explicit merchant domains, product feeds, or APIs provided per collection job or autonomous research execution.

## 2. Authorized Connector Inventory

### 1. `open_food_facts` (`OpenFoodFactsSource`)
- **Category Focus:** Food, beverage, grocery, pantry, and consumer packaged nutrition products.
- **Supported Markets:** Multi-country barcode/taxonomy records returned by Open Food Facts API (e.g., `IN`, `US`, `GB`, `DE`, subject to community dataset completeness).
- **Available Fields:** Product title, brand, EAN/UPC/GTIN barcode, categories, nutrition/ingredients specifications (`nutriscore_grade`, `ecoscore_grade`), product images, canonical URL, `collected_at`, API version (`3.6`), and data quality provenance.
- **Review Availability:** None (`reviews` are not provided by the Open Food Facts product API).
- **Price Availability:** Limited / unverified community sightings only (Open Food Facts product reads carry catalog metadata; optional Open Prices v1 rows are marked `data_quality_status="partial"` / `is_verified_market_price=False`, never treated as verified merchant prices).
- **Rate Limits:** Strict sliding-window per-IP queueing (`15 req/min` product reads, `10 req/min` search requests) with exponential backoff + jitter, circuit breaking, and `CompeteXAI/1.0 (CONTACT_EMAIL)` identification. Bulk JSONL/CSV exports required for large datasets (`>100` items).
- **Access Requirements:** Public REST API v3.6 (`world.openfoodfacts.net` staging / `world.openfoodfacts.org` production); requires configured `OPENFOODFACTS_CONTACT_EMAIL` and API usage form disclosure.
- **Data Licensing Restrictions:** Open Database License (`ODbL-1.0`) for database facts, Database Contents License (`DbCL-1.0`) for contents, and Creative Commons Attribution-ShareAlike (`CC-BY-SA`) for product images; attribution preserved via `source_url` and `_competex_provenance`.

### 2. `permitted_jsonld` (`PermittedJsonLdSource`)
- **Category Focus:** General e-commerce products across merchant PDPs exposing Schema.org microdata/JSON-LD or explicit OpenGraph tags.
- **Supported Markets:** Determined by the target merchant URL supplied by the caller and the selected Market locale (`IN`, `US`, `GB`, `DE`, etc.).
- **Available Fields:** `title`, `brand`, `sku`, `gtin`/`gtin13`/`gtin12`/`mpn`, normalized `price` (`Decimal`) and `currency_code`, `availability`, `shipping_info` (where present in `Offer`), `features` (`featureList`/additionalProperty), `warranty`, product `images`, `aggregateRating`, and embedded Schema.org `review[]` objects (author, body, rating, timestamp).
- **Review Availability:** Conditional — available only when the target merchant page explicitly embeds Schema.org `review` or `aggregateRating` blocks without gated logins or anti-bot barriers. Reported as `unavailable` or `partial` when omitted.
- **Price Availability:** High when `Offer` / `AggregateOffer` schema is present (supports original/discounted `priceSpecification` where provided).
- **Rate Limits:** Per-connector async token bucket (`30` req/min default) and HTTP connection semaphore (`3` concurrent max).
- **Access Requirements:** Permitted HTTPS GET (or Playwright rendered fetch where public JS rendering is allowed). Never bypasses CAPTCHAs, login walls, or anti-bot challenges.
- **Data Licensing Restrictions:** Publicly accessible structured metadata subject to individual storefront terms of service and `robots.txt` policies; caller must only target authorized URLs.

### 3. `merchant_product_feed` (`MerchantProductFeedSource`)
- **Category Focus:** General cross-category retail catalogs published as Google Merchant Center RSS/Atom XML (`xmlns:g="http://base.google.com/ns/1.0"`) or Schema.org `DataFeed` / `ItemList` JSON endpoints.
- **Supported Markets:** Explicit storefront/merchant feed markets (`IN`, `US`, `GB`, `DE`, or custom feeds tagged by merchant country).
- **Available Fields:** `id`/`sku`, `title`, `brand`, `gtin`, `mpn`, `price` & `sale_price` (distinguishing original list price from discounted price), `currency_code`, `availability`, `shipping`, `product_type`/`google_product_category`, specifications (`condition`, `material`, `color`, `size`), `image_link`, canonical `link`, and `collected_at`.
- **Review Availability:** None in standard product offer feeds (`unavailable` unless paired with a separate authorized review feed).
- **Price Availability:** High — authoritative merchant list price and sale price in original feed currency.
- **Rate Limits:** Per-domain cap (`30` req/min default) with conditional GET / byte limits and strict XML external-entity protection (`defusedxml` / safe ElementTree without DTD/network resolution).
- **Access Requirements:** Caller-supplied feed URL; authenticated or private feeds require documented feed tokens configured outside agent prompt state.
- **Data Licensing Restrictions:** Subject to individual merchant partner feed agreements; attribution retained per item URL and feed timestamp.

### 4. `shopify_public_catalog` (`ShopifyPublicCatalogSource`)
- **Category Focus:** Direct-to-consumer (DTC) brands, electronics accessories, apparel, home goods, beauty, and specialty general e-commerce storefronts operating Shopify public catalog endpoints (`/products.json`).
- **Supported Markets:** Storefront base currency and localized domain (supports multi-region Shopify stores across `US`, `GB`, `DE`, `IN`, etc.).
- **Available Fields:** Product `title`, `vendor` (`brand`), `product_type` (`category`), `tags`, multi-variant extraction (`ExtractedVariantCandidate` with SKU, price, compare-at original price, option labels, availability), `images`, canonical product URL, and updated timestamps.
- **Review Availability:** None (`products.json` exposes catalog and variant offers only; third-party review widgets require separate licensed API integration and are never scraped past gates).
- **Price Availability:** High — exposes current variant `price` and original `compare_at_price` in the store's native currency when `compare_at_price > price`.
- **Rate Limits:** Strict conservative rate cap (`20` req/min default) with exponential backoff on HTTP `429`.
- **Access Requirements:** Public Shopify storefront `/products.json` endpoint where permitted (`HTTP` method; paginated cleanly within `max_results`).
- **Data Licensing Restrictions:** Public catalog endpoint access must respect store `robots.txt`, non-commercial/competitive-intelligence fair access constraints, and must not target password-protected stores (`/password`).

## 3. Identified Gaps & Roadmap Priorities

1. **Licensed Customer Review Providers:** No third-party licensed review aggregator API (e.g., Trustpilot Business API, Bazaarvoice Partner API, Google Places API) is bundled with live keys out of the box; Schema.org JSON-LD `review[]` remains the primary active text review source until a licensed review key is configured.
2. **Marketplace Catalog APIs (Amazon PA-API / Walmart Affiliate / Flipkart Affiliate):** Excluded from default execution because they require paid affiliate/merchant partner credentials and regional associate tags. Adding an authenticated API connector simply implements `BaseSource` under `backend/app/collectors/sources/`.
3. **Shipping & Tax Granularity:** Most public feeds report list price and optional flat shipping labels rather than cart-level regional VAT/GST calculations; pricing analytics explicitly discloses this limitation.
