# Phase 4 — Unified Competitor Intelligence Workflow

## 1. End-to-End Execution Pipeline (`CompetitorIntelligenceWorkflow`)
1. **Organization Access & RBAC:** Verifies organization existence and membership (`viewer` rejected with `403` for launching, retrying, cancelling, or running live provider probes; cross-tenant reads/exports rejected with `403`).
2. **Idempotent Job Creation:** Persists `external_research_jobs` record honoring `(organization_id, idempotency_key)` uniqueness and emits `external_intelligence_job_created` to immutable `enterprise_audit_events`.
3. **Stage 1 — Concurrent Discovery (`asyncio.gather`):** Runs `TavilyProvider.discover_competitors()` and `SerpApiProvider.discover_competitors()` concurrently under per-provider timeouts (`INTELLIGENCE_PROVIDER_TIMEOUT_SECONDS`). Unconfigured providers record `not_configured` honestly and continue.
4. **Stage 2 — Concurrent Crawl & News (`asyncio.gather`):**
   - Selects up to 3 unique target domains (prioritizing user-supplied `competitor_urls`, then top shallow discovered URLs) and scrapes via SSRF-guarded `FirecrawlProvider.scrape_page()`.
   - Monitors competitor/industry news via `NewsApiProvider.search_news()`.
5. **Stage 3 — Normalization, Deduplication & Persistence:** Canonicalizes URLs, deduplicates across providers while preserving richer content and publication dates, computes `content_sha256`, and stores attributed rows in `external_research_sources`.
6. **Stage 4 — Grounded Gemini Synthesis & News Summaries:**
   - Skips LLM invocation when zero evidence was collected (`insufficient_evidence: true`).
   - Wraps all collected records inside `<untrusted_source_data>` XML delimiters with prompt-injection neutralizing sanitization.
   - Strips any hallucinated `source_urls` not present in collected evidence and downgrades uncited `verified_fact` claims to `ai_interpretation`.
   - Generates copyright-safe 1-sentence news summaries preserving exact `url`, `source_publisher`, `published_at`, and `collected_at`.
7. **Stage 5 — Honest Status Resolution & Audit:**
   - `completed`: All requested providers succeeded without warnings.
   - `partial_success`: At least one source/provider succeeded, while others were `not_configured`, timed out, rate-limited, or failed (`missing_providers` and `warnings` explicitly populated).
   - `failed`: Zero providers succeeded and zero sources were collected.
   - Emits `external_intelligence_job_finished` audit event.
8. **Exports & Search History:** Reuses existing ReportLab `_NumberedCanvas` PDF chrome (`GET /api/v1/intelligence/research/{job_id}/export?format=json|markdown|pdf`). `GET /api/v1/intelligence/search-history` returns `is_historical_trend: false` whenever fewer than 2 distinct collection timestamps exist for a `(query, url)` pair.

## 2. Database Migration (`20261226_0015`)
Additive migration only (`down_revision = "20261219_0014"`):
- `external_research_jobs`: org-scoped lifecycle, options, progress, provider statuses, missing providers, warnings, grounded analysis JSON, timestamps, and check constraints.
- `external_research_sources`: org-scoped FK (`ON DELETE CASCADE`) to jobs, deduplication unique constraint `(job_id, canonical_url_hash, provider_name, source_type)`, URL, publisher, competitor label, search query, rank position, snippet, sanitized content, `content_sha256`, distinct `published_at` and `collected_at`.
Zero existing tables or historical migrations `0001`–`0014` were altered.
