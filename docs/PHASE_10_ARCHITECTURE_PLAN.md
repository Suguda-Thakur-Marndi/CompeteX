# CompeteX AI — Phase 10 Architecture & Implementation Plan
## Autonomous Competitive Research & Decision Agents

**Document Stage:** Stage 2 Architecture Plan *(Implemented & Verified through Stage 9 — see [PHASE_10_FRONTEND_GUIDE.md](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/docs/PHASE_10_FRONTEND_GUIDE.md), [PHASE_10_API_REFERENCE.md](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/docs/PHASE_10_API_REFERENCE.md), [PHASE_10_OPERATIONS_RUNBOOK.md](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/docs/PHASE_10_OPERATIONS_RUNBOOK.md), [PHASE_10_SECURITY_AND_GOVERNANCE.md](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/docs/PHASE_10_SECURITY_AND_GOVERNANCE.md), and [PHASE_10_END_TO_END_TEST_REPORT.md](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/docs/PHASE_10_END_TO_END_TEST_REPORT.md))*  
**Verified Baseline:** [PHASE_10_PREFLIGHT_REPORT.md](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/docs/PHASE_10_PREFLIGHT_REPORT.md) (`PASS`)  
**Migration Revision Implemented:** `20261217_0012_phase10_autonomous_decision_agents` (`down_revision = "20261217_0011"`, `77` public tables live)  
**Runtime LLM Provider Verified Live:** Google Gemini (`gemini:gemini-2.5-flash` verified live in `competex-backend`; optional commercial connectors remain `CONFIGURATION_REQUIRED` unless configured)

> [!NOTE]
> **Implementation Reconciliation (Stages 3–9):** All planned modules materialized as specialized files in `backend/app/autonomous_research/` (`agent_registry.py`, `state.py`, `execution_budget.py`, `exceptions.py`, `checkpoint.py`, `runtime.py`, `tool_registry.py`, `planner.py`, `discovery.py`, `product_intelligence.py`, `pricing_intelligence.py`, `customer_intelligence.py`, `market_intelligence.py`, `strategic_decision.py`, `evidence_qa.py`, `synthesis.py`, `graph.py`, `approvals.py`, `gates.py`, `workspace.py`, `report_export.py`, `schemas.py`, `service.py`), exposing `34` FastAPI routes under `/api/v1/autonomous-research` and `12` navigable Dark Observatory routes under `/autonomous-research*` (`AutonomousAgents` nav group in `AppLayout.tsx`).

---

## 1. Existing Services Reused vs. New Phase 10 Capabilities

Phase 10 extends Phases 1–9 strictly via composition cleanly avoiding duplicated computation engines, queues, or storage:

| Existing Subsystem | Source Modules | Exact Reuse in Phase 10 |
|---|---|---|
| **Auth, Tenancy & RBAC** | `app/api/deps.py`, `app/services/common.py`, `app/models/membership.py` | `CurrentUser` JWT dependency, `require_organization_membership`, `OrganizationRole` (`owner`, `admin`, `member` writes; `viewer` blocked `403` on writes/approvals). |
| **Phase 3 Runtime & Checkpointing** | `app/agents/checkpoint.py`, `app/agents/llm/provider.py`, `app/agents/nodes/base.py`, `app/jobs/research_manager.py`, `app/models/agent_research.py` | `ThreadBridgedPostgresSaver` persistent graph checkpoints, Redis queue/cancel/SSE pub-sub infrastructure, `LangChainModelProvider` (`_sanitize_error_message`), `ExecutionBudget` limits, and existing `research_executions`, `agent_runs`, `agent_execution_events` tables. |
| **Phase 5 Monitoring & Alerts** | `app/monitoring/manager.py`, `app/notifications/service.py` | Monitoring trigger notifications & alert dispatches initiated **only** through approved recommendation triggers (`research_approvals` enforced). |
| **Phase 6 Strategic Intelligence & PDF** | `app/strategic_intelligence/engine.py`, `report_generator.py`, `pdf_renderer.py` | Reuses report formatting primitives (`_NumberedCanvas` / ReportLab tables) & evidence-weighted narrative structure without duplicating analytics logic. |
| **Phase 7 Strategy Simulation** | `app/simulation/service.py`, `engine.py`, `scenario_validator.py`, `comparison.py` | Agent 7 invokes real `SimulationService` / `SimulationEngine` deterministic `Decimal` calculations across supported scenario types (`pricing_adjustment`, `discount_campaign`, `competitor_price_change`, `product_feature_change`, `market_entry`, `positioning_change`) and persists traceable `SimulationRun` IDs. |
| **Phase 8 Connectors & Matching** | `app/connectors/registry.py`, `governance.py`, `security.py`, `entity_resolution.py`, `sync_service.py`, `app/agents/tools/source_tools.py` | `list_permitted_org_connectors`, `SourceGovernanceEngine`, Fernet `SecretVault`, SSRF firewall (`validate_external_url`), `CrossSourceEntityResolver`, `ProductMatchReview` human-review escalation, and `ReviewObservation` text-access gating. |
| **Phase 9 Predictive Forecasting** | `app/forecasting/service.py`, `data_preparation.py`, `backtesting.py`, `anomaly_detection.py`, `forecast_tools.py` | Agent 4 & Agent 7 check `get_product_eligibility` / `prepare_series` strictly before generating/citing predictions; sparse histories (`INSUFFICIENT_DATA`, `INVALID_HISTORY`, `STALE_DATA`) remain cleanly blocked without fabricated forecasts. |

---

## 2. System Architecture & Conditional 9-Agent LangGraph Topology

### A. End-to-End Platform Architecture

