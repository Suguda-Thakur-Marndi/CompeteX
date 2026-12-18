# CompeteX AI — Phase 10 Stage 4 Agent Methodology & Orchestration Reference
## Autonomous Competitive Research & Decision Agents

**Scope:** Phase 10 Stage 4 (`backend/app/autonomous_research/` + `ResearchExecutionManager` `phase10_v1` dispatch hook)  
**Architecture Baseline:** [PHASE_10_ARCHITECTURE_PLAN.md](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/docs/PHASE_10_ARCHITECTURE_PLAN.md)  
**Database Schema:** [PHASE_10_DATABASE_SCHEMA.md](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/docs/PHASE_10_DATABASE_SCHEMA.md) (`20261217_0012`)

---

## 1. Package Overview & Non-Breaking Coexistence

Stage 4 implements CompeteX AI's 9-agent conditional LangGraph orchestration engine under [backend/app/autonomous_research/](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/autonomous_research/__init__.py) while keeping Phase 3 (`workflow_version="phase3_v1"`) completely intact:

| Module | Responsibility |
|---|---|
| [\_\_init\_\_.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/autonomous_research/__init__.py) | Public package exports for registries, runtime, budget, state, graph, checkpoints, and service. |
| [agent_registry.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/autonomous_research/agent_registry.py) | Canonical `AGENT_REGISTRY` (`9` logical agents), `PHASE10_WORKFLOW_VERSION="phase10_v1"`, and agent selection validation. |
| [state.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/autonomous_research/state.py) | `AutonomousResearchState` `TypedDict` and parallel-safe reducers (`_merge_findings_by_fingerprint`, `_dedup_evidence_links`, `_merge_status_dicts`, `_merge_nested_dicts`, `_dedup_str_append`). |
| [execution_budget.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/autonomous_research/execution_budget.py) | Immutable `ExecutionBudget`, `AUTONOMOUS_DEPTH_PRESETS` (`quick`, `standard`, `deep`), hard caps (`HARD_MAX_*`), and async `BudgetTracker`. |
| [exceptions.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/autonomous_research/exceptions.py) | Typed domain errors (`BudgetExceededError`, `ResearchCancelledError`, `AgentTimeoutError`, `AgentToolPermissionError`, `EvidenceValidationError`, `UnsupportedObjectiveError`). |
| [checkpoint.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/autonomous_research/checkpoint.py) | PostgreSQL LangGraph checkpoint bridge (`ThreadBridgedPostgresSaver`, `inspect_thread_checkpoint`, `extract_checkpoint_progress`). |
| [runtime.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/autonomous_research/runtime.py) | `AutonomousAgentRuntime`, `run_tracked_agent`, DB telemetry persistence (`AgentRun`, `AgentExecutionEvent`), untrusted input wrapping, cancellation checks, and bounded LLM calls. |
| [tool_registry.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/autonomous_research/tool_registry.py) | Least-privilege `AGENT_TOOL_ALLOWLIST` and `AgentToolRegistry` wrapping Phase 2–9 services within tenant scope. |
| [graph.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/autonomous_research/graph.py) | `build_autonomous_research_graph` conditional/parallel `StateGraph` with transient `RetryPolicy` and join barriers. |
| [service.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/autonomous_research/service.py) | `AutonomousResearchService` for idempotent run creation, execution, checkpoint resume, cancellation, and failure marking. |
| Agent nodes (9 modules) | `planner.py`, `discovery.py`, `product_intelligence.py`, `pricing_intelligence.py`, `customer_intelligence.py`, `market_intelligence.py`, `strategic_decision.py`, `evidence_qa.py`, `synthesis.py`. |

### Execution Manager Dispatch

