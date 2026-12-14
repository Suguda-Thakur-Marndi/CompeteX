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
- **Capabilities:** Extracts Schema.org `Product`, `Offer`, `AggregateOffer`, `@graph` JSON-LD blocks, and explicit OpenGraph product tags.