```
Observatory Frontend (/autonomous-research/* — 8 routes)
   │ Bearer JWT + organization_id
   ▼
FastAPI Router (/api/v1/autonomous-research/*)
   │ RBAC + Validation + Audit Logging
   ▼
AutonomousResearchService (backend/app/autonomous_research/service.py)
   ├──► ResearchObjectives / ExecutionPlans / Approvals / Findings Repositories
   ├──► ResearchExecutionManager (Redis queue + Postgres ThreadBridgedPostgresSaver + SSE)
   │       │
   │       ▼
   │   Phase 10 Conditional LangGraph StateGraph (autonomous_research/graph.py)
   │     ├──► Agents 1–9 invoking strictly allow-listed tools
   │     ├──► Phase 8 Connectors (collection/sync under governance)
   │     ├──► Phase 9 Forecasting Engine (gated eligibility & anomaly check)
   │     └──► Phase 7 Simulation Engine (deterministic what-if scenarios)
   └──► AutonomousReportExporter (JSON & ReportLab PDF preserving provenance)
```

### B. Conditional 9-Agent LangGraph Workflow

Unlike Phase 3's linear/fixed edge sequence, Phase 10's `StateGraph(AutonomousResearchState)` dispatches only agents selected by Agent 1 (`selected_agents`) and supports durable PostgreSQL checkpoint pauses (`awaiting_approval` / `paused`) and bounded resume/recovery:

```mermaid
flowchart TD
    START((START)) --> P[Agent 1: Research Planner]
    P --> G1{Scope / Budget Approval Required?}
    G1 -->|Yes & Unapproved| H1[Pause Gate: awaiting_approval]
    H1 -->|Approved via API| C1
    H1 -->|Rejected / Expired / Cancelled| END((END))
    G1 -->|No / Pre-Approved| C1{competitor_discovery selected?}
    C1 -->|Yes| D[Agent 2: Competitor Discovery]
    C1 -->|No| FAN
    D --> FAN[Conditional Domain Fan-Out]

    FAN -->|product_intelligence| A3[Agent 3: Product Intelligence]
    FAN -->|pricing_intelligence| A4[Agent 4: Pricing Intelligence]
    FAN -->|customer_intelligence| A5[Agent 5: Customer Intelligence]
    FAN -->|market_intelligence| A6[Agent 6: Market Intelligence]

    A3 --> JOIN[Parallel Join Barrier]
    A4 --> JOIN
    A5 --> JOIN
    A6 --> JOIN

    JOIN --> QA1[Agent 8: Evidence & QA Gate Pass 1]
    QA1 -->|Recoverable gaps & retry < max_retries| FAN
    QA1 --> SD_CHK{strategic_decision selected?}
    SD_CHK -->|Yes| A7[Agent 7: Strategic Decision Agent]
    SD_CHK -->|No| SYNTH
    A7 --> QA2[Agent 8: Numeric & Evidence QA Pass 2]
    QA2 --> G2{Consequential Action Approval Required?}
    G2 -->|Yes & Unapproved| H2[Pause Gate: awaiting_approval]
    H2 -->|Approved / Decided| SYNTH
    G2 -->|No| SYNTH[Agent 9: Research Synthesis Agent]
    SYNTH --> END
```

### C. Graph Fault Tolerance, Cancellation & Recovery
- **Persistent Checkpointing:** Reuses `ThreadBridgedPostgresSaver` keyed by unique `research_executions.langgraph_thread_id` so interrupted runs, container restarts, or HITL paused runs resume cleanly from the last completed superstep without re-running completed agents.
- **Retry Policy:** Bounded `RetryPolicy(max_attempts=2, backoff_factor=2.0)` on transient I/O errors (`ConnectionError`, `OSError`) only; never retries `BudgetExceededError`, `ResearchCancelledError`, `AuthorizationError`, or unsupported-claim rejections.
- **Execution Budgets & Concurrency:** Inherits `ExecutionBudget` caps (`max_duration_seconds`, `max_iterations`, `max_collection_tasks`, `max_retries`, `max_tokens`, `max_cost_usd`) plus `pause`/`resume`/`cancel` polling both via Redis `RESEARCH_CANCEL_KEY_PREFIX` and DB status checks at every node entry.

---

## 3. Agent Responsibility & Tool Permission Matrices

### A. 9-Agent Responsibility Matrix

| Agent | Node Key | Primary Responsibilities | Conditional Activation Rule |
|---|---|---|---|
| **1. Research Planner** | `planner` | Parses objective, extracts target countries/categories, checks available Phase 8 sources, builds `ResearchExecutionPlan`, sets `selected_agents`, flags missing inputs & budget requirements. | Always runs first (`mandatory`). |
| **2. Competitor Discovery** | `discovery` | Discovers brands/merchants via permitted Phase 8 connectors (`shopify_public_catalog`, `serpapi_shopping`, `dataforseo_shopping`, etc.) and Phase 2 products; records evidence & domain confidence; blocks ungrounded competitors. | Selected when discovery/benchmarking is in objective or catalog lacks peers. |
| **3. Product Intelligence** | `product` | Normalizes product attributes/SKUs/GTINs, invokes Phase 8 `CrossSourceEntityResolver`, isolates feature gaps (tri-state: present/absent/unknown), routes `POSSIBLE_MATCH` pairs to `ProductMatchReview`. | Selected when product comparison, SKU matching, or feature audit is needed. |
| **4. Pricing Intelligence** | `pricing` | Analyzes historical prices/discounts (Decimal precision, Frankfurter v2 FX provenance), queries Phase 9 eligibility & forecasts **only when `ELIGIBLE`**, pulls `MarketAnomaly` signals. | Selected for pricing/margin/forecast objectives. |
| **5. Customer Intelligence** | `customer` | Reads `ReviewObservation` records adhering to `text_access_permitted` permissions, extracts complaints/feature requests with sample size & coverage disclosures; returns explicit unavailable state if unpermitted/empty. | Selected when customer feedback, sentiment, or complaint analysis applies. |
| **6. Market Intelligence** | `market` | Aggregates cross-competitor assortment coverage, positioning distribution, regional price differentials (Phase 4/6 analytics), distinguishing measured facts from opportunity hypotheses. | Selected for positioning, assortment, or regional gap objectives. |
| **7. Strategic Decision** | `decision` | Constructs grounded decision options (`pricing_adjustment`, `discount_campaign`, `market_entry`, `positioning_change`, etc.) and executes deterministic **Phase 7 `SimulationService` runs** paired with eligible Phase 9 forecasts. **Never substitutes LLM numbers for calculations.** | Selected when objective requests strategy options, pricing decisions, or what-if evaluation. |
| **8. Evidence & QA Gate** | `evidence_qa` | Audits every finding's provenance link, freshness SLA, duplicates, contradictions, numerical consistency against stored `SimulationResult` / `ForecastRun` / `PriceObservation` records; rejects ungrounded claims (`REJECTED`). | Always runs before final synthesis (and before Decision -> Synthesis when Decision runs). |
| **9. Research Synthesis** | `synthesis` | Consolidates verified findings, recommendations, simulation trade-offs, decomposed confidence, and data limitations into structured report (`AutonomousResearchReport`) ready for JSON/PDF export. | Always runs after QA gate (when approved/not aborted). |

