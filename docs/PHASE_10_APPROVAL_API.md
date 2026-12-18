# CompeteX AI — Phase 10, Stage 5 REST API Reference
## Autonomous Research Governance & Execution Control (`/api/v1/autonomous-research`)

**Router Module:** [autonomous_research.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/api/v1/autonomous_research.py)  
**Pydantic Contracts:** [schemas.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/autonomous_research/schemas.py)  
**Mount Point:** [router.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/api/v1/router.py) under `/api/v1/autonomous-research`  
**OpenAPI Exposure:** Verified live (`11` paths / `12` operations) on `http://127.0.0.1:8000/openapi.json`  

---

## 1. Authentication, Tenant Isolation & Error Contract

- **Authentication:** All 12 operations require valid JWT Bearer authentication (`CurrentUser`). Unauthenticated requests fail with HTTP `401` (`AUTHENTICATION_ERROR`).
- **Tenant Isolation:** Organization membership is checked against the caller's user ID via `require_organization_membership`. Cross-organization access returns HTTP `403`.
- **RBAC Write Gate:** Mutating operations (`POST /approvals`, `/decide`, `/approve`, `/reject`, `/cancel`, `/executions/{id}/pause|resume|cancel`) require `WRITE_ROLES` (`owner`, `admin`, `member`); `viewer` receives HTTP `403`.
- **Standard Status Codes:**
  - `200 OK` / `201 Created`: Successful operation returning sanitized `ApprovalRead`, `ApprovalListResponse`, `ApprovalHistoryResponse`, or `ExecutionGovernanceStatusRead`.
  - `401 Unauthorized`: Missing or invalid bearer token.
  - `403 Forbidden`: Insufficient RBAC role (`viewer`), non-member organization access, cross-organization evidence UUIDs, or Separation-of-Duties self-approval violation.
  - `404 Not Found`: Unknown `approval_id` or `execution_id`.
  - `409 Conflict`: Concurrent state conflict / optimistic `expected_version` mismatch, terminal (`approved`/`rejected`/`expired`/`cancelled`) approval decision attempt, or blocked resume (pending/expired/cancelled/consumed/replay/stale `plan_hash`).
  - `422 Unprocessable Entity`: Schema validation error.

---

## 2. Approval Management Endpoints

### `POST /api/v1/autonomous-research/approvals` (`201 Created`)
Create or idempotently reuse an active pending approval request, validating same-organization evidence (`validate_same_org_references`) and sanitizing secrets. Optionally pauses the target execution (`pause_execution=True` by default).

- **Request Body (`ApprovalCreateRequest`):**
  - `organization_id: UUID`
  - `autonomous_project_id: UUID | None`
  - `execution_id: UUID | None`
  - `approval_type: ApprovalType` (`budget_exceeded` | `plan_scope` | `scope_change` | `consequential_action` | `strategic_recommendation`)
  - `subject_type: str` (2..48 chars), `subject_id: UUID`
  - `summary: str` (3..500 chars), `reason: str | None`
  - `requested_action: dict`, `details: dict`, `evidence_references: list[EvidenceRefInput]`
  - `ttl_hours: int | None` (1..720), `expires_at: datetime | None`
  - `pause_execution: bool = True`, `require_separation_of_duties: bool | None = None`
- **Response (`ApprovalRead`)**: Includes `id`, `organization_id`, `autonomous_project_id`, `execution_id`, `approval_type`, `subject_type`, `subject_id`, `status`, `version`, `requested_by_id`, `decided_by_id`, redacted `summary`/`details_json`/`decision_history`, `expires_at`, `decided_at`, `created_at`, `updated_at`.

### `GET /api/v1/autonomous-research/approvals` (`200 OK`)
List approval requests scoped strictly to the caller's authorized organizations (with automatic non-auto-requeue overdue expiry sweep prior to read).

- **Query Parameters:** `organization_id`, `project_id`, `execution_id`, `approval_type`, `status`, `limit` (`1..200`, default `50`), `offset` (`>=0`, default `0`).
- **Response (`ApprovalListResponse`)**: `{ "items": ApprovalRead[], "total": int, "limit": int, "offset": int }`.

