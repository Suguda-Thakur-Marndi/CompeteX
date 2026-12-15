# CompeteX AI — Phase 6 Implementation Plan

## Strategic Intelligence, Executive Reports & Competitor Strategy Recommendations

**Status:** Audit Complete · Implementation Plan Ready (Awaiting Section 8+ Confirmation)  
**Audit Date:** 2026-12-15  
**Base Platform:** Phases 1–5.1 (`20261214_0001` through `20261214_0005`)

> [!WARNING]
> **Specification Truncation Notice:** The Phase 6 Master Implementation Prompt supplied in this session truncated mid-sentence at the end of **Section 7 (Module E — Customer Needs and Opportunity Intelligence)**:
> `If there are insufficient authorized reviews, return an honest insufficient-data`
>
> Sections 8+ (Strategic Recommendation Engine scoring/persistence details, Executive Report exports/formats, exact Phase 6 database table specs, exact `/api/v1` endpoints, frontend routes, testing matrix, and documentation checklist) were not included in the received prompt. In accordance with Section 2 (`Do not begin large-scale implementation until the architecture audit is complete`), this plan completes the full repository audit, specifies Modules A–E cleanly, proposes well-scoped architecture for Recommendation & Executive Reporting layers, and pauses before coding so the remaining Phase 6 requirements can be confirmed or supplied.

---

## 1. Repository & Architecture Audit (Phases 1–5.1)

### 1.1 Existing Architecture Summary

| Phase | Scope | Key Backend Components | Key Frontend / Infra Components | Migration |
| :--- | :--- | :--- | :--- | :--- |
| **Phase 1** | SaaS Foundation & Multi-Tenancy | `app/core/*`, `app/models/{user,organization,membership,market,research_project}.py`, JWT auth + RBAC (`OWNER`/`ADMIN`/`MEMBER`/`VIEWER`) | React 18 + Vite + Tailwind dark Observatory UI (`AppLayout.tsx`, `AuthLayout.tsx`, `ProtectedRoute`, `LoginPage`, `RegisterPage`, `DashboardPage`, `SettingsPage`, `GlobalMarketsPage`) | `20261214_0001_initial_foundation.py` |
| **Phase 2** | Global Data Acquisition | `ResearchSource`, `Competitor`, `Product`, `ProductVariant`, `PriceObservation`, `CollectionJob`, `RawEvidenceMetadata`, Proxy & Connector registry, async `job_manager` | `DataSourcesPage`, `ProductsPage`, `CompetitorsPage`, background job manager with PostgreSQL + Redis | `20261214_0002_phase2_data_acquisition.py` |
| **Phase 3** | Autonomous Multi-Agent Research | `app/agents/graph.py` (`StateGraph` + checkpointer), `ResearchState`, 8 agent nodes (`planner`, `discovery`, `product`, parallel `pricing` + `reviews`, `matching`, `quality`, conditional retry -> `market`, `persist`), `ResearchExecutionManager` | `ResearchWorkspacePage`, `ResearchHistoryPage`, live SSE/polling agent activity & evidence views | `20261214_0003_phase3_agent_research.py` |
| **Phase 4** | Competitive Intelligence & Analytics | `app/analytics/*` (`PricingAnalyticsService`, `CompetitorBenchmarkingService`, `ReviewAnalyticsService`, `ProductComparisonService`, `OpportunityDetectionEngine`, `DataQualityFramework`, `AnalyticsMaterializer`, `BaseExchangeRateProvider`), `/api/v1/analytics/*` | `PriceIntelligencePage`, `ReviewIntelligencePage`, `MarketOpportunitiesPage`, `AiInsightsPage`, `CompetitorsPage`, `ProductIntelligencePage` | `20261214_0004_phase4_analytics.py` |
| **Phase 5 & 5.1** | Continuous Monitoring, Alerts & Automated Research | `app/monitoring/*` (`MonitoringManager`, `change_detection/`, `alerts/engine.py`, `research_triggers.py`), `app/notifications/*`, `/api/v1/{monitoring,changes,alerts,notifications}`, distributed PG locks + Redis worker hooks | `MonitoringCenterPage`, `MonitoringDetailPage`, `ChangeIntelligencePage`, `AlertCenterPage`, `NotificationSettingsPage` | `20261214_0005_phase5_monitoring.py` |

