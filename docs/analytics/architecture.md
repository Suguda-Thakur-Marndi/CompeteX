# CompeteX AI — Phase 4 Competitive Intelligence & Analytics Architecture

## 1. Design Principles

Phase 4 transforms persisted, validated Phase 1–3 research observations into deterministic, auditable competitive intelligence:

- **Deterministic Calculations Over LLM Arithmetic:** Every monetary summary, discount percentage, normalized price index, sentiment distribution, topic frequency, missing-spec flag, and trust score is computed deterministically using Python `Decimal` and UTC timestamps in `app/analytics/`.
- **Strict Provenance & Zero Fabrication:** Missing observations stay missing (`null` / `"missing"` / `"unavailable"`); zero prices (`0.00`) are separated from missing prices; synthetic reviews or hardcoded FX rates are strictly prohibited.
- **Validated Match Enforcement:** Cross-competitor and cross-country price spreads and side-by-side comparisons operate strictly on validated `ProductMatchResult` equivalence groups (GTIN/SKU/model-verified) or caller-selected product IDs.

## 2. Analytics Services (`backend/app/analytics/`)

| Module | Class / Component | Core Calculations |
| --- | --- | --- |
| `fx_provider.py` | `BaseExchangeRateProvider`, `ConfiguredExchangeRateProvider`, `FrankfurterExchangeRateProvider`, `CompositeExchangeRateProvider`, `DisabledExchangeRateProvider` | Supplies conversion rates with `fx_source` and `rate_timestamp`. Supports env `FX_RATES_JSON` and live ECB reference rates via Frankfurter (`https://api.frankfurter.dev/v1/latest`) with Redis/memory TTL cache. Returns `is_available=False` when offline or disabled rather than guessing a rate. |
| `pricing.py` | `PricingAnalyticsService` | Computes current/min/max/mean/median/range/discount%/movement% per product in native currency plus optional FX conversion; computes normalized equal-weight Historical Pricing Index (`Base = 100.0000`, `100 * mean(p_{i,t} / p_{i,0})`); calculates competitor & country differentials across matched equivalence groups. |
| `benchmarking.py` | `CompetitorBenchmarkingService` | Evaluates competitor catalog breadth, variant coverage, specification completeness ratio, observed rating average, regional presence, availability health, and comparable price positioning rank without inferring unit sales or market share. |
| `reviews.py` | `ReviewAnalyticsService` | Analyzes persisted Schema.org `review` / `aggregateRating` observations into `available` / `partial` / `unavailable` status, sentiment breakdown, 8 deterministic topics (`battery_life`, `build_quality`, `pricing`, `performance`, `customer_support`, `delivery`, `packaging`, `durability`), repeated complaints (`>= 2` negative mentions), feature requests, rating histogram, daily sentiment trend, and competitor comparisons. |
| `comparison.py` | `ProductComparisonService` | Builds aligned side-by-side comparison matrices (brand, model, SKU/GTIN, specs, variants, features, ratings, warranty, latest price) flagging missing fields explicitly as `"missing"`. |
| `opportunities.py` | `OpportunityDetectionEngine` | Detects 5 deterministic gap types (`repeated_negative_topic`, `price_dispersion`, `availability_gap`, `missing_product_feature`, `regional_catalog_gap`) with evidence URLs, freshness classification, confidence score, and explicit non-demand limitation disclosures. |
| `data_quality.py` | `DataQualityFramework` | Computes composite trust score `0.25*SourceReliability + 0.25*FreshnessRatio + 0.20*MetadataCompleteness + 0.15*MatchConfidence + 0.15*ConflictFreeRatio`, tracks stale/missing/conflicting GTIN records, and classifies tier (`high`, `moderate`, `low`, `insufficient`). |
| `materializer.py` | `AnalyticsMaterializer` | Refreshes persisted Phase 4 tables (`pricing_analytics_snapshots`, `competitor_benchmarks`, `review_topics`, `product_feature_comparisons`, `market_opportunities`, `intelligence_insights`) cleanly after autonomous research completion or via `POST /api/v1/analytics/refresh`. |

## 3. Extended AI Intelligence Layer

The `Market Analysis Agent` (`app/agents/nodes/market.py`, `app/agents/prompts/market.py`) merges verified Phase 3 observations with deterministic Phase 4 summaries (`pricing`, `benchmarks`, `reviews`, `opportunities`, `quality`) prior to invoking the configured Gemini or OpenAI structured-output provider. Every persisted insight strictly separates:

- `measured_facts`: verifiable counts, observed monetary amounts, currencies, and ratings
- `interpretations`: positioning hypotheses or gap rationale
- `supporting_evidence_refs` and `evidence_urls`: real collected URLs, product IDs, and price observation IDs
- `data_limitations` and `generated_at`: explicit caveats (sample sizes, missing reviews, FX availability, non-inference of demand/market share)

## 4. Database Persistence & API Surface

- Migration `20261214_0004_phase4_analytics.py` creates all 6 materialized tables (`pricing_analytics_snapshots`, `competitor_benchmarks`, `review_topics`, `product_feature_comparisons`, `market_opportunities`, `intelligence_insights`) and extends `market_insights` with `evidence_urls`, `data_limitations`, and `generated_at`, indexed by `(organization_id, ...)`.
- All `/api/v1/analytics/*` endpoints enforce `require_org_role` tenant isolation, validate date ranges and filters, support pagination (`limit`, `offset`), and return methodology + limitation metadata alongside records.
