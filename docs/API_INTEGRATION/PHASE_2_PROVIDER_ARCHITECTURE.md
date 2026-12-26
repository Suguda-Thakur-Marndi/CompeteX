# Phase 2 — Unified Provider Architecture

**Package:** `backend/app/providers/`

## 1. Module Structure
| Module | Responsibility |
|---|---|
| `base.py` | `ProviderName`, `ProviderStatus`, `ProviderError`, `NormalizedSourceRecord`, `ProviderHealthSnapshot`, `ProviderMetricsTracker`, `canonicalize_url()`, `deduplicate_sources()`, `sanitize_untrusted_text()`, `fence_untrusted_sources()`, and `BaseExternalProvider`. |
| `gemini_provider.py` | Wraps existing `app.agents.llm.provider.LangChainModelProvider` (`GEMINI_API_KEY` / `GOOGLE_API_KEY`, default `gemini-2.5-flash`). Generates grounded competitor profiles, SWOT, feature comparisons, market positioning, strategic recommendations, and copyright-safe news summaries. |
| `tavily_provider.py` | Async REST integration for Tavily `/search` & `/extract` with depth (`basic`/`advanced`), result caps, publication date parsing, and metadata-preserving deduplication. |
| `firecrawl_provider.py` | Async REST integration for Firecrawl `/scrape`, `/map`, and `/crawl` with SSRF firewall checks (`validate_external_url`), domain allow/deny lists, robots respect, max depth/page/byte limits, and redirect `sourceURL` re-validation. |
| `serpapi_provider.py` | Async REST integration for SerpApi Google organic search (`engine=google`), competitor discovery, branded keyword snapshots (`is_historical_trend: false` on single snapshots), and `/account.json` health probes. Complements (does not replace) existing `SerpApiShoppingConnector`. |
| `newsapi_provider.py` | Async REST integration for NewsAPI `/everything` with date-range filtering, deduplication, copyright-safe description truncation (never stores full copyrighted article bodies), and strict separation of `published_at` vs `collected_at`. |
| `registry.py` | Process-wide `ExternalProviderRegistry` singleton exposing non-secret status snapshots and per-provider health probes. |
| `workflow.py` | `CompetitorIntelligenceWorkflow` orchestrating concurrent 5-API research jobs, persistence, retries, cancellation, audit logging, and JSON/Markdown/PDF export. |

## 2. Resilience, Telemetry & Error Taxonomy
- **Provider States:** `available`, `configured`, `not_configured`, `unauthorized`, `rate_limited`, `unavailable`, `failed`.
- **Timeouts:** Separate connect (`EXTERNAL_API_CONNECT_TIMEOUT_SECONDS`, default `8.0s`) and read (`EXTERNAL_API_READ_TIMEOUT_SECONDS`, default `20.0s`) timeouts via `httpx.Timeout`.
- **Retries:** Reuses `compute_exponential_backoff_with_jitter()` honoring `Retry-After` headers and equal jitter for transient errors (`429`, `502`, `503`, `504`, timeout, transport error). Permanent errors (`400`, `401`, `403`, `404`, `422`, `SSRF_URL_BLOCKED`, `DOMAIN_DENIED`, malformed JSON, unexpected redirects) are **never** retried.
- **Rate Limiting & Circuit Breaker:** Per-provider `SlidingWindowRateLimiter` and `CircuitBreaker` (reused from `app.collectors.http.rate_limiter`).
- **Redirects:** `follow_redirects=False` on all provider JSON API requests; Firecrawl additionally re-validates returned canonical/redirected `sourceURL` through `validate_external_url`.
- **Logging & Tracing:** Structured JSON logs carry `request_id` and `trace_id` from contextvars and scrub API keys via `redact_secrets()` + `redact_sensitive_text()`.
- **Deduplication:** `canonicalize_url()` strips `utm_*`, `gclid`, `fbclid`, `mc_cid`, `mc_eid`, and `ref`, normalizes scheme/host/default port/query order, and `deduplicate_sources()` merges winning rich content with non-null `published_at`, lowest `rank_position`, and metadata rather than discarding real dates.