### 1.2 Verified Infrastructure & Worker Lifecycle

`backend/app/main.py` manages three coordinated background workers in FastAPI `lifespan`:
1. `job_manager` (`app/jobs/manager.py`) — Phase 2 collection execution.
2. `research_manager` (`app/jobs/research_manager.py`) — Phase 3 LangGraph research execution, with a scheduler tick hook.
3. `monitoring_manager` (`app/monitoring/manager.py`) — Phase 5 continuous monitoring scheduler & worker (`research_manager.add_scheduler_hook(monitoring_manager.run_scheduler_tick)`).

All API routers (15 v1 modules) mount via `backend/app/api/v1/router.py` under `/api/v1`, enforce `CurrentUser`, resolve organization access via `require_organization_membership(...)` / `AnalyticsService._resolve_org(...)`, validate date ranges, and return standard errors registered via `register_exception_handlers(app)`.

---

## 2. Reusable Components & Audit Findings

Phase 6 **must compose** existing Phase 2–5 deterministic logic and data models rather than reimplementing collectors, analytics math, or monitoring detectors.

### 2.1 Directly Reusable Backend Components

1. **FX & Currency Normalization (`app/analytics/fx_provider.py`, `app/analytics/common.py`)**
   - `build_exchange_rate_provider(settings, redis_client=...)` supplies `BaseExchangeRateProvider` with Redis caching, rate provenance (`fx_source`, `rate_timestamp`, `is_available`), and no hardcoded rates.
   - `ensure_utc`, `classify_freshness`, `decimal_mean`, `decimal_median`, and `build_validated_match_groups` enforce `Decimal` math, UTC normalization, and connected `ProductMatchResult` equivalence groups (`validation_status == "matched"`, excluding `qa_status == "rejected"`).
2. **Pricing Analytics (`app/analytics/pricing.py`)**
   - `PricingAnalyticsService.compute_pricing_analytics(...)` returns per-product min/max/avg/median/range/discount/movement, zero-price vs missing-price accounting, FX quotes used, and validated `competitor_differences` and `country_differences`.
   - `PricingAnalyticsService.compute_pricing_history(...)` returns chronological observations plus a daily normalized basket pricing index.
3. **Competitor Benchmarking (`app/analytics/benchmarking.py`)**
   - `CompetitorBenchmarkingService.compute_benchmarks(...)` aggregates per-competitor catalog breadth, category set, variant counts, spec completeness, availability rate, rating averages, historical price change counts, dominant-currency price positioning rank (`lowest_observed`, `mid_range`, `highest_observed`, `single_competitor`), freshness, and country coverage.
4. **Product Feature Comparison (`app/analytics/comparison.py`)**
   - `ProductComparisonService.compute_comparisons(...)` groups products strictly by validated matches or explicit IDs, extracts specifications, features, ratings, warranty (`extract_warranty_info`), variants, and latest prices, and classifies attributes into `shared`, `differs`, `partial_missing`, or `all_missing`.
5. **Review Intelligence (`app/analytics/reviews.py`)**
   - `ReviewAnalyticsService.compute_review_analytics(...)` extracts authorized Schema.org `review` / `aggregateRating` observations from `Product.raw_attributes`, classifies sentiment (`positive`/`neutral`/`negative`), classifies 8 deterministic topics (`battery_life`, `build_quality`, `pricing`, `performance`, `customer_support`, `delivery`, `packaging`, `durability`), detects repeated complaints (`negative_count >= 2`) and feature requests (`_FEATURE_REQUEST_RE`), and explicitly emits `availability_status` (`available`, `partial`, `unavailable`) without fabricating reviews.
