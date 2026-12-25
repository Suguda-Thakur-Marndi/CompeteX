# CompeteX AI — Phase 13 Organization Governance (`08`)

**Status:** **`Locally verified`** (schema `20261219_0014`, backend APIs, frontend `/settings` tabs, and automated tests passing).

## 1. Governance Controls Preserved & Verified
- **`organization_security_policies`:**
  - `enforce_sso`, `allow_password_fallback` (blocks password login with `403 SSO_REQUIRED`), `require_mfa_claim`.
  - `session_ttl_minutes`, `refresh_ttl_days`, `max_concurrent_sessions`.
  - `require_approval_for_high_cost`, `require_separation_of_duties` reinforcing Phase 10's 5-gate HITL approval state machine (`plan_scope`, `budget_exceeded`, `scope_change`, `consequential_action`, `strategic_recommendation`).
  - Organization-level encrypted AI provider key vault (`SecretVault` Fernet, never echoed in responses).
- **Role Management (`PATCH /api/v1/organizations/{org_id}/members/{member_id}/role`):** Owner/admin gated; non-owners cannot assign/change `owner`; last `owner` demotion blocked with **`409 Conflict`**.
- **Audit Trail (`enterprise_audit_events`):** Append-only, paginated, secret-scrubbed event ledger with `before`/`after` policy diffs, `request_id`, and truncated `ip_hash`.
- **UI:** Active Sessions, Enterprise SSO, and Governance Policy & Audit tabs in `frontend/src/modules/enterprise/EnterpriseSettingsTabs.tsx` wired into `/settings`.