### B. Agent-to-Tool Permission Matrix (Principle of Least Privilege)

No agent receives raw database credentials, encrypted API secrets, shell execution, or approval-bypass tools. All tools accept tenant-scoped `AgentToolContext` cleanly:

| Tool / Service Capability | A1 Plan | A2 Disc | A3 Prod | A4 Price | A5 Cust | A6 Mkt | A7 Dec | A8 QA | A9 Synth |
|---|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|
| `list_permitted_org_connectors` & `check_market_configuration` | RW(Read) | R | R | R | R | R | — | R | — |
| `create_and_run_collection_job` / Phase 8 Governed Sync | — | **W** *(budgeted)* | W *(budgeted)* | W *(budgeted)* | — | — | — | — | — |
| `read_product_observations` / `CrossSourceEntityResolver` | — | R | **RW** | R | — | R | — | R | — |
| `read_historical_prices` / `CurrencyConversionEngine` | — | — | — | **R** | — | R | R | R | — |
| Phase 9 `ForecastingService` (`eligibility`, `run` if `ELIGIBLE`, `anomalies`) | — | — | — | **RW** *(gated)* | — | — | R | R | — |
| `read_authorized_reviews` / `ReviewAnalyticsService` | — | — | — | — | **R** | R | — | R | — |
| Phase 4/6 Analytics (`PricingAnalytics`, `Benchmarking`, `Opportunities`) | — | — | — | R | — | **R** | R | R | R |
| Phase 7 `SimulationService` (create/execute scenario + comparison) | — | — | — | — | — | — | **W** *(deterministic)* | R | — |
| Write `ResearchFinding` / `ResearchEvidenceLink` | Plan | W | W | W | W | W | W | **Validate/Reject** | **W** (`AI_INTERPRETATION` summary only) |
| Emit `ResearchRecommendation` / Report Export | — | — | — | — | — | — | Candidate | Gate | **W** (`ResearchSynthesis`) |
| Request `ResearchApproval` (`pending`) | **W** | — | — | — | — | W *(scope req)* | **W** | — | — |
| Decide/Bypass Approval (`approve`/`reject`) | **DENIED** | **DENIED** | **DENIED** | **DENIED** | **DENIED** | **DENIED** | **DENIED** | **DENIED** | **DENIED** |

*(Approvals can ONLY be resolved by authorized human users via authenticated RBAC API routes; agent-to-agent approval bypass is impossible by design.)*

---

## 4. Four-Class Evidence Taxonomy & Validation Methodology

### A. Strict Classification Rules

Every persisted `research_findings` row carries a non-null `classification` enum:

1. **`OBSERVED_FACT`** — Direct measurement extracted from an external/internal record. **Mandatory invariant:** must bind >= 1 record in `research_evidence_links` pointing to a persisted `price_observation_id`, `review_observation_id`, `raw_evidence_id`, `product_id`, `competitor_id`, or verified `source_url` + `collected_at`.
2. **`CALCULATED_RESULT`** — Output produced deterministically by Phase 4 analytics, Phase 6 scoring, Phase 7 Decimal simulation math, or Phase 9 forecasting/backtesting/anomaly math. **Mandatory invariant:** must preserve calculation formula/version reference (`calculation_version` or `simulation_run_id` / `forecast_run_id`) + explicit input attribution.
3. **`ASSUMPTION`** — Explicit planner parameter, hypothetical user-supplied scenario value (`source_type="user_input"`), or documented gap parameter (`fx_fallback_policy="prior_available"`). Never represented as an observed fact.
4. **`AI_INTERPRETATION`** — Narrative synthesis, hypothesis, or qualitative grouping authored via `LangChainModelProvider`. **Mandatory invariant:** marked `AI_INTERPRETATION` permanently; cannot be relabeled `OBSERVED_FACT` or `CALCULATED_RESULT`.

### B. Agent 8 Evidence & Quality Assurance Rules