6. **Opportunity & Data Quality Frameworks (`app/analytics/opportunities.py`, `app/analytics/data_quality.py`, `app/analytics/materializer.py`)**
   - `OpportunityDetectionEngine` produces supply-side gap signals with `OPPORTUNITY_LIMITATIONS_NOTE`.
   - `DataQualityFramework` computes auditable 5-factor trust scores (`SourceReliability`, `FreshnessRatio`, `MetadataCompleteness`, `MatchConfidence`, `ConflictFreeRatio`) and source conflict audits.
   - `AnalyticsMaterializer` refreshes Phase 4 snapshot tables (`PricingAnalyticsSnapshot`, `CompetitorBenchmark`, `ReviewTopic`, `ProductFeatureComparison`, `MarketOpportunity`, `IntelligenceInsight`) atomically.
7. **Continuous Monitoring Signals (`app/models/monitoring.py`)**
   - `DetectedChange` (with `change_category`, `change_type`, `severity`, `previous_value`, `new_value`, `absolute_diff`, `percentage_diff`, FX provenance, `evidence_ref`, `confidence`, `verification_status`) and `AlertEvent` provide chronological competitor strategy shifts without rescanning raw HTML.
8. **AI Provider & Evidence Grounding (`app/agents/llm/provider.py`, `app/agents/nodes/market.py`)**
   - Structured output invocation (`invoke_structured_model`) with token/cost tracking, retry/timeout bounds, unsupported market-share regex filtering (`_UNSUPPORTED_SHARE_RE`), and strict ID/URL grounding (`valid_product_ids`, `valid_price_ids`, `valid_evidence_urls`).

### 2.2 Gaps Identified During Audit (Requiring Phase 6 Solutions)

| Audit Area | Current Phase 4/5 Behavior | Phase 6 Requirement Gap |
| :--- | :--- | :--- |
| **Competitor Strengths & Weaknesses (Module B)** | `CompetitorBenchmarkingService` computes flat descriptive metrics (`catalog_breadth`, `avg_price`, `spec_completeness_ratio`) sorted by breadth. | Must generate structured **Strengths** and **Weaknesses** backed by explicit evidence, distinguish missing data from weakness, guard against equating small sample catalogs with small businesses, normalize rating context by source/scale, and never penalize scores arbitrarily for missing data. |
| **Pricing Strategy (Module C)** | `PricingAnalyticsService` calculates price stats, diffs, and basket index, without volatility/stability metrics or actionable pricing posture recommendations. | Must add price volatility/stability over historical windows, discount cadence/size anomaly detection, regional price spread synthesis, and 7 bounded strategy posture types (with hard guard forbidding numerical price targets without sufficient comparable evidence and never auto-repricing). |
| **Product Feature States (Module D)** | `ProductComparisonService` collapses unprovided fields into `"missing"` (`_classify_row_values`). | Must introduce **tri-state feature classification** (`present`, `explicitly_absent`, `unknown_not_observed`) across specifications, materials, dimensions, compatibility, accessories, warranty, descriptions, availability, and reviews, respecting `ProductMatchResult` equivalence confidence. |
| **Customer Needs Aggregation (Module E)** | `ReviewAnalyticsService` emits flat topic counts, feature-request excerpts, and `availability_status` (`available`/`partial`/`unavailable`). | Must aggregate customer needs (quality issues, shipping, packaging, compatibility, expectations, unmet needs), redact/omit personal customer info, expose sample-size thresholds, and return an explicit `insufficient_data` state when review counts fail minimum statistical/evidence criteria. |
| **Cross-Phase Signal Synthesis (Module A)** | Phase 4 analytics and Phase 5 `DetectedChange` live in separate queries. | Phase 6 `StrategicIntelligenceEngine` must fuse verified Phase 4 snapshots/metrics with Phase 5 verified `DetectedChange` strategy shifts and Phase 4 `DataQualityFramework` caveats. |
| **Frontend Structure** | `AppLayout.tsx` has `Observatory`, `Intelligence Modules`, `Monitoring & Alerts`, `Administration`. `InsightsModule.tsx` renders flat `IntelligenceInsight` cards. | Needs integrated Strategic Intelligence / Strategy Recommendations / Executive Reports navigation and panels using existing `PageHeader`, `StatCard`, `StatusBadge`, `LoadingState`, `ErrorBanner`, `EmptyState`, `Tabs`, and `Table` components in dark Observatory styling. |

---

