# Research Quality, Verification & Anti-Hallucination Controls

## Quality Assurance Rules (`nodes/quality.py`)

The Quality Assurance Agent runs deterministic audits across all collected artifacts before Market Analysis:
1. **Source Attribution:** Every competitor, product, price, review, and insight must carry a valid `http`/`https` `source_url` and link to persisted `ResearchEvidenceReference` / `RawEvidenceMetadata` records. Items without attribution are assigned `rejected`.
2. **Product Matching Guardrails (`nodes/matching.py`):**
   - Exact `matched` status requires hard identifier alignment (`gtin`, `sku`, or `model_number` + `brand`).
   - Name-only similarity without matching hardware/catalog identifiers is automatically downgraded to `possible_match` / `needs_review` with confidence capped at `0.65`.
   - Any exact match lacking identifier evidence is `rejected` by QA.
3. **Price & Currency Integrity:**
   - Currencies are never converted using hardcoded FX rates (`conversion_status="unavailable"` is preserved honestly when cross-currency).
   - Negative, malformed, or unattributed prices are flagged `rejected`.
4. **Duplicate, Staleness & Conflict Detection:**
   - Duplicate competitor domains and duplicate `(source_key, external_id)` products are flagged `needs_review`.
   - Observations older than `AGENT_STALE_OBSERVATION_DAYS` (default `30`) are flagged `needs_review`.
   - Different brands observed for the same GTIN trigger `CONFLICTING_BRAND_FOR_GTIN`.

## Review Data Honesty (`nodes/reviews.py`)

- When configured sources (`open_food_facts`, or `permitted_jsonld` without Schema.org `review`/`aggregateRating`) return zero customer review records, Review Intelligence reports `availability_status="unavailable"` with zero synthetic reviews and zero LLM-invented complaints.
- When real Schema.org `aggregateRating` is present without review texts, status is `partial` and only numeric rating telemetry is reported.

## Fact vs Interpretation Separation (`nodes/market.py`)

- `MarketInsight` stores `measured_facts` and `interpretations` as separate arrays.
- Insights referencing `rejected` entities or claiming unverified market share percentages are stripped by post-LLM validation guards.
- When collection jobs fail partially alongside valid extractions, `ResearchExecution` finishes as `partially_completed` with explicit error summaries.
