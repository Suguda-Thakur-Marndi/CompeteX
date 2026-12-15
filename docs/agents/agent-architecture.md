# CompeteX AI — Agent Architecture (Phase 3)

## Overview

Phase 3 adds a bounded autonomous multi-agent intelligence layer orchestrated by **LangGraph** (`StateGraph`) on top of the Phase 1 multi-tenant SaaS foundation and Phase 2 global data acquisition pipeline.

Agents never fabricate product records, competitor websites, prices, or customer reviews. Every claim is grounded in Phase 2 `CollectionManager` extractions, `RawEvidenceMetadata` files, and immutable `PriceObservation` records.

## Agents & Responsibilities

| Agent | Node | Responsibilities | Structured Output Schema |
| --- | --- | --- | --- |
| **Research Planner Agent** | `planner` | Interprets objective, checks configured markets and active Phase 2 sources, maps bounded collection tasks, flags unsupported data types/countries. | `PlannerLLMResponse` -> `ResearchPlan` |
| **Competitor Discovery Agent** | `discovery` | Executes discovery collection tasks, extracts real observed brands/stores/domains, deduplicates, scores confidence strictly over observed evidence. | `CompetitorDiscoveryLLMOutput` -> `CompetitorCandidate[]` |
| **Product Intelligence Agent** | `product` | Runs product collection tasks through Phase 2 normalization (`ProductNormalizer`, `ProductValidator`), summarizes specifications, GTIN/EAN/UPC/SKU/model coverage, and variants. | `ProductIntelligenceLLMOutput` -> `ExtractedProductSummary[]` |
| **Pricing Intelligence Agent** | `pricing` | Reads append-only `PriceObservation` history preserving original currencies, detects >=20% price swings in the same currency, summarizes regional pricing without hardcoded FX rates. | `PricingIntelligenceLLMOutput` -> `MarketPriceSnapshot[]`, `PriceAnomalyFlag[]` |
| **Review Intelligence Agent** | `reviews` | Checks authorized review capabilities & embedded Schema.org `review`/`aggregateRating` metadata. Reports `unavailable` honestly when no review source exists; never generates synthetic reviews. | `ReviewLLMAnalysis` -> `ReviewIntelligenceOutput` |
| **Product Matching Agent** | `matching` | Compares cross-competitor products via GTIN/SKU/model/brand/specs with title similarity as supporting signal only; downgrades name-only matches. | `ProductMatchingLLMOutput` -> `ProductMatchAssessment[]` |
| **Quality Assurance Agent** | `quality` | Audits source URLs, identifier rules, price validity, duplicates, staleness, and GTIN/brand conflicts; assigns `verified`, `needs_review`, `rejected`, or `incomplete`; triggers bounded retry when eligible. | `QualityAssuranceLLMOutput` -> `QualityAssuranceAssessment` |
| **Market Analysis Agent** | `market` | Synthesizes verified competitors, pricing, specs, available reviews, and positioning gaps; separates `measured_facts` from `interpretations`; rejects unverified market-share claims. | `MarketAnalysisOutput` -> `MarketInsightCandidate[]` |

## Layering & Persistence

- `backend/app/agents/state.py`: Typed `ResearchState` with parallel-safe reducers (`operator.add`, `_dedup_append`, `_merge_dicts`).
- `backend/app/agents/graph.py`: Compiles `StateGraph(ResearchState)` with conditional routing, parallel branches, node retry policies, and `AsyncPostgresSaver` checkpointing.
- `backend/app/models/agent_research.py`: Stores `research_executions`, `research_plans`, `agent_runs`, `agent_execution_events`, `discovered_competitors`, `product_match_results`, `market_insights`, and `research_evidence_references`.
- **Zero Duplicate Storage**: Collected products, variants, historical prices, and raw evidence bytes remain in Phase 2 tables (`products`, `price_observations`, `raw_evidence_metadata`) and external storage (`EVIDENCE_STORAGE_DIR`).
