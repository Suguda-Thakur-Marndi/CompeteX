# Product & Price Data Schema (Phase 2)

## Core Entities

### `research_sources`
Stores registered data acquisition connectors (`open_food_facts`, `permitted_jsonld`), supported ISO countries, supported collection methods (`api`, `http`, `browser`), and last successful collection timestamp.

### `competitors`
Organization-scoped merchants, brands, or storefronts observed during collection (`name`, `slug`, `domain`, `website_url`, `source_key`), linked optionally to a `Market`.

### `products` & `product_variants`
Normalized product intelligence records unique per `(organization_id, source_id, external_id)`:
- Core identity: `title`, `brand`, `description`, `product_url`, `image_urls`, `category`, `model_number`, `sku`, `gtin`
- Metadata: `specifications` (JSON), `availability`, `data_quality_status` (`valid`, `partial`, `invalid`), `source_url`, `collected_at` (UTC), `raw_attributes` (JSON preserving original source payload)
- Variants (`product_variants`): `sku`, `gtin`, `title`, `attributes`, `availability`, `variant_url`

### `price_observations` (Append-Only Historical Ledger)
Every price capture inserts an immutable `PriceObservation` row without updating previous records:
- Monetary values: `price_amount` (`NUMERIC(14, 4)`), `original_price_amount` (`NUMERIC(14, 4)`), `currency_code` (`ISO 4217`)
- Normalization state: `normalized_currency_code`, `normalized_price_amount`, `exchange_rate_used`, `exchange_rate_timestamp`, `conversion_status` (`native` or `unavailable` when no FX provider is configured)
- Context: `is_discounted`, `tax_included` (`null` unless explicitly stated by source), `shipping_info`, `availability`, `data_quality_status`, `source_url`, `observed_at` (UTC), `created_at` (UTC)

### `raw_evidence_metadata`
Stores references (`storage_backend`, `storage_uri`, `content_type`, `byte_size`, `sha256_checksum`, `http_status`, `extraction_status`, `captured_at`) pointing to raw payloads stored outside PostgreSQL under `EVIDENCE_STORAGE_DIR`.

### `collection_jobs` & `collection_errors`
Durable job state machine (`pending`, `queued`, `running`, `completed`, `partially_completed`, `failed`, `cancelled`) with `idempotency_key`, attempt tracking, progress counters, and per-stage structured error logs.
