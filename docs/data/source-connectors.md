# Source Connectors & Collection Permissions

## Connector Contract (`BaseSource`)

All connectors implement `backend/app/collectors/sources/base_source.py` and register in `SourceRegistry`:
- `source_key`, `source_name`, `source_type`, `base_url`
- `supported_markets`, `supported_methods`, `requires_proxy`, `permissions_notes`
- `validate_configuration(request)`
- `discover_products(...)`
- `extract_product(...)`
- `extract_prices(...)`
- `collect(...)`

## Registered Connectors (Phase 2)

### 1. `open_food_facts` — Open Food Facts & Open Prices API
- **Type:** `api` (`CollectionMethod.API`)
- **Base URLs:** `https://prices.openfoodfacts.org` (Open Prices v1) and `https://world.openfoodfacts.org` (Open Food Facts Product v2)
- **License & Permissions:** Open Database License (ODbL). Public read endpoints require a descriptive `User-Agent` header (`COLLECTION_USER_AGENT`) and polite request pacing (`COLLECTION_RATE_LIMIT_SECONDS`).
- **Supported Initial Markets:** `IN` (INR), `US` (USD), `GB` (GBP), `DE` (EUR)
- **Capabilities:**
  - Barcode lookup (`8`–`14` digit GTIN/EAN/UPC) via Open Food Facts v2 `/api/v2/product/{code}.json` + Open Prices `/api/v1/prices`
  - Product keyword search via Open Prices `/api/v1/products?product_name__like=...`
  - Currency-scoped recent price feed via Open Prices `/api/v1/prices?currency=...`
- **Known Source Limitations:**
  - Product-name search on `world.openfoodfacts.org/api/v2/search` requires an authenticated Open Food Facts account due to anti-scraper restrictions, so keyword & currency discovery routes through the unauthenticated Open Prices API (`prices.openfoodfacts.org/api/v1/`).
  - Crowdsourced grocery records may omit `brand`, `description`, or `specifications`; missing fields remain `null`.

### 2. `permitted_jsonld` — Permitted Structured Webpage (JSON-LD)
- **Type:** `feed` (`CollectionMethod.HTTP` or `CollectionMethod.BROWSER` via Playwright)
- **Permissions:** Runs only against explicit caller-supplied `target_url` values where automated access is permitted. Never performs CAPTCHA bypass, login bypass, or stealth evasion.
- **Capabilities:** Extracts Schema.org `Product`, `Offer`, `AggregateOffer`, `@graph` JSON-LD blocks, `featureList`, `warranty`, `review[]`, `aggregateRating`, and explicit OpenGraph product tags.

### 3. `merchant_product_feed` — Merchant Product Catalog Feed (XML / DataFeed JSON)
- **Type:** `feed` (`CollectionMethod.HTTP`)
- **Permissions:** Reads caller-supplied permitted RSS 2.0 / Atom Google Merchant feeds (`xmlns:g="http://base.google.com/ns/1.0"`) and Schema.org `DataFeed` JSON catalogs. Uses hardened XML parsing with DTD/network entities disallowed.
- **Capabilities:** Extracts product ID/SKU, title, brand, GTIN, MPN, list `price` and discounted `sale_price` in native currency, availability, shipping descriptions, specs, and canonical URLs.

### 4. `shopify_public_catalog` — Official Shopify Public Catalog (`/products.json`)
- **Type:** `api` (`CollectionMethod.API` / `CollectionMethod.HTTP`)
- **Permissions:** Reads public Shopify storefront `/products.json` feeds at a conservative rate limit (`20` req/min) where public access is permitted; refuses password-gated storefronts and backs off cleanly on HTTP `429`.
- **Capabilities:** Extracts normalized products, `ExtractedVariantCandidate` variant rows (`sku`, `price`, `compare_at_price`, option combinations, `in_stock`), product images, tags, and vendor/brand metadata.
