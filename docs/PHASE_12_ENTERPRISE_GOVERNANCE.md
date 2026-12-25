# CompeteX AI — Phase 12 Enterprise Governance & Access Control

**Scope:** Stage 5 organization-level security policies, enterprise RBAC role management, SSO enforcement, org-level encrypted AI provider keys, HITL governance controls, and immutable audit trails.

## 1. Data Model (`20261219_0014`)
- `organization_security_policies` — unique per `organization_id`:
  - `enforce_sso`, `allow_password_fallback`, `require_mfa_claim`
  - `session_ttl_minutes` (`5–1440`), `refresh_ttl_days` (`1–90`), `max_concurrent_sessions` (`1–50`)
  - `require_approval_for_high_cost`, `require_separation_of_duties` (reinforcing Phase 10 HITL approval gates)
  - `allowed_ai_providers`, `org_ai_provider`, `org_encrypted_ai_keys` (`SecretVault` Fernet), `org_ai_key_hint`
- `enterprise_audit_events` — append-only, secret-scrubbed audit trail indexed by `(organization_id, created_at)` and `event_type`. Records `actor_user_id`, `event_type`, `target_type`, `target_id`, `outcome`, redacted `details_json`, `request_id`, and privacy-preserving truncated `ip_hash`.

## 2. API Endpoints (`backend/app/api/v1/enterprise.py`)

| Method & Path | Role Required | Behavior |
|---|---|---|
| `GET /api/v1/organizations/{org_id}/security-policy` | Any org member | Reads active policy (returns safe defaults if uncustomized); never returns encrypted AI key. |
| `PUT /api/v1/organizations/{org_id}/security-policy` | `owner` / `admin` | Updates policy, encrypts org AI key in `SecretVault`, records `policy_updated` audit event with `before`/`after` diff. |
| `PATCH /api/v1/organizations/{org_id}/members/{member_id}/role` | `owner` / `admin` | Updates member role; **blocks non-owners from assigning/changing `owner`**, **blocks demoting the last `owner` (`409 Conflict`)**, records `role_updated` audit event. |
| `GET /api/v1/organizations/{org_id}/audit-events` | `owner` / `admin` | Paginated (`limit`/`offset`), filterable (`event_type`, `outcome`), tenant-isolated audit trail. |

## 3. Enforcement Points
- **Password login SSO enforcement (`services/auth.py`):** When any organization a user belongs to sets `enforce_sso=true` and `allow_password_fallback=false`, password login is rejected with `403 SSO_REQUIRED` and audited (`password_login_blocked_by_sso_policy`).
- **MFA claim enforcement (`services/sso.py`):** When `require_mfa_claim=true`, OIDC ID tokens lacking an MFA `amr` entry are denied (`403`).
- **HITL approval governance:** Phase 10's 5-gate human-in-the-loop approval state machine (`plan_scope`, `budget_exceeded`, `scope_change`, `consequential_action`, `strategic_recommendation`), separation-of-duties checks, anti-replay, and tenant FK triggers remain strictly preserved.

## 4. Verification Status
- **Locally verified:** Automated integration test (`test_phase12_stages3_4_5_auth_sso_governance.py`) verified policy update, encrypted AI key omission from responses, `403 SSO_REQUIRED` password blocking, `409` last-owner demotion guard, and audit trail records (`sso_config_updated`, `policy_updated`, `password_login_blocked_by_sso_policy`).
- **UI implemented:** `EnterpriseSsoPanel` and `GovernancePolicyAuditPanel` added as tabs inside `/settings` (`SettingsPage.tsx`).
