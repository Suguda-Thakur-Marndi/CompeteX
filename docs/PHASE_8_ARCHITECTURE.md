# CompeteX AI — Phase 8 Architecture
## Global Data Intelligence & Multi-Source Connector Ecosystem

**Migration Head:** `20261217_0010_phase8_connector_ecosystem.py` (Parent: `20261217_0009`)

---

## 1. Architectural Overview

Phase 8 unifies multi-source competitive acquisition, governance, normalization, cross-source product entity resolution, and data coverage telemetry under `backend/app/connectors/` while reusing Phases 1–7 infrastructure:

```
   Licensed / Public Providers & Phase 2 Collectors
  (OFF v3.6, Shopify, Merchant Feeds XML/CSV, JSON-LD,
   SerpApi, DataForSEO, Trustpilot, Yotpo, Bazaarvoice, Frankfurter v2)
                          │
                          ▼
        backend/app/connectors/governance.py & security.py
   (SourceGovernanceEngine + Fernet SecretVault + DNS/IP SSRF Firewall)
                          │
                          ▼
        backend/app/connectors/sync_service.py & registry.py
    (Lifecycle Verification, Redis Cancel, Idempotency, Freshness SLA)
                          │
              ┌───────────┴───────────┐
              ▼                       ▼
     normalization.py         entity_resolution.py
  (Decimal ISO-4217 &         (EXACT_MATCH .. REJECTED +
   Consent-Gated Reviews)      Human Review Workflow)
              │                       │
              └───────────┬───────────┘
                          ▼
        backend/app/connectors/quality.py & Phases 3–7
    (Coverage Matrix · Agent Tools · Phase 4–7 Analytics & Baselines)
```

---

## 2. Backend Modules (`backend/app/connectors/`)

- **`contracts.py`:** Defines `ConnectorCategory`, strict `ConnectorLifecycleState` (`NOT_CONFIGURED`..`ACTIVE`..`ERROR`), `MatchClassification` (`EXACT_MATCH`, `STRONG_MATCH`, `POSSIBLE_MATCH`, `UNVERIFIED`, `REJECTED`), `AvailabilityState` (`AVAILABLE`, `PARTIALLY_AVAILABLE`, `INSUFFICIENT_DATA`, `UNAVAILABLE`, `STALE`, `PERMISSION_REQUIRED`), `ProvenanceOrigin`, and `ConnectorAdapter` ABC.
- **`security.py`:** Implements `SecretVault` (HKDF/SHA-256 key derivation + `cryptography.fernet.Fernet` encryption for tenant credentials), `SecretVault.build_hint`, `redact_secrets()`, DNS/IP `validate_external_url()` SSRF firewall blocking private/loopback/metadata/disallowed-domain URLs, and `extract_source_http_status()`.
- **`governance.py`:** `SourceGovernanceEngine` verifies `enabled`, `SourcePolicy.permission_granted`, encrypted credentials, allowed domains/countries/categories, and prohibits CAPTCHA/paywall bypasses or proxy tools (`DataImpulse`/`FoxyProxy`) acting as data sources.
- **`adapters/`:**
  - `legacy_bridges.py`: `OpenFoodFactsConnector`, `ShopifyCatalogConnector`, `MerchantFeedConnector` (RSS/Atom/XML/JSON + safe CSV parsing with XXE/size guards), `PermittedJsonLdConnector`, and `FrankfurterCurrencyGeoConnector` (metadata bridge reusing `FrankfurterExchangeRateProvider`).
  - `search_shopping.py`: `SerpApiShoppingConnector` and `DataForSEOShoppingConnector`.
  - `review_providers.py`: `TrustpilotLicensedConnector`, `YotpoMerchantConnector`, and `BazaarvoiceMerchantConnector`.
- **`registry.py`:** `UnifiedConnectorRegistry` merges static descriptors with persisted configuration/health records; **never marks a connector `ACTIVE` without a verified passing `ConnectorHealthCheck`**.
- **`normalization.py`:** Wraps Phase 2 `ProductNormalizer` & `CurrencyNormalizer` (`parse_decimal_amount`, `resolve_currency_code`) preserving raw provider snapshots alongside ISO-4217 rounded `Decimal` amounts and stripping non-permitted review text.
- **`entity_resolution.py`:** `CrossSourceEntityResolver` classifies cross-source pairs using GTIN, Brand, SKU, model number, specification overlap, and bounded title similarity without auto-merging title matches or erasing conflicting values.
- **`sync_service.py` & `service.py`:** Reuses `CollectionJob`, `EvidenceStorage`, `ProxyManager`, Redis cancellation (`CANCEL_KEY_PREFIX`), append-only `PriceObservation`, `ReviewObservation`, and `AlertEvent` / `NotificationDispatcher` on failure.

---

## 3. PostgreSQL Schema (`20261217_0010`)

Nine additive tables + `markets.supported_languages` JSON column (`IN`, `US`, `GB`, `DE` seeded with languages & timezones):
- `connector_registry`
- `connector_configurations` (ciphertext `encrypted_credentials`, masked `credential_hint`)
- `source_policies`
- `connector_health_checks`
- `connector_sync_runs` & `connector_sync_events` (linked to `collection_jobs`)
- `market_source_coverage`
- `product_match_reviews`
- `review_observations`

---

## 4. Observatory Frontend & Phase 3–7 Integration

- Routes in `App.tsx` & `AppLayout.tsx`: `/connectors`, `/connectors/:id`, `/data-coverage`, `/product-matching`.
- Phase 3 agents discover only permitted active configurations via `list_permitted_org_connectors()`.
- Phase 4 `build_validated_match_groups()` merges human-approved `ProductMatchReview` pairs cleanly for downstream pricing, benchmarking, strategic intelligence (Phase 6), and future simulation baselines (Phase 7) without altering historical snapshots.
- Phase 4 `ReviewAnalyticsService` reads permitted `ReviewObservation` records honoring `text_access_permitted` boundaries.