## 3. Proposed Phase 6 Backend Architecture (`backend/app/strategic_intelligence/`)

Create a focused, cleanly factored package matching the Phase 6 specification:

```text
backend/app/strategic_intelligence/
├── __init__.py
├── schemas.py                 # Typed Pydantic v2 DTOs (tri-state features, evidence items, confidence breakdown, strategies, reports)
├── evidence.py                # Immutable EvidenceReference builder linking Product / PriceObservation / DetectedChange / URLs / timestamps
├── confidence.py              # Deterministic evidence-backed confidence & limitation calculator (missing data reduces certainty, never competitor strength)
├── competitor_analysis.py     # Module B: Competitor Strengths & Weaknesses analyzer
├── pricing_strategy.py        # Module C: Historical volatility, discount behavior & bounded pricing strategy engine
├── product_positioning.py     # Module D: Tri-state Product Positioning & Feature Gap analyzer
├── customer_opportunity.py    # Module E: Verified review needs, complaint aggregation & insufficient-data handling
├── market_opportunity.py      # Composes OpportunityDetectionEngine + regional/availability gaps + Phase 5 catalog shifts
├── recommendation_engine.py   # Synthesizes Modules B–E + Market Opportunities into prioritized, non-automated strategic actions
├── engine.py                  # Top-level deterministic StrategicIntelligenceEngine orchestrator
├── interpreter.py             # Bounded AI interpretation layer (MarketAnalysisAgent / Pydantic structured narration over verified facts only)
├── report_generator.py        # Executive Report builder (structured JSON + printable Markdown/HTML executive briefs — scope pending Section 8+)
└── service.py                 # FastAPI/Celery-ready tenant-isolated application service + RBAC checks
```

### 3.1 Core Guarantees Across All Modules

1. **Deterministic Foundation First:** All calculations (spread percentages, volatility / standard deviation or coefficient of variation in `Decimal`, discount frequency, tri-state matrices, complaint frequencies, confidence components) run deterministically in Python over PostgreSQL data before any LLM call occurs.
2. **Mandatory Result Provenance:** Every strategic output carries:
   - `source_attribution` (connectors/URLs/IDs used)
   - `methodology` (explicit human-readable formula)
   - `limitations` (sample-size, currency, unmatched-SKU, and missing-data caveats)
   - `observation_window` (`earliest_observed_at`, `latest_observed_at`, `data_freshness`)
   - `confidence` (`score`, deterministic breakdown, and `insufficient_evidence` flags)
3. **Hard Restrictions:**
   - **Never** compute or claim market share, sales volume, unit demand, revenue, or profitability unless an authorized source explicitly provides verified external figures.
   - **Never** treat missing attributes or smaller scraped samples as proof of a competitor weakness or feature absence.
   - **Never** mutate prices or external storefront settings.

---

## 4. Detailed Module Designs (Sections 3–7)

### 4.1 Module A — `engine.py`, `evidence.py`, `confidence.py`, `schemas.py`

- **`EvidenceItem` Schema (`schemas.py` / `evidence.py`):**
  - `entity_type` (`"product"`, `"price_observation"`, `"product_match"`, `"detected_change"`, `"review_observation"`, `"source_url"`)
  - `entity_id` (UUID or deterministic string)
  - `source_url`, `source_key`, `observed_at` (UTC), `confidence`
- **`ConfidenceAssessment` (`confidence.py`):**
  - Evaluates sample count, match validation status (`MATCHED` vs unverified), freshness ratio (`<= 7d` fresh, `<= stale_days` aging, `> stale_days` stale), source count, and presence of conflicting price/spec records.
  - Emits explicit `confidence_tier` (`high`, `medium`, `low`, `insufficient`) and human-readable `limiting_factors`.
- **`StrategicIntelligenceEngine` (`engine.py`):**
  - Runs Modules B–E + `market_opportunity.py` + `DataQualityFramework` + recent `DetectedChange` query (bounded time window, e.g., 30/90 days) in a coordinated async pass without duplicating underlying queries unnecessarily.

### 4.2 Module B — Competitor Strengths & Weaknesses (`competitor_analysis.py`)

