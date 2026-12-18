# CompeteX AI — Phase 10, Stage 5 Architecture & Governance
## Human-in-the-Loop Approval, Checkpoint Pause/Resume & Safety Controls

**Stage:** Phase 10 — Stage 5 (`PASSED`)  
**Migration Baseline Reused:** `20261217_0012_phase10_autonomous_decision_agents.py` (no schema migration added in Stage 5)  
**Primary Modules:**
- [approvals.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/autonomous_research/approvals.py) (`ApprovalGovernanceService`, `run_approval_expiration_tick`, `sanitize_approval_payload`, `validate_same_org_references`, `is_separation_of_duties_required`, `record_audit_event`)
- [gates.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/autonomous_research/gates.py) (`requires_plan_gate`, `requires_action_gate`, `run_plan_approval_gate`, `run_action_approval_gate`)
- [graph.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/autonomous_research/graph.py) (conditional `plan_approval_gate` & `action_approval_gate` edges + manual pause boundary check)
- [service.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/autonomous_research/service.py) (`AutonomousResearchService` checkpoint inspection & `Command(resume=..., update=...)` resumption)
- [research_manager.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/jobs/research_manager.py) (`expire_and_recover_approvals`, scheduler expiration sweep, `signal_pause`/`clear_pause`, cancel cascade)
- [autonomous_research.py (models)](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/models/autonomous_research.py) (`ResearchApproval`, `ApprovalType`, `ApprovalStatus`, `apply_approval_transition`, `expire_stale_approvals`)

---

## 1. Supported Approval Scenarios (`ApprovalType`)

Stage 5 implements and verifies all five Stage 3 `ApprovalType` gates across pre-domain (`plan_approval_gate`) and post-decision (`action_approval_gate`) checkpoints:

| `ApprovalType` | Graph Gate Node | Trigger Condition | Effect on Approval | Effect on Rejection |
|---|---|---|---|---|
| `plan_scope` | `plan_approval_gate` | Project `require_plan_approval=True` or state flag (`require_plan_approval`) | Marks plan `approved` and continues checkpoint to `discovery` / domain branches | Terminates execution (`CANCELLED`) and marks plan `rejected` |
| `budget_exceeded` | `plan_approval_gate` / `action_approval_gate` | `require_budget_approval` (including configured auto-approval thresholds) or `require_action_budget_approval` | Authorizes extended execution and resumes graph progression | Pre-domain: terminates (`CANCELLED`). Post-decision: read-only safe redirect |
| `scope_change` | `plan_approval_gate` | `require_scope_change_approval` or non-empty `proposed_scope_changes` | Applies expanded `target_countries` / `target_urls` / `selected_agents` | Safe redirect (`redirect_narrow_scope`): restores `baseline_scope` and continues |
| `consequential_action` | `action_approval_gate` | Non-empty `consequential_actions` with `require_action_approval=True` | Authorizes downstream actions & recommendations before synthesis | Safe redirect: clears `consequential_actions`, marks recommendations `rejected`, completes read-only synthesis |
| `strategic_recommendation` | `action_approval_gate` | `require_recommendation_approval=True` with generated recommendations | Sets recommendation `approval_status="approved"` & records `applied_at` | Sets recommendation `approval_status="rejected"` (`applied_at=None`), preserves read-only synthesis |

> [!NOTE]
> When neither `requires_plan_gate(state)` nor `requires_action_gate(state)` is triggered, LangGraph conditional routing skips both gate nodes completely, preserving Stage 4 node trajectories verbatim.

---

## 2. Approval State Machine

```mermaid
stateDiagram-v2
    [*] --> pending: Created via gate interrupt or POST /approvals
    pending --> pending: Duplicate request on same subject (idempotent return)
    pending --> approved: Authorized human approve / decide
    pending --> rejected: Authorized human reject / decide
    pending --> expired: TTL elapsed (background sweep or lazy read/resume check)
    pending --> cancelled: Explicit approval cancel or parent execution cancel
    approved --> approved: Resume past gate sets consumed_at once (anti-replay enforced)
    expired --> [*]: Attached awaiting_approval execution reconciled to cancelled
    cancelled --> [*]
    rejected --> [*]
```

Every transition uses `apply_approval_transition(...)` in PostgreSQL with `SELECT ... FOR UPDATE` and `.execution_options(populate_existing=True)`:
- Prevents stale identity-map reads under `expire_on_commit=False` async sessions.
- Serializes concurrent `/approve` and `/reject` requests so exactly one commits and any conflicting concurrent transaction raises `ConflictError` (`409 Conflict`).
- Appends `{from_status, to_status, actor_id, reason, timestamp, version}` entries to `decision_history` and increments optimistic lock `version`.

---

## 3. LangGraph Checkpointed Pause / Resume Architecture

