# Phase 1 — Existing API & Architecture Audit

**Date:** `2026-12-26`
**Repository:** `C:\Users\sugud\OneDrive\Documents\CompeteX`
**Head Baseline:** `main` (`e64f319` + uncommitted Stage 7 advisory remediations & Redis test isolation fix)
**Database Migration Head:** `20261219_0014` (`14` migrations; `20` audited core tables)

---

## 1. Existing Integrations Inventory
| Integration | Location | Status | Notes |
|---|---|---|---|
| **Google Gemini (`GEMINI_API_KEY` / `GOOGLE_API_KEY`)** | `backend/app/agents/llm/provider.py` (`LangChainModelProvider`, `ChatGoogleGenerativeAI`) | **Integrated & Live-Verified** | Default model `gemini-2.5-flash`. Supports structured JSON output, timeouts, retries, token/cost tracking, secret sanitization, and `ObservabilityRegistry.record_ai_call`. Live probe passed `2026-12-26` (`66` tokens, `700 ms`). |
| **OpenAI (`OPENAI_API_KEY`)** | `backend/app/agents/llm/provider.py` (`ChatOpenAI`) | Integrated (Optional) | Secondary LLM provider; preserved untouched. |
| **SerpApi — Google Shopping (`SERPAPI_API_KEY`)** | `backend/app/connectors/adapters/search_shopping.py` (`SerpApiShoppingConnector`) | Integrated (Shopping Only) | Implements `engine=google_shopping` connector for product/price snippets and `account.json` health check. Missing organic search (`engine=google`), branded keyword searches, and ranking snapshot tracking. |
| **DataForSEO / Trustpilot / Yotpo / Bazaarvoice** | `backend/app/connectors/adapters/` | Integrated (Optional) | Commercial connector adapters gated by Fernet vault & `SourcePolicy`. Preserved untouched. |
| **Open Food Facts v3.6 / Shopify / Merchant Feed / JSON-LD** | `backend/app/collectors/` & `connectors/adapters/legacy_bridges.py` | Integrated | Permitted product/price collectors with SHA-256 raw evidence metadata. Preserved untouched. |
| **Frankfurter API v2** | `backend/app/analytics/fx_provider.py` | Integrated | `Decimal` FX conversion with provenance and strict `unavailable` guards. Preserved untouched. |
| **DataImpulse Proxy** | `backend/app/proxy/` | Integrated (Optional) | Configurable residential proxy with credential redaction. Preserved untouched. |
| **AWS Secrets Manager / GCP Secret Manager** | `backend/app/core/secrets.py` (`SecretProvider`) | Integrated (Code) | TTL-cached JSON bundle loader with `env` fallback; Terraform IAM & ECS secret injection already scaffolded. |
| **Tavily API (`TAVILY_API_KEY`)** | *Not present* | **Missing** | Zero existing client, config key, schema, or workflow integration. |
| **Firecrawl API (`FIRECRAWL_API_KEY`)** | *Not present* | **Missing** | Zero existing client, config key, schema, or workflow integration. |
| **NewsAPI (`NEWSAPI_API_KEY`)** | *Not present* | **Missing** | Zero existing client, config key, schema, or workflow integration. |

---

## 2. Current Host Key Presence (Boolean Only — Zero Values Inspected)
- `GEMINI_API_KEY`: **Configured** (`True`)
- `GOOGLE_API_KEY`: Not set (`False`)
- `OPENAI_API_KEY`: **Configured** (`True`)
- `TAVILY_API_KEY`: Not set (`False`)
- `FIRECRAWL_API_KEY`: Not set (`False`)
- `SERPAPI_API_KEY`: Not set (`False`)
- `NEWSAPI_API_KEY`: Not set (`False`)

---

