# CompeteX AI — Phase 10 Database Schema Specification
## Autonomous Competitive Research & Decision Agents (Stage 3)

**Migration Revision:** `20261217_0012` (`20261217_0012_phase10_autonomous_decision_agents.py`)  
**Parent Revision:** `20261217_0011` (`20261217_0011_phase9_forecasting_engine.py`)  
**ORM Modules:** [autonomous_research.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/models/autonomous_research.py), [agent_research.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/models/agent_research.py), [\_\_init\_\_.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/models/__init__.py)  
**PostgreSQL Version Verified:** PostgreSQL `16.16` (`JSONB` native constraints and PL/pgSQL triggers verified on `competex` and `competex_test`)  
**Total Public Schema Tables After Upgrade:** `77` (`69` Phases 1–9 baseline + `8` new Phase 10 tables)

---

## 1. Design Principles & Reuse Strategy

Stage 3 adds persistent storage for autonomous multi-agent project workspaces, versioned research objectives, execution plans, 4-class findings, normalized evidence links, decision recommendations, human-in-the-loop approvals, and autonomous synthesis reports while reusing existing Phase 3–9 execution and analytics tables:

1. **Zero Duplication of Execution Tracking:** Rather than creating separate run/log tables, Phase 10 reuses `research_executions`, `agent_runs`, and `agent_execution_events` (extended additively with `7` columns on `research_executions` keeping full backward compatibility via `workflow_version = 'phase3_v1'` and nullable Phase 10 foreign keys).
2. **Strict Tenant Isolation (`organization_id`):** Every table enforces `organization_id` foreign keys and composite `(organization_id, id)` unique targets (`uq_*_org_id`) so child tables validate parent references in the exact same organization at the PostgreSQL foreign-key layer.
3. **Cross-Organization Guard on Polymorphic / External Links:** Because nullable links (`simulation_run_id`, `forecast_run_id`, `collection_job_id`, `raw_evidence_id`, `product_id`, `competitor_id`, `price_observation_id`, `review_observation_id`) reference Phase 2–9 tables whose primary keys are single-column `id`, PL/pgSQL triggers (`trg_phase10_rec_external_org` and `trg_phase10_ev_external_org` invoking `fn_enforce_phase10_external_org()`) raise SQLSTATE `23514` (`IntegrityError`) if a referenced entity belongs to a different organization.
4. **Historical Record Preservation:** Projects or objectives referenced by executed `research_executions` or generated `autonomous_research_reports` use `ON DELETE RESTRICT` rather than cascade deletion (`status = 'archived'` + `archived_at` soft archival preserves audit lineage). Unexecuted draft projects without executions or reports can be deleted cleanly.
5. **Optimistic + Pessimistic Approval Concurrency:** `research_approvals` enforces a partial unique index (`uq_research_approvals_active_pending`) permitting at most one `pending` approval per `(organization_id, approval_type, subject_type, subject_id)`, paired with row-level `SELECT ... FOR UPDATE`, integer `version`, and append-only `decision_history` (`apply_approval_transition` and `expire_stale_approvals`).

---

## 2. Entity Relationship Overview

```mermaid
erDiagram
    organizations ||--o{ autonomous_research_projects : "owns"
    research_projects ||--o{ autonomous_research_projects : "optional legacy link"
    autonomous_research_projects ||--o{ research_objectives : "contains"
    autonomous_research_projects ||--o{ research_execution_plans : "scopes"
    research_objectives ||--o{ research_execution_plans : "plans"
    research_execution_plans o|--o{ research_execution_plans : "parent_plan_id"
    autonomous_research_projects ||--o{ research_executions : "groups (RESTRICT)"
    research_objectives ||--o{ research_executions : "targets (RESTRICT)"
    research_execution_plans ||--o{ research_executions : "drives (RESTRICT)"
    research_executions ||--o{ agent_runs : "reused Phase 3 runs"
    research_executions ||--o{ agent_execution_events : "reused Phase 3 events"
    research_executions ||--o{ research_findings : "produces"
    research_findings o|--o{ research_findings : "contradicts_finding_id"
    research_executions ||--o{ research_recommendations : "synthesizes"
    research_executions ||--o{ research_evidence_links : "anchors"
    research_findings ||--o{ research_evidence_links : "grounded by"
    research_recommendations ||--o{ research_evidence_links : "supported by"
    autonomous_research_projects ||--o{ research_approvals : "governs"
    research_executions ||--o{ research_approvals : "pauses for"
    autonomous_research_projects ||--o{ autonomous_research_reports : "archives"
    research_executions ||--o{ autonomous_research_reports : "summarizes"
```

---

## 3. Existing Table Extension (`research_executions`)