Consumes `CompetitorBenchmarkingService`, `PricingAnalyticsService`, `ReviewAnalyticsService`, `ProductComparisonService`, `Product.specifications` / `raw_attributes` (shipping metadata when present), and verified Phase 5 `DetectedChange` rows.

- **Measured Indicators Analyzed:**
  1. Observed catalog breadth & category coverage (`catalog_breadth`, `categories_count`).
  2. Price competitiveness **strictly within validated `ProductMatchResult` groups and normalized currency** (never comparing unmatched SKUs or mixing un-converted currencies).
  3. Discount frequency & depth (from historical `PriceObservation.original_price_amount` + `pricing.discount_introduced`/`removed` `DetectedChange` events).
  4. Availability rate (`in_stock / avail_known_count` + historical `availability` changes).
  5. Product feature & spec coverage (observed keys present vs spec richness).
  6. Verified customer review quality & recurring complaint counts — annotated with `(source_key, rating_scale, review_count)` so 5-star storefront reviews are never conflated blindly with different rating scales.
  7. Shipping information when explicitly observed in `raw_attributes`/`specifications`.
  8. Regional presence (`countries_covered`) and recent competitive velocity (`DetectedChange` counts).
- **Strength / Weakness Rules & Guardrails:**
  - **Strength** requires positive verified comparative evidence (e.g., lowest verified price within a `MATCHED` peer group with comparable currency; `>= 90%` in-stock across `>= N` observed listings; higher verified rating `>= X` with comparable scale & minimum sample count `>= 5`; broad category coverage with explicit caveat that this reflects collected catalog only).
  - **Weakness** requires affirmative comparative deficit or negative evidence (e.g., significantly higher price on an identical `MATCHED` item; `>= 2` verified customer complaints on the same product topic; repeated verified stockouts on matched products; absent country listing only when competitor has verified multi-market catalog presence).
  - **Explicit Guardrails:**
    - If an indicator has `unknown` / insufficient observations (e.g., `avail_known_count == 0`, `rating_count == 0`, `unmatched_only`), record it under `unobserved_indicators` / `data_gaps`, **never** under `weaknesses`.
    - Do **not** compute a composite numeric "competitor weakness penalty" when fields are missing.
    - Explicitly attach a `sample_scope_disclaimer` to catalog-breadth strengths (`"Reflects observed listings in authorized sources; does not measure total offline/untracked assortment or revenue."`).

### 4.3 Module C — Intelligent Pricing Strategy (`pricing_strategy.py`)

Consumes `PricingAnalyticsService` summaries + chronological `PriceObservation` series + `BaseExchangeRateProvider` + `DetectedChange` (`change_category == "pricing"`).

- **Deterministic Calculations (`Decimal`):**
  1. Current comparison price vs validated match cohort (min, median, max, spread %, rank).
  2. Historical price trend over configured window (7d / 30d / 90d net change %, direction `rising`/`falling`/`stable`/`insufficient_history`).
  3. Discount behavior: observed discount percentage, discount frequency ratio across `PriceObservation` history, largest observed discount.
  4. Price volatility & stability: coefficient of variation (`stddev / mean`) and count of distinct price transitions (`>= 2` observations required; otherwise `volatility_status = "insufficient_history"`).
  5. Regional price differences across countries (converted with FX provenance recorded: `fx_source`, `exchange_rate_used`, `exchange_rate_timestamp`).
- **Supported Strategy Postures (Non-Autonomous, Advisory Only):**
  - `maintain_current_pricing` — price aligned within tolerance of verified median and stable history.
  - `consider_price_reduction` — verified matched product is significantly above peer median/lowest without offsetting verified spec/warranty/rating advantage.
  - `consider_price_increase` — verified matched product is priced substantially below all comparable in-stock competitors or competitors recently raised prices cleanly.
  - `introduce_promotional_campaign` — competitors show frequent verified discounting (`discount_frequency` high) or short-term promo pressure in `DetectedChange`.
  - `review_regional_pricing` — FX-normalized cross-country dispersion exceeds threshold across active markets.
  - `investigate_high_competitor_price` — outlier high competitor price (`>= +25%` or stockout distortion); flag for verification before acting.
  - `investigate_large_discount` — sudden deep discount (`>= 25%` off `original_price_amount` or sudden drop) indicating clearance, promo, or source anomaly.
