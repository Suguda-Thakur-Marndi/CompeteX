# CompeteX AI — Phase 10 Autonomous Research API Reference

**Router Prefix:** `/api/v1/autonomous-research`  
**Implementation:** [backend/app/api/v1/autonomous_research.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/api/v1/autonomous_research.py)  
**Total Operations:** `34` FastAPI endpoints (`22` Stage 6 workspace/export + `12` Stage 5 HITL governance/control)  
**Authentication:** Bearer JWT (`CurrentUser`) on every endpoint (`401 Unauthorized` when missing/invalid).

---

## 1. Access Control & Error Semantics

| Status Code | Condition |
|---|---|
| `200 OK` / `201 Created` / `202 Accepted` | Successful read, resource creation, or asynchronous execution launch (`idempotency_key` returns `202` with existing execution when replayed cleanly within the same organization). |
| `401 Unauthorized` | Missing, expired, or invalid JWT access token. |
| `403 Forbidden` | Cross-organization access attempt, insufficient RBAC role (`viewer` denied writes/approvals/recommendation decisions), or Separation-of-Duties violation where requester attempts self-approval when `require_separation_of_duties=true`. |
| `404 Not Found` | Project, objective, plan, execution, recommendation, report, or approval ID missing or inaccessible. |
| `409 Conflict` | Invalid state transition (launching on archived project, deciding an already resolved/expired approval, optimistic lock `expected_version` conflict, resuming pending/rejected/consumed approval, `plan_hash` mismatch, cancelling terminal execution). |
| `422 Unprocessable Entity` | Pydantic schema constraint violation (e.g., blank titles, `max_tokens < 100`). Note: oversized budgets above server hard caps (`max_tokens > 500000`, `max_tool_calls > 60`) are deterministically clamped server-side. |

---

## 2. Dashboard, Projects, Objectives & Plans

| Method | Endpoint Path | Request / Query Summary | Response Schema |
|---|---|---|---|
| `GET` | `/api/v1/autonomous-research/dashboard` | Query: `organization_id` (optional UUID) | `AutonomousDashboardSummaryRead` |
| `POST` | `/api/v1/autonomous-research/projects` | Body: `AutonomousProjectCreateRequest` | `AutonomousProjectDetailRead` (`201`) |
| `GET` | `/api/v1/autonomous-research/projects` | Query: `organization_id`, `status`, `limit`, `offset` | `AutonomousProjectListResponse` |
| `GET` | `/api/v1/autonomous-research/projects/{project_id}` | Path UUID | `AutonomousProjectDetailRead` |
| `PATCH` | `/api/v1/autonomous-research/projects/{project_id}` | Body: `AutonomousProjectUpdateRequest` | `AutonomousProjectRead` |
| `POST` | `/api/v1/autonomous-research/projects/{project_id}/archive` | Path UUID | `AutonomousProjectRead` |
| `PATCH` | `/api/v1/autonomous-research/projects/{project_id}/objective` | Body: `ResearchObjectiveUpsertRequest` (creates new `version + 1`) | `ResearchObjectiveRead` |
| `POST` | `/api/v1/autonomous-research/projects/{project_id}/plans` | Body: `ExecutionPlanGenerateRequest` | `ResearchExecutionPlanRead` (`201`) |
| `POST` | `/api/v1/autonomous-research/plans/{plan_id}/approve` | Body: `PlanApproveRequest` (`reason`) | `ResearchExecutionPlanRead` |

---

## 3. Executions, Traces, Findings, Evidence & Recommendations