Agent 8 executes deterministic Python validation checks across every finding before allowing Agent 9 synthesis:
- **Lineage & Attribution Check:** Any `OBSERVED_FACT` missing a valid tenant-scoped entity/source link is marked `qa_status="rejected"` (`issue_code="MISSING_EVIDENCE_LINK"`).
- **Freshness SLA Enforcement:** Observations older than `stale_days` (`30` days default) are tagged `freshness_status="stale"` and trigger a confidence penalty and mandatory limitation disclosure rather than silent acceptance.
- **Duplicate Evidence Suppression:** Findings compute a deterministic SHA-256 `dedup_fingerprint` (`(execution_id, classification, category, canonical_claim_key, source_url)`), collapsing repeated agent/retry duplicates.
- **Contradiction Detection:** Compares findings across identical `(product_id, currency)` or validated match groups (e.g., conflicting availability statuses or >20% diverging prices on the same date/market), attaching `contradicts_finding_id` + `warning` metadata for user triage.
- **Unsupported Numerical & Claim Rejection:** Regex & numeric cross-check verifies percentages, prices, market share claims (`_UNSUPPORTED_SHARE_RE`), and forecasted ROI/revenue (`_UNSUPPORTED_FORECAST_CLAIM_RE`) inside `AI_INTERPRETATION` match verified `OBSERVED_FACT` / `CALCULATED_RESULT` numbers or else fail QA and fall back deterministically.
- **Source Failure Honesty:** Failed connector syncs or `HTTP 401/403/429/503` provider errors record explicit `source_unavailable` notices—never disguised as "0 competitors found" or valid empty catalogs.
- **Decomposed Confidence Calculation:** Computed deterministically (never LLM-guessed) from weighted verifiable signals: `evidence_coverage_ratio`, `source_reliability_ratio`, `freshness_ratio`, `match_confidence_avg`, and `qa_pass_ratio`.

---

## 5. Human-in-the-Loop (HITL) Approval State Machine

### A. Triggers Requiring Mandatory Human Approval
1. `budget_exceeded`: Estimated collection tasks, iterations, duration, or LLM token/USD budget exceeds auto-approval thresholds (`research_depth == "deep"` or budget > org policy threshold).
2. `plan_scope`: User explicitly creates objective with `require_plan_approval=True` before launching collection connectors.
3. `scope_change`: Mid-execution expansion adding new countries/connectors outside the initially approved `ResearchExecutionPlan`.
4. `consequential_action` / `strategic_recommendation`: Applying a strategic recommendation (e.g., linking an automated Phase 5 price monitor, dispatching external alert webhooks/emails, or creating permanent price-rule integrations) or modifying business-controlled entities.

*(Standard research analysis and read-only report generation execute autonomously within approved budgets.)*

### B. State Transition Diagram

```mermaid
stateDiagram-v2
    [*] --> pending: Gate Triggered (execution -> awaiting_approval)
    pending --> approved: OWNER/ADMIN/MEMBER clicks Approve (records actor, timestamp, reason)
    pending --> rejected: OWNER/ADMIN/MEMBER clicks Reject (execution completes w/o gated action or cancels)
    pending --> cancelled: User cancels parent ResearchExecution
    pending --> expired: TTL deadline elapsed (e.g. 72h default, checked on scheduler/resume)
    approved --> [*]
    rejected --> [*]
    cancelled --> [*]
    expired --> [*]
```

### C. Pause & Resume Execution Semantics
- **Pause:** User (`POST /executions/{id}/pause`) or HITL gate persists `paused_at = UTC now`, `pause_reason`, writes LangGraph checkpoint cleanly to `ThreadBridgedPostgresSaver`, and sets `status = "paused"` or `"awaiting_approval"`.
- **Resume:** After `approved` decision (or explicit `POST /executions/{id}/resume`), `ResearchExecutionManager` enqueues the existing `execution_id` onto Redis, verifies `approval.status == "approved"` from DB (preventing spoofed resumes), restores the exact LangGraph state via `thread_id`, and continues only from the paused superstep!

---

## 6. Database Schema Proposal (`alembic/versions/20261217_0012`)

### Strategy: Reuse Phase 1/3 Execution Spine + Additive Phase 10 Tables (Zero Breakage)

Because `research_projects`, `research_executions`, `research_plans`, `agent_runs`, and `agent_execution_events` already exist and power Phases 3 & 5, we **reuse** `research_executions`, `agent_runs`, and `agent_execution_events` directly (adding nullable backward-compatible columns to `research_executions`) and introduce cleanly scoped Phase 10 domain tables without touching Phase 1–9 historical data:

1. **Extend existing `research_executions` (additive nullable / defaulted columns):**
   - `autonomous_project_id` (`UUID` FK nullable -> `autonomous_research_projects.id`, `ON DELETE SET NULL`)
   - `objective_id` (`UUID` FK nullable -> `research_objectives.id`, `ON DELETE SET NULL`)
   - `execution_plan_id` (`UUID` FK nullable -> `research_execution_plans.id`, `ON DELETE SET NULL`)
   - `selected_agents` (`JSONB`, server_default `'[]'`)
   - `paused_at` (`TIMESTAMPTZ`, nullable)
   - `pause_reason` (`String(200)`, nullable)
   - `workflow_version` (`String(32)`, server_default `'phase3_v1'`, nullable=False)
2. **New Table `autonomous_research_projects`:**
   - `id`, `organization_id` (FK -> `organizations.id` CASCADE, indexed), `legacy_project_id` (FK nullable -> `research_projects.id` SET NULL), `created_by_id` (FK nullable -> `users.id`), `name`, `slug` (`uq_auto_proj_org_slug`), `description`, `status` (`active`, `archived`), `target_markets` (JSONB), `competitor_scope` (JSONB), `product_categories` (JSONB), `require_plan_approval` (Boolean, default `False`), `require_action_approval` (Boolean, default `True`), `default_budget_json` (JSONB), `archived_at`, timestamps.
3. **New Table `research_objectives`:**
   - `id`, `organization_id` (indexed FK), `autonomous_project_id` (FK CASCADE), `version` (Integer), `title`, `objective_text` (Text), `target_countries` (JSONB), `competitor_hints` (JSONB), `product_categories` (JSONB), `research_depth` (`quick`/`standard`/`deep`), `budget_limits_json` (JSONB), `evidence_requirements_json` (JSONB), `is_active` (Boolean), timestamps.
