# CompeteX AI — Phase 10 Security, Provenance & Governance

**Scope:** Multi-Tenant Isolation, RBAC, Approval State Machine Integrity, Evidence QA, Prompt-Injection & Hallucination Defenses

---

## 1. Multi-Tenant & Database Integrity Controls

- **API Layer RBAC:** Every `/api/v1/autonomous-research` handler authenticates `CurrentUser` and checks `require_organization_membership()`. Users with role `OrganizationRole.VIEWER` receive `403 Forbidden` on project/objective/plan/execution mutations, approval decisions, pause/resume/cancel actions, and recommendation decisions. Cross-organization lookups return `403 Forbidden`.
- **PostgreSQL Foreign-Key & Trigger Enforcement (`20261217_0012`):**
  - Composite foreign keys `(organization_id, id)` bind `research_findings`, `research_recommendations`, `research_evidence_links`, `research_execution_plans`, `research_objectives`, and `research_approvals` cleanly inside one tenant.
  - PostgreSQL BEFORE INSERT/UPDATE triggers validate referenced external entities (`products`, `competitors`, `price_observations`, `review_observations`, etc.), raising `CheckViolationError` (`Cross-org product_id forbidden`) if any mismatched tenant FK reaches SQL.
- **Runtime Synthesis Defense ([synthesis.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/autonomous_research/synthesis.py)):** `_collect_owned_entity_ids()` verifies every linked entity ID (`products`, `competitors`, `price_observations`, `review_observations`, `collection_jobs`, `raw_evidence_metadata`, `forecast_runs`, `simulation_runs`) belongs to `ctx.organization_id` prior to persisting `ResearchEvidenceLink` or `ResearchRecommendation` FK fields, keeping rejected findings auditable cleanly.

---

## 2. Human-in-the-Loop Governance & Anti-Replay

- **Five Governed Gate Types:** `plan_scope`, `budget_exceeded`, `scope_change`, `consequential_action`, `strategic_recommendation`.
- **Concurrency & Identity-Map Consistency:** Atomic `SELECT ... FOR UPDATE` queries in [models/autonomous_research.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/models/autonomous_research.py) use `.execution_options(populate_existing=True)` + optimistic lock `version` comparison so concurrent approvals/rejections produce one canonical transition winner and return `409 Conflict` to losing requests.
- **Anti-Replay & Scope Integrity:** `ApprovalGovernanceService.resume_execution_safe()` binds each `ResearchApproval` strictly to its `execution_id`, verifies `ApprovalStatus.APPROVED`, enforces `consumed_at IS NULL`, checks current `plan_hash` against gate `expected_plan_hash`, and marks `consumed_at = now` atomically upon resumption.
- **Separation of Duties:** When enabled on the project or via server policy, `requested_by_id == current_user.id` is blocked with `403 Forbidden`.
- **In-App Governance Alerts:** Triggering `awaiting_approval` emits Phase 5 `NotificationDelivery` (`channel="in_app"`) notifications for active organization `OWNER` and `ADMIN` accounts respecting `NotificationPreference.in_app_enabled`.

---

## 3. Agent Tooling, Prompt Injection, Hallucination & Secret Defenses

- **Per-Agent Tool Allowlist ([tool_registry.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/autonomous_research/tool_registry.py)):** `AGENT_TOOL_ALLOWLIST` restricts each logical agent strictly to its authorized tools (e.g., `customer_intelligence` cannot call `execute_phase7_simulation`, raising `AgentToolPermissionError`). `run_governed_collection` requires an active `SourcePolicy` (`permission_granted=True`) and delegates URL SSRF protection to Phase 8.
- **Prompt Injection Neutralization ([runtime.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/autonomous_research/runtime.py)):** `wrap_untrusted_block()` and `sanitize_untrusted_text()` strip control bytes and case-insensitive structural injection tags (`<untrusted_external_data>`, `<system>`, `<instruction>`, `<|im_start|>`, `<|im_end|>`, `[INST]`) from external text before LLM prompting or persistence.
- **Hallucination & Unsupported Claim Guards ([evidence_qa.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/autonomous_research/evidence_qa.py), [synthesis.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/autonomous_research/synthesis.py)):**
  - `OBSERVED_FACT` claims without a verified provenance anchor (`source_url`, DB IDs) are rejected (`REJECTED` / `MISSING_EVIDENCE_LINK`).
  - `PHASE10_UNSUPPORTED_CLAIM_RE` / `has_unsupported_business_claim()` rejects unverified conversion-rate, demand-forecast, revenue, unit-sales, market-share, and ROI claims in findings, recommendations, and synthesis executive narratives.
- **Server-Clamped Budgets ([execution_budget.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/autonomous_research/execution_budget.py), [workspace.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/autonomous_research/workspace.py)):** Client requests cannot exceed `HARD_MAX_TOOL_CALLS = 60`, `HARD_MAX_AGENT_EXECUTIONS = 18`, `HARD_MAX_RETRIES = 3`, `HARD_MAX_DURATION_SECONDS = 900`, or `HARD_MAX_TOKENS = 500_000`.
- **Credential Redaction:** Error logs, `AgentExecutionEvent`, and `sanitize_approval_payload()` scrub `sk-*`, `AIza*`, `AQ.*`, Bearer tokens, URL userinfo, and sensitive credential keys while explicitly preserving numeric integer counters in `_NON_SECRET_TOKEN_COUNTER_KEYS` (`max_tokens`, `total_tokens`, `prompt_tokens`, `completion_tokens`, `tokens_used`).
