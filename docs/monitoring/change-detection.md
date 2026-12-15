# CompeteX AI — Deterministic Change Detection Methodology

## 1. Tracked Change Categories (`backend/app/monitoring/change_detection/`)

- **Pricing (`pricing.py`):**
  - `price_increased`, `price_decreased`, `significant_price_movement` (`>= MONITORING_SIGNIFICANT_PRICE_PCT`, default `10.0%`)
  - `discount_introduced`, `discount_removed`
  - `competitor_price_position_changed` (benchmark rank shift)
  - All monetary deltas use Python `Decimal`; cross-currency comparisons resolve FX exclusively through `BaseExchangeRateProvider`, storing `fx_source`, `exchange_rate_used`, and `exchange_rate_timestamp`. If FX is unavailable, no synthetic rate is applied and the change records `verification_status="unverified"` (`currency_changed_fx_unavailable`).
- **Availability (`availability.py`):**
  - `product_became_available`, `product_became_unavailable`, `availability_status_changed`, `availability_information_disappeared`.
  - **Failure Protection:** Availability and catalog removal detectors never emit transitions when `source_succeeded=False` (temporary HTTP timeouts or 5xx outages never masquerade as stockouts).
- **Product & Catalog (`catalog.py`):**
  - `product_title_changed`, `product_description_changed`, `product_specifications_changed`, `product_variants_changed`.
  - `new_product_discovered`, `product_removed_from_catalog`.
- **Data Quality (`catalog.py`):**
  - `source_stopped_responding`, `observation_became_stale`, `currency_information_missing`, `match_confidence_decreased`, `conflicting_identifiers_detected`.

## 2. Deduplication & History Preservation

- `PriceObservation` rows remain immutable append-only history; monitoring never overwrites past observations.
- Each candidate computes a deterministic SHA-256 `change_fingerprint` enforced via `uq_detected_change_org_fingerprint`, preventing duplicate change records across repeated inspections.