4. **New Table `research_execution_plans`:**
   - `id`, `organization_id` (indexed FK), `autonomous_project_id` (FK CASCADE), `objective_id` (FK CASCADE), `parent_plan_id` (self-FK SET NULL), `version`, `interpreted_objective`, `selected_agents` (JSONB), `research_questions` (JSONB), `required_evidence_types` (JSONB), `selected_sources` (JSONB), `planned_tasks` (JSONB), `missing_information` (JSONB), `estimated_cost_usd` (`Numeric(12, 4)`), `estimated_duration_seconds` (`Integer`), `requires_human_approval` (Boolean), `approval_status` (`not_required`, `pending`, `approved`, `rejected`), `plan_hash` (`String(64)`), timestamps.
5. **New Table `research_findings`:**
   - `id`, `organization_id` (indexed FK), `execution_id` (FK `research_executions.id` CASCADE), `agent_name`, `finding_category` (`competitor`, `product`, `pricing`, `customer`, `market`, `decision`), `classification` (`OBSERVED_FACT`, `CALCULATED_RESULT`, `ASSUMPTION`, `AI_INTERPRETATION`), `title`, `claim_text` (Text), `structured_payload` (JSONB), `market_code` (`String(8)`), `currency_code` (`String(8)`), `confidence_score` (`Numeric(4, 3)`), `confidence_breakdown` (JSONB), `freshness_status`, `qa_status` (`verified`, `needs_review`, `rejected`, `incomplete`), `qa_notes` (Text nullable), `contradicts_finding_id` (self-FK nullable), `dedup_fingerprint` (`String(64)`), `uq_finding_exec_fp`, timestamps.
6. **New Table `research_evidence_links`:**
   - `id`, `organization_id` (indexed FK), `execution_id` (FK CASCADE), `finding_id` (FK `research_findings.id` CASCADE nullable), `recommendation_id` (FK `research_recommendations.id` CASCADE nullable), `source_id` (FK nullable), `connector_key` (`String(64)`), `source_type` (`String(48)`), `source_url` (`String(1000)`), `collection_job_id` (FK nullable), `raw_evidence_id` (FK nullable), `product_id` (FK nullable), `competitor_id` (FK nullable), `price_observation_id` (FK nullable), `review_observation_id` (FK nullable), `forecast_run_id` (FK nullable), `simulation_run_id` (FK nullable), `market_code` (`String(8)`), `currency_code` (`String(8)`), `evidence_excerpt` (Text nullable), `collected_at` (`TIMESTAMPTZ`), `observed_at` (`TIMESTAMPTZ` nullable), `lineage_metadata` (JSONB), created timestamp.
7. **New Table `research_recommendations`:**
   - `id`, `organization_id` (indexed FK), `execution_id` (FK CASCADE), `title`, `action_summary` (Text), `rationale` (Text), `priority` (`low`, `medium`, `high`, `critical`), `expected_tradeoffs` (JSONB), `risks` (JSONB), `assumptions_json` (JSONB), `supporting_finding_ids` (JSONB), `simulation_run_id` (FK nullable -> `simulation_runs.id` SET NULL), `forecast_run_id` (FK nullable -> `forecast_runs.id` SET NULL), `confidence_score` (`Numeric(4, 3)`), `qa_status`, `approval_status` (`not_required`, `pending`, `approved`, `rejected`), `applied_at` (`TIMESTAMPTZ` nullable), `applied_result_json` (JSONB nullable), timestamps.
8. **New Table `research_approvals`:**
   - `id`, `organization_id` (indexed FK), `autonomous_project_id` (FK CASCADE), `execution_id` (FK nullable CASCADE), `approval_type` (`budget_exceeded`, `plan_scope`, `scope_change`, `consequential_action`, `strategic_recommendation`), `subject_type` (`String(48)`), `subject_id` (`UUID`), `status` (`pending`, `approved`, `rejected`, `expired`, `cancelled`), `requested_by_id` (FK nullable -> `users.id`), `decided_by_id` (FK nullable -> `users.id`), `summary`, `details_json` (JSONB), `decision_reason` (Text nullable), `expires_at` (`TIMESTAMPTZ`), `decided_at` (`TIMESTAMPTZ` nullable), timestamps.
9. **New Table `autonomous_research_reports`:**
   - `id`, `organization_id` (indexed FK), `execution_id` (FK CASCADE), `autonomous_project_id` (FK CASCADE), `title`, `executive_summary` (Text), `methodology`, `fact_count`, `calculated_count`, `assumption_count`, `interpretation_count`, `sections_json` (JSONB), `limitations_json` (JSONB), `confidence_breakdown` (JSONB), timestamps (`created_at`, immutable report snapshots cleanly exportable as JSON or ReportLab PDF).

*(Note: Execution traces continue writing to existing `agent_runs` and `agent_execution_events`, preventing redundant audit logs while staying 100% queryable via `/api/v1/autonomous-research/executions/{id}/trace`.)*

---

## 7. API Endpoint Specification (`/api/v1/autonomous-research`)

Every route enforces Bearer JWT auth (`401`), `require_organization_membership` (`403` cross-tenant), RBAC `WRITE_ROLES` (`owner`/`admin`/`member`; `403` for `viewer` writes/approvals), Pydantic validation (`422`), pagination (`limit`/`offset`), and structured audit logging:

| Method | Path | Function & Behavior | Status |
|---|---|---|---|
| `POST` | `/api/v1/autonomous-research/projects` | Create `AutonomousResearchProject` + initial `ResearchObjective`. | `201` |
| `GET` | `/api/v1/autonomous-research/projects` | Paginated list of tenant research projects (`status`, `limit`, `offset`). | `200` |
| `GET` | `/api/v1/autonomous-research/projects/{project_id}` | Retrieve project overview, active objective, plans, executions, and pending approvals count. | `200` |
| `PATCH` | `/api/v1/autonomous-research/projects/{project_id}/objective` | Update / version objective (`ResearchObjective`); if execution is running, triggers `scope_change` approval gate if configured rather than silently mutating active scope. | `200` |
| `POST` | `/api/v1/autonomous-research/projects/{project_id}/plans` | Invoke Agent 1 (Research Planner) against permitted org connectors/markets -> create `ResearchExecutionPlan`. | `201` |
| `POST` | `/api/v1/autonomous-research/plans/{plan_id}/approve` | Explicitly approve a draft plan (`approval_status="approved"`) and resolve any linked pending plan approval. | `200` |
| `POST` | `/api/v1/autonomous-research/projects/{project_id}/executions` | Start autonomous LangGraph execution (`idempotency_key` honored). Enforces approved plan if `require_plan_approval=True` or enters `awaiting_approval` cleanly if budget exceeds limit. | `202` |
| `GET` | `/api/v1/autonomous-research/executions/{execution_id}` | Retrieve execution summary, current node, progress, budget ledger, and status (`403` cross-tenant). | `200` |
| `POST` | `/api/v1/autonomous-research/executions/{execution_id}/pause` | Pause running execution at safe node boundary (`status="paused"`). | `200` / `409` |
| `POST` | `/api/v1/autonomous-research/executions/{execution_id}/resume` | Resume paused/interrupted execution from PostgreSQL checkpoint (blocked `409` while required approval remains `pending`). | `200` / `409` |
| `POST` | `/api/v1/autonomous-research/executions/{execution_id}/cancel` | Set Redis & DB cancel flags and cancel pending approvals (`409` if already terminal). | `200` / `409` |
| `GET` | `/api/v1/autonomous-research/executions/{execution_id}/trace` | Combined chronological `agent_runs` + `agent_execution_events` trace + SSE stream hook URL. | `200` |
| `GET` | `/api/v1/autonomous-research/executions/{execution_id}/findings` | Filterable (`classification`, `finding_category`, `qa_status`, `limit`, `offset`) 4-class findings list. | `200` |
| `GET` | `/api/v1/autonomous-research/executions/{execution_id}/evidence` | Full evidence lineage records (`research_evidence_links`) resolving observation, source URL, and simulation/forecast references. | `200` |
| `GET` | `/api/v1/autonomous-research/executions/{execution_id}/recommendations` | Strategic recommendations linked to Phase 7 simulations, Phase 9 forecasts, trade-offs, and risks. | `200` |
| `POST` | `/api/v1/autonomous-research/recommendations/{rec_id}/decision` | Approve or reject a strategic recommendation (records approver, reason, optional monitored action execution). | `200` |
| `GET` | `/api/v1/autonomous-research/approvals` | List HITL approvals scoped to org (`project_id`, `status=pending|...`, `limit`, `offset`). | `200` |
| `POST` | `/api/v1/autonomous-research/approvals/{approval_id}/decide` | Submit human approval/rejection decision (`decision: "approved"|"rejected"`, `reason`), automatically expiring stale requests past `expires_at` (`409` on duplicate/terminal decisions). | `200` / `409` |
| `POST` | `/api/v1/autonomous-research/executions/{execution_id}/report` | Consolidate verified findings & recommendations into persisted `AutonomousResearchReport`. | `201` |
| `GET` | `/api/v1/autonomous-research/reports/{report_id}/export` | Download report (`?format=json` returning `application/json` or `?format=pdf` returning valid paginated `%PDF-` via ReportLab). | `200` |

---

## 8. Observatory Frontend Workspace Plan (`/autonomous-research*`)

Built in React + TypeScript using existing dark Observatory primitives (`PageHeader`, `LoadingState`, `ErrorBanner`, `EmptyState`, Tailwind CSS, Radix/shadcn `Card`/`Badge`/`Table`/`Button`, TanStack Query, React Router v7) with zero horizontal overflow at `390x844` and full keyboard accessibility:

| Route | Component Module | UI Capabilities & Honest States |
|---|---|---|
| `/autonomous-research` | `AutonomousResearchDashboardPage` | Top KPI strip (Active Runs, Completed, Pending Approvals, Verified Findings Ratio), Project & Run list, Quick Pending Approval alerts, Filter bar, clean Empty State (`Start Autonomous Research`). |
| `/autonomous-research/new` | `AutonomousResearchBuilderPage` | Guided Builder: Objective text, Target Markets (`US`, `DE`, `GB`, `IN`), Competitor Scope, Categories, Depth (`quick`/`standard`/`deep`), Budget caps (`max_tasks`, `max_tokens`, `max_cost_usd`), Approval toggles, **Preview Research Plan** (Agent 1) & **Launch Execution** controls. |
| `/autonomous-research/:id` | `AutonomousResearchDetailPage` | Sub-navigation workspace tabs (`Overview`, `Execution`, `Findings`, `Recommendations`, `Evidence`, `Approvals`), Objective & Plan summary, Export Report (`JSON` / `PDF`), Status controls (`Pause`, `Resume`, `Cancel`). |
| `/autonomous-research/:id/execution` | `AgentExecutionTracePanel` | Live polling/SSE per-agent progress timeline (`Agent 1`..`9`), task descriptions, actual timestamps, durations, token counts, retry badges, errors/partial source disclosures, no fake progress bars. |
| `/autonomous-research/:id/findings` | `FindingsWorkspacePanel` | Categorized findings grouped by domain, prominent `OBSERVED_FACT` / `CALCULATED_RESULT` / `ASSUMPTION` / `AI_INTERPRETATION` badges, decomposed confidence tooltip, contradiction alerts, rejected/stale QA flags. |
| `/autonomous-research/:id/recommendations` | `RecommendationsDecisionPanel` | Decision cards linking Phase 7 simulation comparison outputs, eligible Phase 9 forecasts, trade-offs, risks, assumptions, and Approve / Reject workflow buttons. |
| `/autonomous-research/:id/evidence` | `EvidenceExplorerPanel` | Full provenance inspection ledger: source connector key, sanitized URL, observation vs collection timestamps, market/currency, linked IDs (`PriceObservation`, `ReviewObservation`, `SimulationRun`, `ForecastRun`), unavailable-source explanations. |
| `/autonomous-research/:id/approvals` | `ApprovalCenterPanel` | Actionable HITL queue showing pending decisions with payload diff & cost impact, Approve / Reject confirmation dialog with mandatory decision rationale, and immutable historical decision audit ledger. |

