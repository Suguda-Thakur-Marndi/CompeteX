# Phase 6 — Test Report (Five Core External APIs)

**Date:** `2026-12-26`

## 1. Test Suites Executed
| Suite / Check | Exact Command / Scope | Result | Exit Code |
|---|---|---|---|
| **Ruff Format Check** | `ruff format --check app tests alembic/versions/20261217_0012..20261226_0015` | **`358 files already formatted`** | `0` |
| **Ruff Lint** | `ruff check app tests alembic/versions/20261217_0012..20261226_0015` | **`All checks passed!`** | `0` |
| **Provider Unit Tests + Opt-In Live Gemini Probe + Offline Backend Regression** | `pytest tests/test_five_core_api_providers.py -k "not test_unified_workflow_partial_failure" tests/test_agent_model_provider.py tests/test_phase8_connectors_and_security.py tests/test_phase13_final_advisories.py tests/test_phase13_1_unblock_hardening.py tests/test_phase12_stages1_2_7_8_infra.py tests/test_phase9_forecasting_unit.py tests/test_phase7_simulation.py tests/test_playwright_live.py -v` (`RUN_LIVE_API_TESTS=1`) | **`41 passed, 0 failed, 1 deselected, 1 warning`** (`17.86s`) | `0` |
| **Frontend TypeScript** | `npm run typecheck` (`tsc -b --noEmit`) | Zero errors | `0` |
| **Frontend ESLint** | `npm run lint` (`eslint .`) | Zero errors | `0` |
| **Frontend Vitest** | `npm test -- --run` (includes new `externalIntelligence.test.tsx` `2/2`) | **`11/11` files, `53/53` tests passed** (`35.59s`) | `0` |
| **Frontend Production Build** | `npm run build` (`tsc -b && vite build`) | Built cleanly (`3.33s`; `index-HkGC5NS-.js` `160.77 kB` / `52.14 kB` gzip) | `0` |
| **Live 5-API End-to-End Pipeline (`2026-12-27`)** | Concurrent `Tavily` + `SerpApi` → `Firecrawl v2` (`map_site` + `scrape_page`) → `NewsAPI` → dedup → `Gemini` synthesis + news summaries | **`PASS` (`LIVE_PIPELINE_EXIT=0`)**: `tavily=2`, `serpapi=2` (`is_historical_trend=false`), `firecrawl_v2_map_links=2`, `firecrawl_v2_scrape_chars=959`, `newsapi=2`, `deduped=7`, `gemini_llm_called=true` (`2209` tokens, `1` profile, `2` news summaries, honest `insufficient_evidence=true` on sparse input) | `0` |
| **Frontend (`2026-12-27` rerun)** | `typecheck`, `lint`, `vitest`, `vite build` | `TSC_EXIT=0`, `ESLINT_EXIT=0`, **`11/11` files / `53/53` tests (`9.87s`, zero `app.test.tsx` warnings)**, `BUILD_EXIT=0` (`1.05s`, `index-B1D_yTXD.js` `160.77 kB` / `52.13 kB` gzip) | `0` |
| **Live DB Workflow Test & Migration `0015` Upgrade** | `test_unified_workflow_partial_failure_isolation_cancel_and_exports` + full `179`-test DB pytest suite | **`BLOCKED`** — Docker Desktop engine stopped (`npipe:////./pipe/dockerDesktopLinuxEngine` missing; port `5432` refused). | N/A |
| **Live API Probes (All 5 Providers)** | Real live calls using `.env` keys (`2026-12-26`) | **`5/5` PASS (`AVAILABLE`)**: **Gemini** (`gemini-2.5-flash`, `6920 ms`); **Tavily** (`/search`, `4287 ms`, `1` result); **Firecrawl** (`/v2/team/credit-usage` `1000/1000` credits + `/v2/scrape` HTTP `200`); **SerpApi** (`/account.json`, `1710 ms`, `Free Plan`, `249` left); **NewsAPI** (`/everything`, `8210 ms`, `1` article — recovered after 2 transient retries) | `0` |

## 2. Bugs Caught & Fixed During Testing
1. **Deduplication Metadata Loss (`backend/app/providers/base.py`):** First test run showed `deduplicate_sources()` replaced an earlier record carrying `published_at` when a duplicate URL carried longer content without a date. Fixed to merge `published_at`, lowest `rank_position`, `competitor_name`, `snippet`, `normalized_content`, and `metadata`.
2. **`ProviderHealthSnapshot` (`slots=True`) `.__dict__` Runtime Error (`backend/app/providers/*_provider.py`):** First live Gemini probe succeeded against Google's API (`HTTP 200`, `16` tokens) and then raised `AttributeError: 'ProviderHealthSnapshot' object has no attribute '__dict__'`. Replaced with `dataclasses.replace()` across all 5 providers; verified zero remaining `.__dict__` references and live Gemini probe passed cleanly.
3. **Ruff Formatting / Line Length / Import Sort:** Fixed 13 lint items across new modules and verified `358/358` files clean.
4. **Secret-Scanner Dummy Sentinel Hygiene:** Replaced fake `tvly-`/`fc-`/`AIza` test sentinel strings in `test_five_core_api_providers.py` with neutral `dummy-*` sentinels so regex scans report zero hits.

## 3. Coverage of Required 15 Test Scenarios
1. Valid API responses — **PASS** (all 5 providers mocked; Gemini also live).
2. Invalid API credentials (`401`/`403` no-retry) — **PASS**.
3. Rate limiting (`429` + `Retry-After`) — **PASS**.
4. Provider timeout — **PASS**.
5. Network errors (`ConnectError`) — **PASS**.
6. Malformed responses (non-JSON / missing keys) — **PASS**.
7. Retry behavior (transient `503` succeeds on attempt 2; permanent `401` does not retry) — **PASS**.
8. Partial provider failures — Implemented & tested in `test_unified_workflow_partial_failure_isolation_cancel_and_exports` (**awaiting Docker PostgreSQL** to execute).
9. Duplicate source detection — **PASS**.
10. Source attribution (URL, `published_at` vs `collected_at`, `is_historical_trend: false`, SHA-256) — **PASS**.
11. Organization isolation & RBAC — Implemented & tested in DB workflow test (**awaiting Docker PostgreSQL** to execute).
12. SSRF protection (loopback, metadata IP, `localhost`, `file://`, denylist, unsafe redirect `sourceURL`) — **PASS**.
13. Secret redaction — **PASS**.
14. Research job cancellation — Implemented & tested in DB workflow test (**awaiting Docker PostgreSQL** to execute).
15. Gemini evidence-grounding (zero evidence skips LLM; hallucinated URL stripped; `verified_fact` downgraded; `<untrusted_source_data>` neutralized) — **PASS**.

## 4. Note on Prior Baseline Test Run
Earlier on `2026-12-26` (before the server restart and before adding migration `0015`), the full DB-backed backend suite passed **`171/171`** (`FULL_PYTEST_EXIT=0`). Once Docker Desktop is restarted, run:
```powershell
docker-compose.exe up -d
docker exec competex-backend alembic upgrade head
Push-Location backend; .\.venv\Scripts\pytest.exe -v --tb=short; Pop-Location
```