## 3. Existing Reusable Components (Must Reuse — Do Not Duplicate)
- **LLM Abstraction:** `app.agents.llm.provider.LangChainModelProvider` (`generate_structured`, `ModelProviderError`, token accounting, error redaction).
- **Rate Limiting, Retries & Circuit Breaking:** `app.collectors.http.rate_limiter` (`SlidingWindowRateLimiter`, `CircuitBreaker`, `compute_exponential_backoff_with_jitter` with `Retry-After` parsing & equal jitter).
- **SSRF Firewall & Redaction:** `app.connectors.security` (`validate_external_url`, `validate_external_url_sync`, `SSRFBlockedError`, `redact_secrets`, `SecretVault`).
- **Structured Logging & Correlation IDs:** `app.core.logging` (`request_id_ctx`, `trace_id_ctx`, `span_id_ctx`, `redact_sensitive_text`, `JsonLogFormatter`).
- **Metrics & Telemetry:** `app.core.observability.get_observability()` (`record_ai_call`, `record_security_event`, Prometheus `/api/v1/metrics`).
- **Auth, RBAC & Tenant Isolation:** `app.api.deps.CurrentUser`, `DbSession`, `OrganizationMembership` / `OrganizationRole` enforcement pattern (`EnterpriseGovernanceService._require_membership`), HttpOnly cookies + CSRF double-submit middleware (`CSRFProtectionMiddleware`), `RateLimitMiddleware`.
- **Audit Logging:** `app.services.sessions.record_audit_event()` writing to immutable `enterprise_audit_events`.
- **Secret Loading & Config:** `app.core.config.Settings` (`coerce_empty_str_to_none`, `validate_runtime_configuration`) and `app.core.secrets` (`build_secret_provider`, `EnvSecretProvider`, `AwsSecretsManagerProvider`).
- **PDF & Report Exports:** `app.strategic_intelligence.pdf_renderer` (ReportLab multi-section PDF renderer).
- **HITL & Epistemic Taxonomy:** `app.models.autonomous_research.EvidenceClassification` (`OBSERVED_FACT`, `CALCULATED_RESULT`, `ASSUMPTION`, `AI_INTERPRETATION`) and existing Phase 10 approval workflows (remain completely intact).

---

## 4. Duplicate Functionality to Avoid
1. Do **not** replace or bypass `LangChainModelProvider` with a second standalone Gemini client or duplicate retry/token accounting.
2. Do **not** duplicate or break `SerpApiShoppingConnector` (`engine=google_shopping`) inside `UnifiedConnectorRegistry`; instead, create `SerpApiProvider` for Google organic search intelligence sharing the same `SERPAPI_API_KEY` setting.
3. Do **not** create a second SSRF validator, secret vault, logging formatter, PDF renderer, or authentication stack.
4. Do **not** build a standalone frontend app; extend the existing `ResearchWorkspacePage.tsx` with a dedicated `ExternalIntelligencePanel` module reusing existing UI primitives, `apiClient`, and TanStack Query conventions.
5. Do **not** alter existing Alembic migrations `0001`–`0014` or existing tables.

---