- **Target Price Restriction:**
  - `suggested_price_band` (`low`, `high`, `currency`) is populated **only** when `matched_peer_count >= 2`, FX conversion is verified (or same currency), and price data is not `stale`; otherwise explicitly `None` with `target_omitted_reason`.

### 4.4 Module D — Product Positioning & Feature Gap Analysis (`product_positioning.py`)

Extends `ProductComparisonService` while preserving its Phase 4 API untouched.

- **Tri-State Attribute Resolution (`present` | `explicitly_absent` | `unknown_not_observed`):**
  - Analyzes core identifiers, specifications, features, materials, dimensions, compatibility, included accessories, warranty info, normalized description tokens, availability, and verified review pros/cons.
  - Classification logic:
    - `present`: non-empty verified attribute/feature (`value` recorded).
    - `explicitly_absent`: field explicitly negated by source metadata (e.g., boolean `False`, `"none"`, `"no"`, `"not included"`, `"absent"`, `"unsupported"`, `"n/a - not supported"` inside structured specs/raw attributes) OR verified out-of-stock/no-warranty flag where schema declares `"no warranty"`.
    - `unknown_not_observed`: `None`, omitted key, blank string, or uncollected specification — **never** marked as `explicitly_absent` and never claimed as proof a feature does not exist.
- **Equivalence Confidence Gate:**
  - Cross-product positioning claims distinguish **high-confidence matches** (`GTIN`/`UPC`/`EAN`/`model_number` match or high-confidence `ProductMatchResult`) vs **lower-confidence / category-level comparisons**, blocking strong parity/deficit claims when `confidence_score < threshold`.
- **Positioning Recommendation Types:**
  - `highlight_existing_advantage` (unique or superior verified present attribute/rating)
  - `address_explicit_feature_gap` (attribute `explicitly_absent` while verified competitors have `present`)
  - `clarify_product_description` (attribute `unknown_not_observed` / missing in own catalog metadata while peers document it)
  - `evaluate_complementary_bundle` (accessories `present` on peer offerings)
  - `investigate_recurring_complaint` (links Module E verified negative review topics to the specific product match)

### 4.5 Module E — Customer Needs & Opportunity Intelligence (`customer_opportunity.py`)

Consumes `ReviewAnalyticsService` (`raw_attributes.review`, `aggregateRating`) and extends topic/need granularity deterministically.

- **Expanded Need & Complaint Categories (Deterministic Keyword/Pattern Rules + Rating Grounding):**
  - Reuses the 8 Phase 4 topics (`battery_life`, `build_quality`, `pricing`, `performance`, `customer_support`, `delivery`, `packaging`, `durability`) and adds deterministic extractors for:
    - `compatibility` (`compatible`, `adapter`, `fit`, `connector`, `works with`, `unsupported`)
    - `shipping_fulfillment` (shipping delays, damaged-in-transit vs delivery speed)
    - `packaging` & `expectations_vs_reality` (`not as described`, `smaller than`, `misleading`, `expected`)
  - Segregates findings into: `recurring_complaints`, `positive_experiences`, `feature_requests`, `unmet_needs`.
- **Privacy & Redaction:**
  - Never returns `author` emails, usernames, profile URLs, or personal identifiers in Module E summaries; sanitizes excerpt strings if PII patterns (email/phone) appear.
- **Minimum Sample & Honest `insufficient_data` State:**
  - Configurable threshold (`MIN_VERIFIED_REVIEWS_FOR_NEEDS_INSIGHT`, e.g., `3` text reviews for trend claims; `0` reviews -> `unavailable`, `< threshold` text reviews or ratings-only -> `insufficient_data` / `partial`).
  - Explicitly distinguishes **raw statistical counts & ratings** from **optional AI narrative summary** (`summary_source = "deterministic" | "ai_grounded_summary"`), and always emits `sample_size_limitation` (`"Sample reflects N collected reviews from configured sources; does not represent all buyers."`).