Phase 10 extends [ResearchExecution](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/models/agent_research.py#L112) additively so all Phase 3 rows remain valid and unmodified:

| Column | PostgreSQL Type | Nullable | Default | Purpose / Constraint |
|---|---|---|---|---|
| `autonomous_project_id` | `uuid` | `YES` | `NULL` | Composite FK `fk_research_exec_org_auto_proj` (`ON DELETE RESTRICT`) |
| `objective_id` | `uuid` | `YES` | `NULL` | Composite FK `fk_research_exec_org_obj` (`ON DELETE RESTRICT`) |
| `execution_plan_id` | `uuid` | `YES` | `NULL` | Composite FK `fk_research_exec_org_plan` (`ON DELETE RESTRICT`) |
| `selected_agents` | `jsonb` | `NO` | `'[]'::jsonb` | Array check `ck_research_executions_exec_selected_agents_arr` |
| `paused_at` | `timestamp with time zone` | `YES` | `NULL` | Timestamp when execution paused for human gate |
| `pause_reason` | `character varying` | `YES` | `NULL` | Human-readable gate reason (e.g., awaiting approval) |
| `workflow_version` | `character varying` | `NO` | `'phase3_v1'` | Preserves `phase3_v1` compatibility vs Phase 10 workflows |

Additional Phase 10 constraints/enum additions on `research_executions`:
- `uq_research_exec_org_id`: `UNIQUE (organization_id, id)` enabling same-org composite FKs from child tables.
- `ResearchExecutionStatus` extended with `paused` and `awaiting_approval`.

Reused Phase 3 execution tables without schema changes:
- `agent_runs` (per-agent node execution metrics, token usage, retries, input/output summaries).
- `agent_execution_events` (append-only timeline events scoped to `(organization_id, execution_id, agent_run_id)`).

---

## 4. New Phase 10 Tables (8 Tables)

### 4.1 `autonomous_research_projects`
Persistent autonomous research container scoping budgets, markets, target competitors, categories, and human approval defaults.

- **Key Columns:** `id` (`uuid` PK), `organization_id` (`uuid` FK -> `organizations.id`), `legacy_project_id` (`uuid` nullable FK -> `research_projects.id`), `created_by_id` (`uuid` nullable FK -> `users.id`), `name`, `slug`, `description`, `status` (`'active'`, enum: `active`, `archived`), `target_markets` (`jsonb`), `competitor_scope` (`jsonb`), `product_categories` (`jsonb`), `require_plan_approval` (`boolean`, default `false`), `require_action_approval` (`boolean`, default `true`), `default_budget_json` (`jsonb`), `archived_at`, `created_at`, `updated_at`.
- **Unique Constraints:** `uq_auto_research_proj_org_id (organization_id, id)`, `uq_auto_research_proj_org_slug (organization_id, slug)`.
- **Check Constraints:** JSON array validation on `target_markets`, `competitor_scope`, `product_categories`; JSON object validation on `default_budget_json`; valid `status` enumeration.

### 4.2 `research_objectives`
Versioned research question definitions under an autonomous project.

- **Key Columns:** `id`, `organization_id`, `autonomous_project_id`, `created_by_id`, `version` (`integer`, default `1`), `title`, `objective_text` (`text`), `target_countries` (`jsonb`), `competitor_hints` (`jsonb`), `product_categories` (`jsonb`), `research_depth` (`'standard'`), `budget_limits_json` (`jsonb`), `evidence_requirements_json` (`jsonb`), `is_active` (`boolean`, default `true`), `created_at`, `updated_at`.
- **Foreign Keys:** `fk_research_obj_org_proj (organization_id, autonomous_project_id)` -> `autonomous_research_projects` (`ON DELETE CASCADE` when project itself is deleted cleanly as an unexecuted draft).
- **Unique Constraints:** `uq_research_obj_org_id (organization_id, id)`, `uq_research_obj_proj_ver (autonomous_project_id, version)`.
- **Check Constraints:** `version >= 1`, `research_depth` in `('quick', 'standard', 'deep')`, array/object checks on JSONB columns.

### 4.3 `research_execution_plans`
Deterministic, hash-verified research execution plans produced before agent execution (supporting plan revisions via `parent_plan_id` and human approval status).

- **Key Columns:** `id`, `organization_id`, `autonomous_project_id`, `objective_id`, `parent_plan_id` (nullable self-FK), `version` (`integer`, default `1`), `interpreted_objective` (`text`), `selected_agents` (`jsonb`), `research_questions` (`jsonb`), `required_evidence_types` (`jsonb`), `selected_sources` (`jsonb`), `planned_tasks` (`jsonb`), `missing_information` (`jsonb`), `estimated_cost_usd` (`numeric`), `estimated_duration_seconds` (`integer`), `requires_human_approval` (`boolean`, default `false`), `approval_status` (`'not_required'`), `plan_hash` (`character varying`), `created_at`, `updated_at`.
- **Composite Foreign Keys:** `fk_exec_plan_org_proj`, `fk_exec_plan_org_obj`, `fk_exec_plan_org_parent`.
- **Unique Constraints:** `uq_research_exec_plans_org_id (organization_id, id)`, `uq_research_exec_plans_obj_ver (objective_id, version)`.
- **Check Constraints:** `version >= 1`, `estimated_cost_usd IS NULL OR estimated_cost_usd >= 0`, `estimated_duration_seconds IS NULL OR estimated_duration_seconds > 0`, `approval_status` in `('not_required', 'pending', 'approved', 'rejected')`, JSONB array validation across `selected_agents`, `research_questions`, `required_evidence_types`, `selected_sources`, `planned_tasks`, `missing_information`.

### 4.4 `research_findings`
Classified atomic findings enforcing the 4-class evidence taxonomy (`OBSERVED_FACT`, `CALCULATED_RESULT`, `ASSUMPTION`, `AI_INTERPRETATION`) and deduplication per execution.

- **Key Columns:** `id`, `organization_id`, `execution_id`, `agent_name`, `finding_category`, `classification`, `title`, `claim_text`, `structured_payload` (`jsonb`), `market_code`, `currency_code`, `confidence_score` (`numeric`, default `0.500`), `confidence_breakdown` (`jsonb`), `freshness_status` (`'unknown'`), `qa_status` (`'needs_review'`), `qa_notes`, `contradicts_finding_id` (nullable self-FK), `dedup_fingerprint`, `created_at`, `updated_at`.
- **Composite Foreign Keys:** `fk_finding_org_exec (organization_id, execution_id)`, `fk_finding_org_contradiction (organization_id, contradicts_finding_id)`.
- **Unique Constraints:** `uq_research_findings_org_id (organization_id, id)`, `uq_research_findings_exec_fp (execution_id, dedup_fingerprint)`.
- **Check Constraints:** 4-class taxonomy values (`OBSERVED_FACT`, `CALCULATED_RESULT`, `ASSUMPTION`, `AI_INTERPRETATION`), category enumeration, QA status enumeration, `0 <= confidence_score <= 1`, JSONB object checks on `structured_payload` and `confidence_breakdown`.

### 4.5 `research_evidence_links`
Normalized provenance bridge anchoring every finding or recommendation directly to Phase 2–9 database artifacts or retrieved source URLs without copying raw payloads.

- **Key Columns:** `id`, `organization_id`, `execution_id`, `finding_id`, `recommendation_id`, `source_id`, `connector_key`, `source_type`, `source_url`, `collection_job_id`, `raw_evidence_id`, `product_id`, `competitor_id`, `price_observation_id`, `review_observation_id`, `forecast_run_id`, `simulation_run_id`, `market_code`, `currency_code`, `evidence_excerpt`, `collected_at`, `observed_at`, `lineage_metadata` (`jsonb`), `created_at`.
- **Check Constraints:**
  - `ev_link_target_required`: Requires at least one of `finding_id` or `recommendation_id`.
  - `ev_link_source_anchor_required`: Requires at least one verifiable provenance anchor (`source_url`, `source_id`, `collection_job_id`, `raw_evidence_id`, `product_id`, `competitor_id`, `price_observation_id`, `review_observation_id`, `forecast_run_id`, `simulation_run_id`, or `connector_key`).
  - `ev_link_meta_obj`: Ensures `lineage_metadata` is a JSON object.
- **Trigger Enforcement:** `trg_phase10_ev_external_org` validates same-organization ownership across all optional external entity references (`collection_job_id`, `raw_evidence_id`, `product_id`, `competitor_id`, `price_observation_id`, `review_observation_id`, `forecast_run_id`, `simulation_run_id`).

### 4.6 `research_recommendations`
Strategic recommendations synthesized from grounded findings, optionally cross-linked to Phase 7 `simulation_runs` and Phase 9 `forecast_runs`, gated by QA and approval status.

- **Key Columns:** `id`, `organization_id`, `execution_id`, `simulation_run_id`, `forecast_run_id`, `title`, `action_summary`, `rationale`, `priority` (`'medium'`, using `AutonomousRecommendationPriority`), `expected_tradeoffs` (`jsonb`), `risks` (`jsonb`), `assumptions_json` (`jsonb`), `supporting_finding_ids` (`jsonb`), `confidence_score` (`numeric`, default `0.500`), `qa_status` (`'needs_review'`), `approval_status` (`'pending'`), `applied_at`, `applied_result_json` (`jsonb`), `created_at`, `updated_at`.
- **Composite Foreign Key:** `fk_rec_org_exec (organization_id, execution_id)`.
- **Trigger Enforcement:** `trg_phase10_rec_external_org` rejects cross-organization `simulation_run_id` or `forecast_run_id`.
- **Check Constraints:** Priority (`low`, `medium`, `high`, `critical`), QA status, approval status (`not_required`, `pending`, `approved`, `rejected`), confidence in `[0, 1]`, JSONB array/object checks.

### 4.7 `research_approvals`
Auditable Human-in-the-Loop approval gate persistence supporting full state history, optimistic version locking, expiry deadlines, and active-pending uniqueness.

- **Key Columns:** `id`, `organization_id`, `autonomous_project_id`, `execution_id` (nullable), `approval_type`, `subject_type`, `subject_id`, `status` (`'pending'`), `version` (`integer`, default `1`), `requested_by_id`, `decided_by_id`, `summary`, `details_json` (`jsonb`), `decision_reason`, `decision_history` (`jsonb`), `expires_at`, `decided_at`, `created_at`, `updated_at`.
- **Lifecycle Statuses (`ApprovalStatus`):** `pending`, `approved`, `rejected`, `expired`, `cancelled`.
- **Partial Unique Index:** `uq_research_approvals_active_pending` on `(organization_id, approval_type, subject_type, subject_id) WHERE status = 'pending'` prevents concurrent duplicate pending requests while preserving completed historical approval decisions for the same subject.
- **Database Check Constraints:**
  - `approval_status_valid` / `approval_type_valid` / `approval_version_pos` (`version >= 1`).
  - `approval_pending_no_decided_at`: `status != 'pending' OR decided_at IS NULL`.
  - `approval_decided_fields_req`: Non-pending `approved`/`rejected` states require `decided_at IS NOT NULL` and `decided_by_id IS NOT NULL`; `expired`/`cancelled` require `decided_at IS NOT NULL`.
- **Atomic Persistence Helpers:** `apply_approval_transition(...)` (with `SELECT ... FOR UPDATE`, optional `expected_version` optimistic check, expiry enforcement prior to decision, and append-only `decision_history`) and `expire_stale_approvals(...)`.

### 4.8 `autonomous_research_reports`
Immutable persisted summary artifact tracking exact taxonomy counts alongside structured sections, confidence breakdowns, and explicit limitations.

- **Key Columns:** `id`, `organization_id`, `autonomous_project_id`, `execution_id`, `title`, `executive_summary`, `methodology`, `fact_count`, `calculated_count`, `assumption_count`, `interpretation_count`, `sections_json` (`jsonb`), `limitations_json` (`jsonb`), `confidence_breakdown` (`jsonb`), `created_at`, `updated_at`.
- **Composite Foreign Keys:** `fk_auto_report_org_proj (organization_id, autonomous_project_id)` (`ON DELETE RESTRICT`), `fk_auto_report_org_exec (organization_id, execution_id)` (`ON DELETE RESTRICT`).
- **Check Constraints:** Non-negative taxonomy counts (`fact_count >= 0`, `calculated_count >= 0`, `assumption_count >= 0`, `interpretation_count >= 0`), JSONB object/array checks.

---

## 5. Trigger Registration Across Environments

PostgreSQL cross-organization triggers are installed identically across both runtime environments:

1. **Alembic Migration (`20261217_0012`):** Creates `fn_enforce_phase10_external_org()`, idempotently recreates `trg_phase10_rec_external_org` and `trg_phase10_ev_external_org` in `upgrade()`, and drops both triggers and the function cleanly in `downgrade()`.
2. **SQLAlchemy Test Metadata (`Base.metadata.create_all`):** [autonomous_research.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/models/autonomous_research.py) registers PostgreSQL-dialect `after_create` `DDL` listeners on `ResearchRecommendation.__table__` and `ResearchEvidenceLink.__table__` so fresh `create_all()` test runs enforce the exact same database triggers as production migrations.

---

## 6. Reversibility & Verification Summary

- Migration `20261217_0012` is strictly additive on existing tables (`research_executions` columns + unique constraint + `selected_agents` check constraint) and reversible cleanly via `alembic downgrade 20261217_0011`.
- An automated isolated-database test (`test_phase10_alembic_upgrade_downgrade_upgrade_preserves_phase1_to_9_data` in [test_phase10_models_and_migration.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/tests/test_phase10_models_and_migration.py)) verified `0011` -> seed Phase 1 & Phase 3 rows -> `0012` (tables + triggers + preserved rows) -> `0011` (all 8 tables, extended columns, triggers dropped; Phase 1–3 rows preserved) -> `0012` (`head` restored with Phase 1–3 rows preserved).
- Live Compose database `competex` upgraded cleanly from `20261217_0011` to `20261217_0012 (head)` with pre-existing row counts verified unchanged (`18` users, `18` organizations, `260` products, `320` price observations, `36` simulation runs, `6` forecast runs, `1` executive report).