## 5. Planned Changes & Additive Architecture
1. **Configuration & Secrets:** Extend `Settings` (`tavily_api_key`, `firecrawl_api_key`, `newsapi_api_key`, provider timeouts, retry/rate caps, Firecrawl domain/depth/page/byte limits, NewsAPI lookback cap, workflow deadline), update `.env.example` with blank placeholders, and add keys to `_RECOMMENDED_SECRET_KEYS` in `app/core/secrets.py`.
2. **Unified Provider Package (`backend/app/providers/`):**
   - `base.py` — Unified status taxonomy (`available`, `configured`, `not_configured`, `unauthorized`, `rate_limited`, `unavailable`, `failed`), typed errors, retry/backoff/jitter + circuit breaker + rate limiter, secret-redacting structured logs with `request_id`/`trace_id`, usage/latency telemetry, SSRF-checked redirect-safe HTTP client.
   - `gemini_provider.py` — Wraps `LangChainModelProvider` for competitor analysis, SWOT, feature comparison, market positioning, research summary, news summary (mandatory URL per item), and strategic recommendations with strict `<untrusted_source_data>` fencing and epistemic classification.
   - `tavily_provider.py` — Web search, competitor/industry/pricing discovery, announcements, extraction, deduplication.
   - `firecrawl_provider.py` — SSRF-guarded scrape/crawl/map, robots respect, domain allow/deny rules, depth/page/size limits, unsafe-redirect blocking, untrusted content sanitization.
   - `serpapi_provider.py` — Google organic search, competitor discovery, branded/product queries, snapshot-only ranking metadata (no fake historical trend from 1 snapshot).
   - `newsapi_provider.py` — Competitor news, announcements, product launches, funding/acquisitions, industry developments, date filtering, deduplication, copyright-safe summaries (no full article bodies), distinct `published_at` vs `collected_at`.
   - `registry.py` — Central `ExternalProviderRegistry` tracking health, usage, and non-secret status snapshots.
   - `workflow.py` — Concurrent org-scoped competitor intelligence pipeline with per-provider timeouts, overall deadline, partial results, cooperative cancellation, idempotency, retries, source attribution, audit logging, and JSON/Markdown/PDF export.
3. **Additive Database Migration (`20261226_0015_five_core_api_intelligence.py`):**
   - `external_research_jobs`
   - `external_research_sources`
   Zero changes to existing tables.
4. **API Endpoints (`backend/app/api/v1/intelligence_providers.py`):**
   - Mounted at `/api/v1/intelligence`: provider status, health check, create/list/detail/cancel/retry/export research jobs, and search ranking snapshot history.
5. **Frontend Integration (`frontend/src/`):**
   - `types/externalIntelligence.ts`, `services/externalIntelligenceService.ts`, `hooks/useExternalIntelligence.ts`, `modules/research/ExternalIntelligencePanel.tsx`, mounted in `ResearchWorkspacePage.tsx`.
6. **Tests & Documentation:**
   - Comprehensive mocked unit/integration tests for all 5 providers + workflow + security/SSRF/redaction/tenant-isolation/cancellation/grounding.
   - Opt-in live integration test suite (`RUN_LIVE_API_TESTS=1`; never reports mocked tests as live).
   - Complete documentation pack `docs/API_INTEGRATION/PHASE_1..PHASE_7`.

---

## 6. Compatibility Risks & Mitigations
| Risk | Mitigation |
|---|---|
| Missing API keys breaking startup or dev health | All 5 keys optional (`None` when blank); startup unaffected; unconfigured providers return `not_configured` honestly. |
| Prompt injection via crawled web pages / snippets / news | Every external text payload is stripped of control characters, length-bounded, and fenced inside explicit untrusted data delimiters with system instructions prohibiting instruction execution. |
| SSRF / redirect bypass via Firecrawl target URLs | Validate initial URL and redirect/sitemap links via `validate_external_url()` (DNS + private/link-local/metadata/internal-hostname block + optional domain allowlist/denylist). |
| Breaking existing `integrity_audit` or `test_database.py` table expectations | Existing `20` tables and `0001`–`0014` remain untouched; new migration `0015` adds only 2 new tables; verify full `171+` regression suite and update `conftest.py` `TRUNCATE` list cleanly. |
| Secret leakage in logs, API responses, or frontend bundle | Credentials strictly server-side; `redact_secrets()` + `redact_sensitive_text()` sanitize all provider errors/URLs; frontend receives status booleans and metadata only. |
| NewsAPI licensing / copyright | Never store or display full article bodies; persist headline, source, URL, `published_at`, `collected_at`, and truncated description only; attach article URL to every Gemini summary. |
| SerpApi single-snapshot misrepresentation | Explicitly mark ranking responses `is_historical_trend: false` unless >= 2 distinct timestamped snapshots exist for the same `(organization_id, query, url)`. |
