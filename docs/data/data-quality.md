# Data Quality, Normalization & Validation

## Validation Pipeline

Before any record is persisted to PostgreSQL, `CollectionManager` applies deterministic normalization and validation:

### 1. Product Normalization & Validation (`ProductNormalizer`, `ProductValidator`)
- Cleans whitespace without inventing missing `brand`, `description`, `sku`, or `model_number` fields (`null` is preserved).
- Normalizes `gtin` to valid 8/12/13/14-digit strings when supplied.
- Enforces required `source_key`, `external_id`, non-empty `title`, valid `http`/`https` `product_url` & `source_url`, and timezone-aware UTC `collected_at`.
- Assigns `DataQualityStatus`:
  - `valid`: All required fields, brand, and at least one valid price observation are present.
  - `partial`: Core identity/URL/timestamp are valid, but optional attributes (such as `brand` or `prices`) are absent.
  - `invalid`: Missing required identifiers, invalid URL, or non-UTC timestamp (persisted to `collection_errors`, never written as a product).

### 2. Country & Currency Normalization (`CurrencyNormalizer`, `PriceValidator`)
- Initially supports `IN` (`INR`, `en-IN`), `US` (`USD`, `en-US`), `GB` (`GBP`, `en-GB`), and `DE` (`EUR`, `de-DE`), extensible via the `markets` table.
- Parses locale-aware formatting (`1,299.99`, `1.299,95`, `1,25,000.50`) using `Decimal` quantized to 4 decimal places.
- Rejects negative prices, malformed numbers, invalid 3-letter ISO currency codes, and missing `source_url` or UTC `observed_at`.
- Never hardcodes exchange rates and never assumes `tax_included`; when target market currency differs and no FX provider is configured, original currency is retained and `conversion_status` is set to `"unavailable"`.

### 3. Evidence Validation (`EvidenceValidator`)
- Verifies valid `source_url`, `source_key`, UTC `captured_at`, `extraction_status`, and non-empty payload bytes before saving to external storage and recording `SHA-256` metadata.
