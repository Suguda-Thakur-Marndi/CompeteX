# CompeteX AI — Phase 10 Autonomous Research Frontend Guide

**Design Language:** Premium Dark Observatory (`#070B14` / Slate-950 surface hierarchy, subtle borders, crisp epistemic status pills)  
**Stack:** React 19, TypeScript, Vite, Tailwind CSS, shadcn/ui (`Badge`, `Tabs`, `Dialog`, `Button`, `Input`, `Label`), React Router v6, TanStack Query v5  
**Source Modules:** [frontend/src/pages/AutonomousResearchPages.tsx](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/frontend/src/pages/AutonomousResearchPages.tsx), [frontend/src/modules/autonomous_research/](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/frontend/src/modules/autonomous_research/AutonomousDashboardModule.tsx)

---

## 1. Routes & Navigation Structure

Registered in [App.tsx](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/frontend/src/App.tsx) under the `Autonomous Agents` sidebar navigation group in [AppLayout.tsx](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/frontend/src/layouts/AppLayout.tsx):

| Route Path | Page Component | Primary Module | Purpose |
|---|---|---|---|
| `/autonomous-research` | `AutonomousResearchDashboardPage` | `AutonomousDashboardModule` | KPI cards (`RESEARCH PROJECTS`, `ACTIVE EXECUTIONS`, `PENDING APPROVALS`, `COMPLETED RUNS`, `FAILED / CANCELLED`), epistemic taxonomy breakdown, deterministic confidence distribution, recent executions, latest recommendations, and governance audit stream. |
| `/autonomous-research/projects` | `AutonomousResearchProjectsPage` | `ProjectsDirectoryModule` | Filterable (`All`, `Active`, `Archived`) campaign list, inline edit modal, archive button, and navigation to project detail or creation. |
| `/autonomous-research/projects/:projectId` | `AutonomousResearchProjectDetailPage` | `ProjectDetailModule` | Project configuration, active versioned objective, historical objective revisions, generated Agent 1 execution plans (`Approve Plan` gate), and execution run history. |
| `/autonomous-research/new` | `AutonomousResearchBuilderPage` | `ObjectiveBuilderModule` | Objective archetypes, scope inputs (markets, competitors, categories), agent allowlist hint selection, research depth preset, budget caps (`max_tool_calls <= 60`, `max_tokens <= 500,000`), governance policy toggles, draft plan preview, and execution launch (`202`). |
| `/autonomous-research/approvals` | `AutonomousResearchApprovalInboxPage` | `ApprovalInboxModule` | Organization-scoped HITL approval queue with filter tabs (`Pending`, `Approved`, `Rejected`, `Expired`, `Cancelled`, `All`) and inline decision navigation. |
| `/autonomous-research/approvals/:approvalId` | `AutonomousResearchApprovalDetailPage` | `ApprovalDetailModule` | Redacted gate context inspector, optimistic lock version indicator (`vN`), expiration timestamp, `Approve` / `Reject` / `Cancel` controls, immutable transition transitions ledger, and linked execution audit events. |
| `/autonomous-research/:id` | `AutonomousResearchDetailPage` | `ExecutionWorkspaceShell` | Persistent execution workspace banner (`phase10_v1`, live polling status, `Pause`/`Resume`/`Cancel`) with 6 nested route tabs below. |
| `/autonomous-research/:id` *(index)* | `AutonomousResearchDetailPage` | `ExecutionOverviewPlanTab` | Interpreted objective, plan hash, selected agents & required evidence, authorized sources, research questions, and missing prerequisite disclosures. |
| `/autonomous-research/:id/execution` | `AutonomousResearchDetailPage` | `ExecutionMonitorPanel` | Agent-by-agent `AgentRun` telemetry, checkpoint node state, token/latency counters, and chronological `AgentExecutionEvent` stream. |
| `/autonomous-research/:id/findings` | `AutonomousResearchDetailPage` | `FindingsEvidencePanel` *(findings view)* | Filterable 4-class findings (`OBSERVED_FACT`, `CALCULATED_RESULT`, `ASSUMPTION`, `AI_INTERPRETATION`), QA status (`verified`, `needs_review`, `rejected`), and contradiction flags. |
| `/autonomous-research/:id/evidence` | `AutonomousResearchDetailPage` | `FindingsEvidencePanel` *(evidence view)* | Verifiable `ResearchEvidenceLink` provenance records linking source URLs, markets, currencies, observation timestamps, products, price/review observations, simulations, and forecasts. |
| `/autonomous-research/:id/recommendations` | `AutonomousResearchDetailPage` | `RecommendationsReportsPanel` | Grounded strategic recommendations with Phase 7/9 anchors, accept/reject review controls, report generation, JSON export, and ReportLab PDF download. |
| `/autonomous-research/:id/approvals` | `AutonomousResearchDetailPage` | `ExecutionApprovalsTab` | Execution-filtered HITL approval gates and deep links to `/autonomous-research/approvals/:approvalId`. |

---

## 2. State Management, Data Integrity & Epistemic UX Rules

- **Service & Hook Layer:** [autonomousResearchService.ts](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/frontend/src/services/autonomousResearchService.ts) and [useAutonomousResearch.ts](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/frontend/src/hooks/useAutonomousResearch.ts) manage authenticated requests (`Authorization: Bearer ...`), query keys, and invalidation after project edits, plan approval, execution launch, pause/resume/cancel, recommendation decisions, and HITL approvals.
- **No Fabricated UI Data:** Confidence percentages render `"Unavailable"` when findings count is zero (`mean_confidence = null`), empty recommendation or review panels display explicit empty states instead of placeholder percentages, and `AI_INTERPRETATION` is visually differentiated (`AI_INTERPRETATION (Non-factual)`).
- **Blob Download Handling:** PDF/JSON report exports use authenticated `fetch()` via `downloadAuthenticatedBlob()` in `autonomousResearchService.ts`, avoiding unauthenticated browser `window.open` URLs.
- **Responsive Verification:** All pages wrap in `min-w-0 max-w-full overflow-x-hidden` shells and were verified in live Playwright Chromium across `1440x900` desktop (`12` routes) and `390x844` mobile (`5` routes) with `0` horizontal overflow (`scrollWidth === innerWidth`).