---

## 5. Planned Recommendation, Executive Reporting, DB, API & AI Integration (Subject to Section 8+ Spec)

Because the prompt cut off after Section 7, the following items represent the planned architecture aligned with Phases 1–5 conventions and will be finalized once Sections 8+ are provided:

### 5.1 AI Integration Strategy (Grounded Interpretation Layer)

- Extend `MarketAnalysisAgent` (`backend/app/agents/nodes/market.py`) or add a dedicated Phase 6 `StrategicInterpreter` in `app/strategic_intelligence/interpreter.py` reusing `invoke_structured_model`.
- **Pattern:** `Verified PostgreSQL Observations` -> `StrategicIntelligenceEngine` (100% deterministic metrics, evidence IDs, limitations) -> LLM receives **only** structured verified payloads and generates executive narrative / explanation of deterministic findings -> Pydantic validation verifies every cited `product_id`, `competitor_id`, `change_id`, `opportunity_id`, and `evidence_url` exists in the verified input set (dropping hallucinated references automatically, just like `run_market_node`).
- Works cleanly with **OpenAI or Gemini** via configured `Settings`, and degrades gracefully (deterministic-only mode) if no valid LLM API key is configured.

### 5.2 Database & Migration Plan (Tentative Pending Section 8+)

Create `backend/app/models/strategic_intelligence.py` and Alembic migration `20261215_0006_phase6_strategic_intelligence.py` (strictly additive; no edits to `0001`–`0005`), indexed by `organization_id`, timestamps, and entity FKs:
- `StrategicAnalysisRun` — snapshot of a strategic synthesis run (scope filters, window, status, confidence overview, limitations, methodology).
- `CompetitorStrategyProfile` — persisted Module B strengths/weaknesses/unobserved gaps with evidence refs.
- `PricingStrategyRecommendation` — persisted Module C pricing postures, historical metrics, FX provenance, confidence, limitations.
- `ProductPositioningAnalysis` — persisted Module D tri-state matrices & positioning recommendations.
- `StrategicRecommendation` — unified prioritized business actions (horizon, impact tier, priority score based purely on verified evidence strength — never fabricated ROI/revenue, workflow status e.g. `open` / `reviewed` / `accepted` / `dismissed`).
- `ExecutiveReport` — generated executive report snapshot (title, reporting period, executive summary, sections JSON, methodology, limitations, export format metadata).

*(Alternative check once Section 8+ arrives: confirm exact entity names, report export formats such as JSON/Markdown/HTML/PDF, and whether customer needs opportunities should be stored in `MarketOpportunity` or a dedicated `CustomerNeedOpportunity` table.)*

### 5.3 API Endpoints Plan (`/api/v1/strategic-intelligence/...`)

All endpoints tenant-isolated via `CurrentUser` + `require_organization_membership`, paginated (`limit`, `offset`), date-range validated, and RBAC-protected (`VIEWER` read-only, `MEMBER+` trigger generation/status actions):
- `POST /api/v1/strategic-intelligence/refresh` (background strategic synthesis / optional AI interpretation)
- `GET /api/v1/strategic-intelligence/overview`
- `GET /api/v1/strategic-intelligence/competitors` (Module B profiles)
- `GET /api/v1/strategic-intelligence/pricing-strategies` (Module C postures)
- `GET /api/v1/strategic-intelligence/product-positioning` (Module D tri-state matrices)
- `GET /api/v1/strategic-intelligence/customer-needs` (Module E verified review needs / honest insufficient-data state)
- `GET /api/v1/strategic-intelligence/recommendations` & `PATCH /api/v1/strategic-intelligence/recommendations/{id}` (triage/status)
- `GET /api/v1/strategic-intelligence/reports`, `POST /api/v1/strategic-intelligence/reports`, `GET /api/v1/strategic-intelligence/reports/{id}`, `GET /api/v1/strategic-intelligence/reports/{id}/export`

### 5.4 Frontend Integration Plan (Observatory UI)