1. **First Gate Pass (`should_interrupt=True`)**:
   - `_prepare_gate_interrupt` creates or reuses an active `ResearchApproval` row with `details_json["gate_node"]` and `details_json["interrupt_issued"] = True`, sets `ResearchExecution.status = "awaiting_approval"`, `paused_at`, `pause_reason`, and `current_node`, and commits before calling `langgraph.types.interrupt(approval_payload)`.
   - `service.execute_run` catches `"__interrupt__"` or `GraphBubbleUp` cleanly without treating pausing as a failure.
2. **Process Restart & Durable Checkpointer**:
   - Production API / `ResearchExecutionManager` uses `AsyncPostgresSaver` or Windows `ProactorEventLoop`-compatible `ThreadBridgedPostgresSaver` storing checkpoints in PostgreSQL (`checkpoints`, `checkpoint_writes`, `checkpoint_blobs`).
   - On worker startup (`start_worker`) and periodically in `_scheduler_loop`, `ResearchExecutionManager.expire_and_recover_approvals()` runs `run_approval_expiration_tick(...)` to expire overdue requests and safely re-enqueue waiting executions with newly decided unconsumed approvals while keeping `phase3_v1` behavior isolated.
3. **Checkpoint Resumption (`Command(resume=..., update=...)`)**:
   - Before invoking `Command(resume=...)`, `service.execute_run` calls `gov.verify_approval_for_resume(...)`.
   - When `Command(resume=...)` re-enters the paused gate node cleanly (without re-running `planner`), `_prepare_gate_interrupt` finds the decided, unconsumed gate approval (`consumed_at is None`), re-enters `interrupt(approval_payload)` so LangGraph consumes the matching resume value, verifies again with `consume=True` to stamp `details_json["consumed_at"]` and `details_json["consumed_execution_id"]`, and updates `execution.status = "running"`.
   - If a resume attempt is blocked by `ConflictError` (e.g., pending, expired, cancelled, already consumed, wrong gate, or stale `plan_hash`), `service.execute_run` restores `prev_status` (`prev_paused_at`, `prev_pause_reason`) so executions never stay stranded in `running`, records a `resume_failure` audit event, and returns an error status.

---

## 4. Security, Isolation & Governance Controls

- **RBAC Enforcement**: Only `WRITE_ROLES` (`owner`, `admin`, `member`) can request approvals, decide (`approve`/`reject`), cancel approvals, pause, resume, or cancel executions. `viewer` role receives HTTP `403`.
- **Tenant Isolation**: Every approval, history lookup, execution control call, and evidence reference is validated against `organization_id` (`require_organization_membership`, `validate_same_org_references`, and Stage 3 DB cross-org triggers). Cross-organization evidence UUIDs raise `AuthorizationError` (`403`).
- **Separation of Duties (SoD)**: Controlled by project config (`default_budget_json.require_separation_of_duties`), approval flag, or global setting `autonomous_approval_require_separation_of_duties`. When active, the requester (`requested_by_id == actor_id`) cannot approve their own request (`403`).
- **Anti-Replay, Cross-Gate & Anti-Stale Protection**:
  - `verify_approval_for_resume` rejects re-use of an approval belonging to a different `execution_id` or different `gate_node`, or already stamped with `details_json["consumed_at"]`.
  - Records `plan_hash` in `details_json["plan_hash"]` and rejects stale approvals if the bound `ResearchExecutionPlan.plan_hash` has mutated (`409 Conflict`).
- **Credential Redaction & Safe Telemetry**:
  - `sanitize_approval_payload` and `_sanitize_error_message` recursively redact sensitive keys (`api_key`, `password`, `token`, `connector_credentials`, etc.) and secret patterns (`sk-*`, `AIza*`, `AQ.*`) from approval summaries, `details_json`, and audit events.
  - `ExecutionGovernanceStatusRead` exposes bounded progress telemetry (`has_checkpoint`, `checkpoint_step`, `completed_agents`, `node_statuses`, `pending_gate_node`, `pending_approvals`) without raw LangGraph internal state blobs.

---

## 5. Configuration & Known Scope Boundaries

- **Settings Added ([config.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/core/config.py))**:
  - `autonomous_approval_default_ttl_hours` (default `72`)
  - `autonomous_approval_require_separation_of_duties` (default `False`)
  - `autonomous_approval_max_auto_tool_calls` (default `None`)
  - `autonomous_approval_max_auto_cost_usd` (default `None`)
- **Stage 5 Scope Boundary**: Frontend Observatory HITL pages, autonomous research CRUD project/objective creation REST endpoints, and live-LLM end-to-end tests are deferred to subsequent Phase 10 stages cleanly (`Stage 5` covers backend HITL governance, checkpoint pause/resume, recovery, and approval/control APIs).