| Method | Endpoint Path | Request / Query Summary | Response Schema |
|---|---|---|---|
| `POST` | `/api/v1/autonomous-research/projects/{project_id}/executions` | Body: `AutonomousExecutionStartRequest` (supports `idempotency_key`, governance gate overrides, clamped budgets) | `AutonomousExecutionSummaryRead` (`202`) |
| `GET` | `/api/v1/autonomous-research/executions` | Query: `organization_id`, `project_id`, `status`, `limit`, `offset` | `AutonomousExecutionListResponse` |
| `GET` | `/api/v1/autonomous-research/executions/{execution_id}` | Path UUID | `AutonomousExecutionDetailRead` |
| `GET` | `/api/v1/autonomous-research/executions/{execution_id}/trace` | Path UUID | `ExecutionTraceResponse` (`agent_runs`, `audit_events`) |
| `GET` | `/api/v1/autonomous-research/executions/{execution_id}/findings` | Query: `classification`, `category`, `qa_status`, `limit`, `offset` | `ResearchFindingListResponse` |
| `GET` | `/api/v1/autonomous-research/executions/{execution_id}/evidence` | Query: `source_type`, `limit`, `offset` | `EvidenceLinkListResponse` |
| `GET` | `/api/v1/autonomous-research/executions/{execution_id}/recommendations` | Query: `limit`, `offset` | `ResearchRecommendationListResponse` |
| `GET` | `/api/v1/autonomous-research/recommendations` | Query: `organization_id`, `limit`, `offset` | `ResearchRecommendationListResponse` |
| `POST` | `/api/v1/autonomous-research/recommendations/{recommendation_id}/decision` | Body: `RecommendationDecisionRequest` (`decision`: `approved` \| `rejected`, `reason`) | `ResearchRecommendationRead` |

---

## 4. Reports & Exports

| Method | Endpoint Path | Request / Query Summary | Response |
|---|---|---|---|
| `POST` | `/api/v1/autonomous-research/executions/{execution_id}/report` | Path UUID (idempotent create/return `AutonomousResearchReport`) | `AutonomousReportRead` |
| `GET` | `/api/v1/autonomous-research/reports` | Query: `organization_id`, `project_id`, `execution_id`, `limit`, `offset` | `AutonomousReportListResponse` |
| `GET` | `/api/v1/autonomous-research/reports/{report_id}` | Path UUID | `AutonomousReportRead` |
| `GET` | `/api/v1/autonomous-research/reports/{report_id}/export` | Query: `format` (`json` default \| `pdf`) | JSON bundle (`application/json`) or paginated ReportLab PDF (`application/pdf` with `Content-Disposition: attachment`) |

---

## 5. Human-in-the-Loop Approvals & Runtime Control (Stage 5 Preserved)

| Method | Endpoint Path | Request / Query Summary | Response Schema |
|---|---|---|---|
| `POST` | `/api/v1/autonomous-research/approvals` | Body: `ApprovalCreateRequest` | `ApprovalRead` (`201`) |
| `GET` | `/api/v1/autonomous-research/approvals` | Query: `organization_id`, `project_id`, `execution_id`, `approval_type`, `status`, `limit`, `offset` | `ApprovalListResponse` |
| `GET` | `/api/v1/autonomous-research/approvals/{approval_id}` | Path UUID (auto-checks expiration) | `ApprovalRead` |
| `GET` | `/api/v1/autonomous-research/approvals/{approval_id}/history` | Path UUID | `ApprovalHistoryResponse` |
| `POST` | `/api/v1/autonomous-research/approvals/{approval_id}/decide` | Body: `ApprovalDecisionRequest` (`decision`, `expected_version`, `auto_resume`, `reason`) | `ApprovalRead` |
| `POST` | `/api/v1/autonomous-research/approvals/{approval_id}/approve` | Body: `ApprovalActionRequest` (`expected_version`, `auto_resume`, `reason`) | `ApprovalRead` |
| `POST` | `/api/v1/autonomous-research/approvals/{approval_id}/reject` | Body: `ApprovalActionRequest` | `ApprovalRead` |
| `POST` | `/api/v1/autonomous-research/approvals/{approval_id}/cancel` | Body: `ApprovalCancelRequest` | `ApprovalRead` |
| `GET` | `/api/v1/autonomous-research/executions/{execution_id}/status` | Path UUID | `ExecutionGovernanceStatusRead` |
| `POST` | `/api/v1/autonomous-research/executions/{execution_id}/pause` | Body: `ExecutionPauseRequest` (`reason`) | `ExecutionGovernanceStatusRead` |
| `POST` | `/api/v1/autonomous-research/executions/{execution_id}/resume` | Body: `ExecutionResumeRequest` (`approval_id`, `reason`) | `ExecutionGovernanceStatusRead` |
| `POST` | `/api/v1/autonomous-research/executions/{execution_id}/cancel` | Body: `ExecutionCancelRequest` (`reason`) | `ExecutionGovernanceStatusRead` |