Extend `frontend/src/layouts/AppLayout.tsx` and `frontend/src/App.tsx` cleanly without changing Phase 1–5 routes:
- Add a **"Strategic Decision Support"** (or **"Strategy & Reports"**) navigation group in `AppLayout.tsx`:
  - `/strategy` — Strategic Overview, Competitor Strengths/Weaknesses, Pricing Strategy Postures, Tri-State Product Positioning Matrix, Customer Needs & Limitations.
  - `/recommendations` — Evidence-backed Prioritized Recommendations with confidence breakdown, limitations drawer, supporting observations links, and review status actions.
  - `/reports` & `/reports/:id` — Executive Strategy Reports builder, viewer, and clean export (Markdown/HTML print view).
- Reuse `PageHeader`, `StatCard`, `StatusBadge`, `LoadingState`, `ErrorBanner`, `EmptyState`, `Tabs`, `Select`, `Table`, and React Query hooks (`hooks/useStrategicIntelligence.ts`) + typed interfaces (`types/strategicIntelligence.ts`).

---

## 6. Testing Strategy

1. **Unit & Deterministic Logic Tests (`backend/tests/test_phase6_*.py`):**
   - Competitor analysis never converts missing price/rating/availability into weaknesses; catalog breadth always attaches sample disclaimer.
   - Pricing strategy `Decimal` volatility, FX provenance preservation, and omission of numerical targets when peer count < 2 or data is stale.
   - Tri-state feature matrix distinguishes `"present"`, `"explicitly_absent"`, and `"unknown_not_observed"`.
   - Customer needs returns honest `unavailable` / `insufficient_data` when authorized review count < threshold and strips author PII.
   - Recommendation & confidence scoring remain invariant against fabricated demand/market-share claims (`_UNSUPPORTED_SHARE_RE` / guard tests).
2. **AI Grounding & Failure Tests:**
   - Mocked structured LLM outputs verify cited ID/URL filtering and graceful deterministic fallback when LLM credentials are missing/fail.
3. **Database, Migration, Auth & Multi-Tenant Isolation Tests:**
   - Alembic upgrade (`0006`) + downgrade clean; Org A cannot view, modify, or export Org B strategies/recommendations/reports; `VIEWER` role blocked from mutating endpoints (`403`).
4. **Frontend Tests (Vitest + Testing Library + TypeScript + ESLint + Build):**
   - Loading, empty, insufficient-data, error, filter, recommendation status update, and report export states with mocked API responses (zero hardcoded sample recommendations or prices).
5. **Regression Gates:**
   - Full Phase 1–5 backend (`pytest -v`, `ruff check`, `ruff format --check`) and frontend (`typecheck`, `lint`, `test`, `build`) remain green.

---

## 7. Risks, Dependencies & Open Questions

| Risk / Dependency | Impact | Mitigation |
| :--- | :--- | :--- |
| **Truncated Phase 6 Spec (Sections 8+)** | Exact entity names, report export formats (PDF vs Markdown/HTML/JSON), specific endpoint URLs, and frontend route names may differ from defaults above. | Pause coding now after plan publication and request Sections 8+ from user. |
| **Sparse Live Review / Spec Sources** | Many public catalogs (e.g., Shopify JSON, Open Food Facts) lack individual written customer reviews or structured accessories fields. | Implement strict `insufficient_data` / `unknown_not_observed` states and realistic controlled fixtures for automated testing; never fabricate reviews or claim live review verification where unsupported. |
| **Currency & Match Coverage** | Cross-competitor pricing strategy depends on validated `ProductMatchResult` edges and live/cached FX rates (`Frankfurter` / configured provider). | Fall back safely to single-currency / per-product historical trends when matches or FX quotes are unavailable, flagging exact limitations. |
| **LLM Provider Availability** | OpenAI/Gemini credentials may be absent or fail at runtime (observed during Phase 5.1 audit). | Keep all strategic analytics 100% deterministic and functional without an LLM; treat AI narrative enrichment as optional & gracefully degradable. |
| **Accidental Demand / Share Hallucination** | LLMs frequently extrapolate unit sales, market share, or ROI. | Enforce strict schema constraints, prompt rules, regex/validator rejection of unsupported financial/share claims, and mandatory evidence references. |