Sidebar navigation (`AppLayout.tsx`) adds an **`Autonomous Decisions`** navigation link cleanly under `Observatory` alongside `Research Workspace` without disrupting any Phase 1–9 routes.

---

## 9. Security, Privacy & Prompt-Injection Defenses

1. **Prompt-Injection Isolation:** External product titles, descriptions, JSON-LD text, and review snippets are delimited strictly inside `<untrusted_external_data>...</untrusted_external_data>` blocks in agent prompts, stripped of control characters, and explicitly scoped as data-only text. LLM outputs cannot invoke arbitrary tools or alter `approval_status`.
2. **Tool Allowlist & Budget Hard-Caps:** Agents execute only registered functions explicitly bound per node (`graph` factory injects `AgentRuntime` per node); `max_iterations`, `max_duration_seconds`, `max_collection_tasks`, and `max_tokens` abort safely at `HARD_MAX_*` limits in `agents/config.py`.
3. **SSRF, Secret Vault & PII Redaction:** All external URLs route exclusively through Phase 8 `validate_external_url()`, secrets remain encrypted inside `SecretVault` / `.env` and masked via `_sanitize_error_message` + `redact_secrets()`, and emails/phones in review snippets run through `redact_pii()`.
4. **Anti-Bypass Guarantees:** Zero CAPTCHA bypassing, auth/paywall evasion, or arbitrary `eval`/`subprocess` execution; only explicitly granted Phase 8 `SourcePolicy` connectors run.
5. **RBAC & Multi-Tenant Enforcement:** `VIEWER` users receive `403` on project/objective/plan/execution/approval/recommendation mutations; cross-organization requests return `403`.

---

## 10. Risk Register

| Risk | Likelihood | Impact | Mitigation in Phase 10 |
|---|---|---|---|
| **Dual-model / migration divergence between Phase 3 & Phase 10** | Medium | High | Reuse `research_executions`, `agent_runs`, `agent_execution_events` directly with additive nullable columns (`workflow_version='phase3_v1'`), preserving 100% Phase 3 API & test behavior. |
| **Sparse live DB history causing empty forecast sections** | High | Medium | Agent 4 & Agent 7 check Phase 9 `assess_eligibility` explicitly and emit `INSUFFICIENT_DATA` disclosure findings cleanly rather than fabricating curves. |
| **Paused LangGraph workflow desync on server restart** | Medium | High | Persist state to `ThreadBridgedPostgresSaver` AND `research_approvals`; startup recovery inspects `awaiting_approval` vs `running` safely without auto-resuming unapproved runs. |
| **LLM hallucinating prices, ROI, or market share** | Medium | High | Agent 8 numeric verification compares figures against linked DB rows; regex claim guards reject market share & guaranteed demand phrases before persistence. |
| **Optional commercial connector quota/key failures** | Medium | Low | Treated as `CONFIGURATION_REQUIRED` or `source_unavailable` finding notes; partial completion preserves verified evidence cleanly. |

---

## 11. Staged Implementation Sequence & Acceptance Criteria (Stages 3–10)

| Stage | Scope | Entry & Exit Test / Verification Criteria |
|---|---|---|
| **Stage 3** | Database models (`models/autonomous_research.py` + `agent_research.py` additive columns) & reversible Alembic migration `20261217_0012` | `alembic upgrade head -> downgrade 20261217_0011 -> upgrade head` on `competex_test` preserving Phases 1–9 data cleanly. |
| **Stage 4** | Conditional 9-agent LangGraph topology (`autonomous_research/graph.py`), state, deterministic Agents 1–9, Phase 7 & 9 integrations, manager pause/resume hooks | Unit & graph tests covering selective agent routing, Phase 7 sim reuse, Phase 9 `INSUFFICIENT_DATA` refusal, checkpoint pause/resume, cancellation, and retries. |
| **Stage 5** | Evidence validator (`CONSOLIDATED 4-class taxonomy`, contradiction/duplicate/freshness/numeric guards) + HITL Approval state machine (`pending/approved/rejected/expired/cancelled`) | Automated tests rejecting ungrounded `OBSERVED_FACT`, preventing `AI_INTERPRETATION` promotion, catching numerical mismatches, blocking agent approval bypass, and handling expiry. |
| **Stage 6** | `/api/v1/autonomous-research/*` routes, service layer, RBAC, JSON & ReportLab PDF export | API integration tests checking `401`, cross-tenant `403`, `VIEWER` `403`, `422` validation, `409` pause/resume/cancel/approval conflicts, idempotency, and `%PDF-` export validity. |
| **Stage 7** | All 8 React/TypeScript Observatory routes (`/autonomous-research*`), navigation sidebar link, types/hooks/services | `tsc -b --noEmit`, `eslint .`, `vite build`, and Vitest specs for dashboard, builder, trace, findings taxonomy, recommendations, evidence, approvals, and error retries. |
| **Stage 8** | Security tests (prompt injection payload isolation, SSRF, PII redaction, budget enforcement) + Full Phase 1–10 backend & frontend regressions | Clean `ruff check/format`, complete `pytest` (0 failures), and complete `vitest` (0 failures). |
| **Stage 9** | Docker Compose rebuild, migration `20261217_0012` applied cleanly, Playwright headless desktop (`1440x900`) & mobile (`390x844`) E2E walkthrough | Live API + browser tests across all 8 routes verifying real Gemini planning/synthesis (where eligible), empty/unavailable states, HITL approvals, PDF download, `0` overflow, `0` console/network errors. |
| **Stage 10** | Documentation suite (`PHASE_10_ARCHITECTURE.md`, `AGENT_METHODOLOGY.md`, `EVIDENCE_GOVERNANCE.md`, `API.md`, `SECURITY.md`, `ACCEPTANCE_REPORT.md`) | Every gate item verified with post-edit test/live evidence; final **`ACCEPTED`** / **`NOT ACCEPTED`** verdict. |