### `GET /api/v1/autonomous-research/approvals/{approval_id}` (`200 OK`)
Retrieve one tenant-scoped `ApprovalRead` record cleanly after checking overdue TTL expiration.

### `GET /api/v1/autonomous-research/approvals/{approval_id}/history` (`200 OK`)
Retrieve immutable transition log (`decision_history`) and sanitized audit trail (`AgentExecutionEvent` rows) for the approval and its attached execution (`ApprovalHistoryResponse`).

### `POST /api/v1/autonomous-research/approvals/{approval_id}/decide` (`200 OK`)
Submit `"approved"` or `"rejected"` decision (`ApprovalDecisionRequest`: `decision`, `reason`, `expected_version`, `auto_resume=True`).
- Enforces `WRITE_ROLES` and Separation of Duties (`403` when `requested_by_id == current_user.id` under active SoD policy).
- Uses PostgreSQL `FOR UPDATE` row locking (`409` on concurrent race or `expected_version` mismatch).
- When `decision="approved"` and `auto_resume=True`, sets awaiting execution to `queued` and pushes to Redis queue cleanly (catching queue failures into `resume_failure` audit events rather than stranding state).
- When `decision="rejected"`, terminates `plan_scope` / pre-domain `budget_exceeded` to `cancelled`, or preserves safe-redirect `awaiting_approval` state (`scope_change`, `consequential_action`, `strategic_recommendation`).

### `POST /api/v1/autonomous-research/approvals/{approval_id}/approve` (`200 OK`)
Explicit approval shortcut (`ApprovalActionRequest`: `reason`, `expected_version`, `auto_resume=True`).

### `POST /api/v1/autonomous-research/approvals/{approval_id}/reject` (`200 OK`)
Explicit rejection shortcut (`ApprovalActionRequest`: `reason`, `expected_version`, `auto_resume=True`).

### `POST /api/v1/autonomous-research/approvals/{approval_id}/cancel` (`200 OK`)
Cancel an active `pending` approval (`ApprovalCancelRequest`: `reason`, `expected_version`), returning `409 Conflict` if already decided, expired, or cancelled.

---

## 3. Execution Pause / Resume / Cancel Endpoints

### `GET /api/v1/autonomous-research/executions/{execution_id}/status` (`200 OK`)
Return `ExecutionGovernanceStatusRead` with redacted checkpoint metadata (`has_checkpoint`, `checkpoint_step`, `completed_agents`, `node_statuses`, `pending_gate_node`), `pending_approvals`, `latest_approval`, and action affordance flags (`can_pause`, `can_resume`, `can_cancel`). Raw internal graph state payloads are never exposed.

### `POST /api/v1/autonomous-research/executions/{execution_id}/pause` (`200 OK`)
Request manual pause (`ExecutionPauseRequest`: `reason`) on `pending` / `queued` / `running` executions, setting Redis/in-memory pause signal (`signal_pause`) and persisting `paused` / pause audit event. Returns updated `ExecutionGovernanceStatusRead`.

### `POST /api/v1/autonomous-research/executions/{execution_id}/resume` (`200 OK`)
Safely resume a `paused`, `awaiting_approval`, `failed`, `cancelled`, or `partially_completed` execution (`ExecutionResumeRequest`: `approval_id`, `reason`).
- Calls `verify_approval_for_resume` enforcing zero pending approvals, non-expired/non-cancelled/approved status, anti-replay (`consumed_at is None` and matching `execution_id` / `gate_node`), and stale `plan_hash` check (`409` on any violation, logged as `resume_failure`).
- Clears Redis pause/cancel markers, marks `queued`, emits `execution_resumed`, and dispatches via `ResearchExecutionManager`.

### `POST /api/v1/autonomous-research/executions/{execution_id}/cancel` (`200 OK`)
Cancel a `pending`, `queued`, `running`, `paused`, or `awaiting_approval` execution (`ExecutionCancelRequest`: `reason`), atomically cancelling any attached `pending` approvals (`approval_cancelled`) and signalling worker cancellation cleanly.

---

## 4. Audit Event Types Emitted (`AgentExecutionEvent`)

- `approval_requested`
- `execution_paused`
- `approval_approved`
- `approval_rejected`
- `approval_expired`
- `approval_cancelled`
- `execution_resumed`
- `execution_cancelled`
- `resume_failure`