[ResearchExecutionManager._execute_graph](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/jobs/research_manager.py#L320-L352) inspects `execution.workflow_version`:
- `"phase3_v1"` (default): executes the Phase 3 workflow unchanged.
- `"phase10_v1"`: ensures the shared PostgreSQL checkpointer and delegates cleanly to `AutonomousResearchService.execute_run(...)`.

---

## 2. Conditional 9-Agent LangGraph Topology

The workflow never runs unneeded domain agents unconditionally. Only `research_planner`, `evidence_qa`, and `research_synthesis` are mandatory (`MANDATORY_AGENT_KEYS`). Domain branches (`competitor_discovery`, `product_intelligence`, `pricing_intelligence`, `customer_intelligence`, `market_intelligence`, `strategic_decision`) are selected by the Planner based on the objective text, target URLs, or explicit `requested_agents` overrides.

```mermaid
flowchart TD
    START([START]) --> planner["1. Research Planner (planner)"]
    planner -->|"if competitor_discovery selected"| discovery["2. Competitor Discovery (discovery)"]
    planner -->|"if discovery skipped & branches selected"| parallelFanOut["Parallel Selected Domain Agents"]
    planner -->|"if no domain branches selected"| qa1

    discovery -->|"fan out selected parallel branches"| parallelFanOut
    discovery -->|"if no parallel branches selected"| qa1

    subgraph ParallelBranches["Disjoint Parallel Domain Layer"]
        product["3. Product Intelligence (product)"]
        pricing["4. Pricing Intelligence (pricing)"]
        customer["5. Customer Intelligence (customer)"]
        market["6. Market Intelligence (market)"]
    end

    parallelFanOut --> product
    parallelFanOut --> pricing
    parallelFanOut --> customer
    parallelFanOut --> market

    product --> qa1["8a. Evidence QA Gate 1 (qa_gate_1)"]
    pricing --> qa1
    customer --> qa1
    market --> qa1

    qa1 -->|"bounded retry of failed branch"| parallelFanOut
    qa1 -->|"if strategic_decision selected"| decision["7. Strategic Decision (decision)"]
    qa1 -->|"if strategic_decision skipped"| synthesis["9. Research Synthesis (synthesis)"]

    decision --> qa2["8b. Evidence QA Gate 2 (qa_gate_2)"]
    qa2 --> synthesis
    synthesis --> END([END])
```

### Routing Functions ([graph.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/autonomous_research/graph.py))

1. **`route_after_planner`**: Returns `["discovery"]` if `"competitor_discovery"` is in `selected_agents`; otherwise calls `select_parallel_research_nodes(state)`.
2. **`route_after_discovery`**: Calls `select_parallel_research_nodes(state)`, which fans out exclusively to active keys among `("product_intelligence", "pricing_intelligence", "customer_intelligence", "market_intelligence")`, or falls directly into `"qa_gate_1"` when none are selected.
3. **`route_after_qa_gate_1`**: Evaluates `retry_targets` produced on `pass_number=1` while `retry_count <= max_retries`. If retries are exhausted or unneeded, routes to `"decision"` when `"strategic_decision"` is selected, else directly to `"synthesis"`.
4. **Sequential Decision Gate**: `"decision"` always flows through `"qa_gate_2"` (`pass_number=2`) before `"synthesis"` so simulated recommendations undergo deterministic Phase 7 metric verification before persistence.

---

## 3. Nine Logical Agents & Phase 2–9 Service Reuse

| # | Agent Key / Node | Primary Role | Reused CompeteX Services & Output Rules |
|---|---|---|---|
| 1 | `research_planner` / `planner` | Objective parsing, connector & market checks, selective agent routing, budget & plan hashing. | Reuses `list_available_sources`, `check_market_configuration`, `list_permitted_org_connectors`. Persists `ResearchExecutionPlan` with deterministic `plan_hash`. Flags unknown countries (`missing_information`) instead of guessing. |
| 2 | `competitor_discovery` / `discovery` | Competitor brand/store discovery & evidence attribution. | Reuses Phase 8 permitted connectors (`run_governed_collection` gated on `permission_granted` and `allow_live_collection`) and `read_observed_competitor_evidence`. Emits explicit `ASSUMPTION` empty-state finding instead of fabricating stores. |
| 3 | `product_intelligence` / `product` | Specification snapshot & cross-source identity matching. | Reuses `read_product_observations` and Phase 8 `CrossSourceEntityResolver`. Flags `POSSIBLE_MATCH` pairs (`needs_human_review=True`) into `ProductMatchReview` (`pending`) for Stage 5 human review. |
| 4 | `pricing_intelligence` / `pricing` | Multi-currency price benchmarking, volatility, anomaly scan, and gated forecasting. | Reuses Phase 4 `PricingAnalyticsService` (with Frankfurter v2 FX provenance), Phase 9 `TimeSeriesDataPreparer` + `ForecastingEngine`, and `MarketAnomalyDetector`. Records `ASSUMPTION` refusal findings whenever Phase 9 marks history `INSUFFICIENT_HISTORY` or ineligible. |
| 5 | `customer_intelligence` / `customer` | Authorized review sentiment & complaint-theme extraction. | Reuses Phase 4 `ReviewAnalyticsService` (`permission_granted=True` enforcement upstream) and Phase 6 `CustomerNeedsAnalyzer`. Discloses exact sample size `n` and emits explicit `unavailable` state when zero permitted reviews exist. |
| 6 | `market_intelligence` / `market` | Assortment breadth, catalog gaps, and feature positioning. | Reuses Phase 4 `CompetitorBenchmarkingService`, `OpportunityDetectionEngine`, and Phase 6 `ProductPositioningAnalyzer`. Discloses supply-side scope only; never extrapolates sales volume or market share. |
| 7 | `strategic_decision` / `decision` | Action framing grounded in deterministic financial math. | Reuses `read_pricing_context`, `read_persisted_forecasts`, and Phase 7 `SimulationEngine` (`SimulationScenario`, `SimulationRun`, `SimulationResult` persisted with `Decimal` metrics and `observed_data` / `user_input` provenance). Refuses numeric pricing simulations if no verified positive baseline price exists. |
| 8 | `evidence_qa` / `qa_gate_1`, `qa_gate_2` | Two-pass provenance, cross-tenant, contradiction, and hallucination gate. | Verifies `valid_product_ids` within tenant scope, enforces DB entity or `http(s)://` anchors on every `OBSERVED_FACT`, cross-checks Phase 7 `SimulationRun` & Phase 9 `ForecastRun` IDs/metrics, rejects `_UNSUPPORTED_CLAIM_RE` hallucinations, downgrades stale confidence (`-0.15`, floor `0.25`), and flags conflicting price claims. |
| 9 | `research_synthesis` / `synthesis` | Executive consolidation and PostgreSQL result persistence. | Aggregates verified finding taxonomy counts deterministically, wraps optional LLM prose strictly as `AI_INTERPRETATION` (rejecting unsupported claims), persists deduplicated `ResearchFinding`, `ResearchEvidenceLink`, `ResearchRecommendation` (`approval_status="pending"`), and `AutonomousResearchReport` (`report_version` per execution), and updates `ResearchExecution` terminal status. |

---

## 4. Least-Privilege Agent-to-Tool Permission Matrix

`AgentToolRegistry.invoke()` ([tool_registry.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/autonomous_research/tool_registry.py)) validates `(agent_key, tool_name)` against `AGENT_TOOL_ALLOWLIST` **before** consuming a tool-call unit or executing any database/network work. Unauthorized calls immediately raise `AgentToolPermissionError`.

| Agent Key | Allowlisted Tools (`AGENT_TOOL_ALLOWLIST`) |
|---|---|
| `research_planner` | `list_available_sources`, `check_market_configuration`, `list_permitted_org_connectors` |
| `competitor_discovery` | `list_permitted_org_connectors`, `read_observed_competitor_evidence`, `run_governed_collection` |
| `product_intelligence` | `read_product_observations`, `evaluate_cross_source_matches` |
| `pricing_intelligence` | `analyze_pricing_and_fx`, `assess_forecast_eligibility`, `run_eligible_price_forecast`, `scan_market_anomalies` |
| `customer_intelligence` | `analyze_authorized_reviews`, `analyze_customer_needs` |
| `market_intelligence` | `compute_competitor_benchmarks`, `detect_market_opportunities`, `analyze_product_positioning` |
| `strategic_decision` | `read_pricing_context`, `execute_phase7_simulation`, `read_persisted_forecasts` |
| `evidence_qa` | `verify_evidence_records`, `verify_simulation_results`, `verify_forecast_runs` |
| `research_synthesis` | `frozenset()` (Zero external/DB-mutation tools; operates strictly on validated graph state and synthesis persistence) |

Every tool opens short-lived tenant-scoped PostgreSQL sessions using `runtime.tool_ctx.organization_id`, preventing cross-organization leakage even inside concurrent branches.

---

## 5. Execution Budgets, Concurrency, Timeouts & Cancellation

Defined in [execution_budget.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/autonomous_research/execution_budget.py) and enforced lock-safely via `asyncio.Lock` inside `BudgetTracker`:

| Preset (`ResearchDepth`) | Max Agents | Max Tool Calls | Max Retries | Max Duration (s) | Per-Agent Timeout (s) | Max Concurrency | Max Evidence | Max Tokens |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `quick` | `9` | `20` | `1` | `180` | `35.0` | `3` | `60` | `60,000` |
| `standard` | `12` | `36` | `2` | `300` | `60.0` | `4` | `120` | `120,000` |
| `deep` | `16` | `54` | `2` | `600` | `90.0` | `4` | `200` | `250,000` |
| **Platform Hard Cap (`HARD_MAX_*`)** | **`18`** | **`60`** | **`3`** | **`900`** | **`180.0`** | **`4`** | **`250`** | **`500,000`** |

- **Clamp Invariant:** `resolve_autonomous_budget` and `ExecutionBudget.from_dict` clamp any objective or caller override (`ResearchObjective.budget_limits_json`, `budget_overrides`) so no tenant can bypass platform hard caps.
- **Per-Agent Semaphore & Timeouts:** `run_tracked_agent` executes inside `runtime.concurrency_semaphore` (`max_concurrent_agents`) wrapped by `asyncio.wait_for(..., timeout=eff_timeout)`. Mandatory agents (`planner`, `evidence_qa`, `research_synthesis`, `strategic_decision` if explicitly fatal) propagate hard errors when `allow_partial_failure=False`; parallel domain agents record structured `failed` status/error entries when `allow_partial_failure=True` so remaining branches finish cleanly (`partially_completed`).
- **Critical Exception Propagation:** `ResearchCancelledError`, `BudgetExceededError`, and `AgentToolPermissionError` are **never** swallowed by partial-failure handlers and are excluded from `is_transient_node_error` retries.
- **Dual-Signal Cancellation:** `AutonomousAgentRuntime.is_cancelled()` checks in-memory `asyncio.Event`, Redis `RESEARCH_CANCEL_KEY_PREFIX{execution_id}`, and PostgreSQL `ResearchExecution.status == "cancelled"` before running agents, tools, or LLM calls.

---

## 6. Evidence Taxonomy, Prompt Safety & Checkpoint Recovery

1. **Four-Class Evidence Separation:** Findings carry `classification` matching `EvidenceClassification`: `OBSERVED_FACT`, `CALCULATED_RESULT`, `ASSUMPTION`, or `AI_INTERPRETATION`. Synthesis counts factual/calculated items **before** appending the `AI_INTERPRETATION` executive finding so narrative text never inflates verified fact metrics.
2. **Untrusted Data & Prompt-Injection Defense:** `sanitize_untrusted_text` strips control characters and nested delimiters; `wrap_untrusted_block` encloses external text inside `<untrusted_external_data label="...">...</untrusted_external_data>`.
3. **Secret Redaction & Graceful LLM Fallback:** Missing/invalid LLM keys or timeouts never stall deterministic execution when `fallback_on_llm_error=True`; errors pass through `_sanitize_error_message` before persistence in `AgentRun`, `AgentExecutionEvent`, or logs, redacting `sk-*`, `AIza*`, and `AQ.*` credentials.
4. **Checkpoint Persistence & Recovery:** LangGraph saves superstep checkpoints onto `thread_id = f"p10-{execution_id}"` (via `ThreadBridgedPostgresSaver` when invoked through `ResearchExecutionManager.ensure_checkpointer()`, or `MemorySaver` default when `AutonomousResearchService` is instantiated standalone without a custom checkpointer). Calling `AutonomousResearchService.execute_run(execution_id)` on a partially executed thread calls `graph.aget_state(config)`, rehydrates `BudgetTracker` token/tool/retry counters from saved checkpoint state, resets `started_at_epoch`, and invokes `graph.ainvoke(None, config=config)` without re-running already completed agents. `inspect_thread_checkpoint` and `extract_checkpoint_progress` surface checkpoint metadata (`checkpoint_id`, `step`, `completed_agents`, `node_statuses`, `next_nodes` via `pending_writes`).

---

## 7. Known Stage 4 Scope Boundaries & Limitations

- **Stage 5 Deferred Workflows:** Human-in-the-Loop `interrupt()` pause/resume approval workflows and REST API endpoints under `/api/v1/autonomous-research` are intentionally deferred to Stage 5/6 per Stage 4 scope boundaries. Recommendations are persisted with `approval_status="pending"` ready for Stage 5 approval state transitions.
- **Offline Test LLM Provider:** Stage 4 unit and integration tests exercise structured output contracts, token/budget tracking, secret redaction, and fallback paths via deterministic scripted/error providers (`ScriptedPhase10Provider`, `MissingKeyErrorProvider`) without relying on external live model API calls.