### B. Phase 10 Final Acceptance Checklist

- [ ] Preflight verified (`PHASE_10_PREFLIGHT_REPORT.md` PASS baseline preserved).
- [ ] Reversible migration `20261217_0012` verified (`upgrade -> downgrade -> upgrade`) and applied live without altering historical Phase 1–9 records.
- [ ] Objective-driven conditional LangGraph routing (`Agents 1–9`) executes only selected agents and supports persistent checkpoint pause/resume & cancellation.
- [ ] All findings strictly typed across `OBSERVED_FACT`, `CALCULATED_RESULT`, `ASSUMPTION`, and `AI_INTERPRETATION`; zero AI interpretations promoted to observed facts.
- [ ] Agent 8 Evidence & QA rejects ungrounded facts, flags contradictions/stale data, and validates numeric outputs against stored Phase 7/9 calculations.
- [ ] Human-in-the-Loop approvals enforce `pending`/`approved`/`rejected`/`expired`/`cancelled` transitions with approver/timestamp audit history and no agent-side bypass.
- [ ] Phase 7 simulations and Phase 9 forecasts (gated cleanly on eligibility) reused without calculation duplication.
- [ ] Tenant isolation, RBAC (`VIEWER` 403 rejection), SSRF checks, secret redaction, PII scrubbing, and prompt-injection delimiters verified.
- [ ] Full backend (`ruff`, `pytest`) and frontend (`tsc`, `eslint`, `vitest`, `vite build`) regressions pass with 0 failures/skips.
- [ ] Docker stack healthy + Playwright E2E across all 8 `/autonomous-research*` routes on desktop (`1440x900`) and mobile (`390x844`) with 0 horizontal overflow, console errors, or unexpected network failures.
- [ ] Complete Phase 10 documentation (`PHASE_10_*.md`) written and final acceptance classification published accurately.

---

## 12. Proposed Files to Create or Modify (Stages 3–10)

### Proposed Existing Files to Modify (Minimal, Additive Only)
- `backend/app/core/config.py` (Phase 10 budget & approval expiration config defaults)
- `backend/app/models/__init__.py` (export new Phase 10 models)
- `backend/app/models/agent_research.py` (add `PAUSED` / `AWAITING_APPROVAL` statuses + nullable Phase 10 linkage columns on `ResearchExecution`)
- `backend/app/jobs/research_manager.py` (add conditional Phase 10 graph execution dispatch + pause/`awaiting_approval` resume hooks reusing existing worker loop)
- `backend/app/api/v1/router.py` (mount `/autonomous-research` router)
- `frontend/src/App.tsx` (mount 8 `/autonomous-research*` routes inside `ProtectedRoute`)
- `frontend/src/layouts/AppLayout.tsx` (add `Autonomous Decisions` nav item)

### Proposed New Files to Create
- **Migration & ORM:** `backend/alembic/versions/20261217_0012_phase10_autonomous_decision_agents.py`, `backend/app/models/autonomous_research.py`
- **Core Package (`backend/app/autonomous_research/`):** `__init__.py`, `schemas.py`, `evidence.py`, `approvals.py`, `agents.py`, `graph.py`, `tools.py`, `report_export.py`, `service.py`
- **API:** `backend/app/api/v1/autonomous_research.py`
- **Backend Tests (`backend/tests/`):** `test_phase10_evidence_and_approvals.py`, `test_phase10_graph_and_agents.py`, `test_phase10_api_security_and_e2e.py`
- **Frontend (`frontend/src/`):** `types/autonomousResearch.ts`, `services/autonomousResearchService.ts`, `hooks/useAutonomousResearch.ts`, `modules/autonomous_research/*` (badges, dashboard, builder, trace, findings, recommendations, evidence, approvals), `pages/AutonomousResearch*.tsx` (8 pages), `test/autonomousResearch.test.tsx`
- **Documentation (`docs/`):** `PHASE_10_ARCHITECTURE.md`, `PHASE_10_AGENT_METHODOLOGY.md`, `PHASE_10_EVIDENCE_GOVERNANCE.md`, `PHASE_10_API.md`, `PHASE_10_SECURITY.md`, `PHASE_10_ACCEPTANCE_REPORT.md`

### Potential Architectural Conflicts Checked
- **No conflict with Phase 3 `/agent-research`:** Phase 3 routes and tests continue using `build_research_graph` unchanged (`workflow_version='phase3_v1'`), while Phase 10 invokes `build_autonomous_research_graph` (`workflow_version='phase10_v1'`).
- **No conflict with Phase 7 immutable simulations:** Agent 7 creates scenarios under clearly tagged autonomous-project descriptions and stores `simulation_run_id` references on `ResearchRecommendation`, keeping `ON DELETE RESTRICT` archival guarantees intact.
- **No conflict with Phase 5 scheduler:** Approval expiration checks register cleanly as a lightweight tick hook (`research_manager.add_scheduler_hook`) without spawning a competing scheduler daemon.
