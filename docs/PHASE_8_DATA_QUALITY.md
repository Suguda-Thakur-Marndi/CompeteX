# CompeteX AI — Phase 8 Data Quality, Normalization & Entity Resolution

## 1. Epistemic Provenance Origins (`ProvenanceOrigin`)

Every ingested datum retains explicit provenance distinction without overwriting raw provider observations:
- `directly_observed` — Direct public structured Schema.org / JSON-LD extraction
- `provider_supplied` — Third-party API providers (Open Food Facts, SerpApi, DataForSEO, Trustpilot, Bazaarvoice, Frankfurter v2)
- `merchant_submitted` — Merchant catalogs & authorized feeds (Shopify `/products.json`, Google Merchant XML/CSV/JSON, Yotpo)
- `normalized` — Standardized representation preserving `_phase8_original` snapshot inside `raw_attributes`
- `calculated` / `ai_interpreted` — Downstream Phase 4–7 deterministic calculations & bounded narratives

---

## 2. Deterministic Normalization Methodology

- **Prices:** Parsed via Phase 2 `CurrencyNormalizer.parse_decimal_amount` + `resolve_currency_code` and quantized under ISO-4217 minor-unit conventions via `round_monetary_amount`. Historical `PriceObservation` rows remain append-only (`record_price_observation`). FX conversions strictly reuse Phase 6.1 Frankfurter API v2.
- **Reviews:** Persisted in `review_observations` with explicit `text_access_permitted` and `is_aggregate_only` flags. When a provider restricts individual review text (e.g., Trustpilot `401/403` without individual text entitlement), `review_text` remains `None` and aggregate scores are marked `is_aggregate_only=True`.

---

## 3. Cross-Source Entity Resolution (`CrossSourceEntityResolver`)

Product matching inspects normalized GTIN/EAN/UPC, Brand, Model Number, SKU, overlapping `specifications`, and token Jaccard similarity:

| Classification | Deterministic Rule | Human Review Required |
|---|---|---|
| `EXACT_MATCH` | Identical non-empty GTIN without brand contradiction (`0.90–0.98`) | Supported (`approved`/`rejected`) |
| `STRONG_MATCH` | Matching Brand + Model or SKU with zero conflicts (`0.88`) | Supported |
| `POSSIBLE_MATCH` | Brand+title support (`>= 0.40`) or title Jaccard `>= 0.65` with zero GTIN conflict | **Mandatory** (`auto_merge_blocked=True`) |
| `UNVERIFIED` | Weak/insufficient identifier evidence | Rejected from match groups |
| `REJECTED` | Conflicting GTINs or conflicting Brand+Model across candidates (`0.10`) | Excluded from equivalence |

Human approvals (`review_status="approved"`) propagate cleanly into `build_validated_match_groups()`. Conflicting attribute values (e.g., mismatched voltage or price across sources) are preserved verbatim in `conflicts`.

---

## 4. Granular Coverage & Availability (`GlobalDataQualityService`)

Rather than hiding missing data behind a single opaque score, `/api/v1/connectors/coverage` computes and exposes per-market (`IN`, `US`, `GB`, `DE`), per-provider, per-category, per-merchant, and per-product coverage alongside component ratios (`source_reliability`, `observation_freshness`, `metadata_completeness`, `match_confidence`, `conflict_free_ratio`), `duplicate_gtin_rate`, `sync_failure_rate`, explicit `AvailabilityState` (`AVAILABLE`, `PARTIALLY_AVAILABLE`, `INSUFFICIENT_DATA`, `UNAVAILABLE`, `STALE`, `PERMISSION_REQUIRED`), and itemized `missing_data_explanations`.
