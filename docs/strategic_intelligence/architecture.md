# Phase 6: Strategic Intelligence, Recommendations & Executive Reports Architecture

Phase 6 transforms verified observations (Phases 2–5) into evidence-backed strategic decision support.

## Core Pipeline

```text
Verified Observations (Products, Prices, ProductMatchResult, DetectedChanges, Reviews)
    │
    ▼
Deterministic Phase 4 Analytics + Phase 5 Change Signals
    │
    ▼
StrategicIntelligenceEngine (backend/app/strategic_intelligence/engine.py)
  ├── Module B: CompetitorStrategyAnalyzer (strengths, weaknesses, unobserved_indicators)
  ├── Module C: PricingStrategyAnalyzer (Decimal volatility, trend, discount cadence, 7 postures)
  ├── Module D: ProductPositioningAnalyzer (tri-state matrix: present / explicitly_absent / unknown_not_observed)
  ├── Module E: CustomerNeedsAnalyzer (needs/complaints, PII redaction, insufficient_data threshold)
  └── MarketOpportunitySynthesizer (Phase 4 gaps + Phase 5 verified shifts)
    │
    ▼
StrategicRecommendationEngine (priority-scored, non-autonomous triage workflow)
    │
    ▼
StrategicInterpreter (Optional bounded LLM narration grounded exclusively in deterministic IDs/facts)
    │
    ▼
ExecutiveReportGenerator + ExecutivePdfRenderer (JSON sections + Markdown + HTML + paginated PDF exports)
```

## Non-Inference & Integrity Guardrails

1. **Missing Data Is Never a Weakness:** `CompetitorStrategyAnalyzer` separates omitted source fields into `unobserved_indicators`. A small catalog sample carries an explicit caveat and never downgrades competitor scores.
2. **Tri-State Product Attributes:** `ProductPositioningAnalyzer` classifies every specification or feature into `present`, `explicitly_absent` (only when explicitly negated by metadata), or `unknown_not_observed`.
3. **Target Price Restrictions:** `PricingStrategyAnalyzer` omits numerical `suggested_price_low`/`suggested_price_high` bands unless `>= 2` validated matched peers exist with non-stale data and verified currency normalization.
4. **Honest Customer Review Threshold:** `CustomerNeedsAnalyzer` enforces `STRATEGIC_MIN_REVIEWS_THRESHOLD` (default `3`), redacts author PII, and emits `unavailable` or `insufficient_data` rather than fabricating customer feedback.
5. **No Unsupported Economic Claims:** `StrategicInterpreter` rejects narratives containing speculative market share, unit sales, estimated revenue, or ROI claims via `_UNSUPPORTED_CLAIM_RE` and falls back to 100% deterministic summaries when AI credentials are unavailable.
