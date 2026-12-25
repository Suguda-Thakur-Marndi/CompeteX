# CompeteX AI — Phase 12 Session Security Report

**Scope:** Stage 4 migration of browser authentication away from persistent `localStorage` JWT storage to HttpOnly Secure cookies, rotating refresh tokens with reuse detection, double-submit CSRF defense, concurrent session caps, and global logout.

## 1. Cookie & Token Architecture

| Artifact | Flags | Storage | Purpose |
|---|---|---|---|
| `competex_access_token` | `HttpOnly`, `Secure` (prod/staging or `COOKIE_SECURE=true`), `SameSite=Lax`, `Path=/` | Browser cookie jar (inaccessible to JS) | Short-lived JWT access token (`30m` prod default). |
| `competex_refresh_token` | `HttpOnly`, `Secure`, `SameSite=Lax`, `Path=/api/v1/auth` | Browser cookie jar; **SHA-256 hash only** in `auth_sessions` | Rotating opaque token (`14d` default). |
| `competex_csrf_token` | readable (`HttpOnly=False`), `Secure`, `SameSite=Lax`, `Path=/` | Browser cookie jar + `X-CSRF-Token` header | Double-submit CSRF proof on mutating requests. |
| Legacy `localStorage.competex_access_token` | — | **Actively purged & never written** | Clean migration for returning browsers. |

*Backward compatibility:* `Authorization: Bearer <jwt>` continues to work for CLI tools, automation scripts, and existing API integrations.

## 2. CSRF Defense (`CSRFProtectionMiddleware`)
- Enforced on every mutating method (`POST`, `PUT`, `PATCH`, `DELETE`) when authenticating via ambient cookies (Bearer-header API calls are immune and bypassed cleanly).
- Exempts strictly pre-session public endpoints: `/auth/login`, `/auth/register`, `/saml/acs`, and `/auth/sso/*/initiate`.
- Constant-time `hmac.compare_digest(cookie_csrf, header_csrf)` (`403 CSRF_VALIDATION_FAILED` on missing/mismatch).
- Validates `Origin` against configured `CORS_ORIGINS` when present (`403 CSRF_ORIGIN_MISMATCH`).
- Emits Prometheus security metric events (`csrf_rejected`, `csrf_origin_rejected`) feeding `CompeteXSessionCsrfOrReuseAlert`.

## 3. Refresh-Token Rotation & Reuse Detection (`SessionService`)
- `POST /api/v1/auth/refresh` locks the `auth_sessions` row `FOR UPDATE`, marks the old token `revoked_at` (`reason='rotated'`), blacklists the previous access `jti` in Redis, mints a fresh token pair in the same `token_family_id`, and sets rotated HttpOnly cookies atomically.
- **Reuse detection:** Presenting a previously rotated/revoked refresh token triggers immediate revocation of the **entire `token_family_id`**, invalidates active access `jti`s in Redis, writes a `session_reuse_detected` audit event, and returns `401`.
- **Concurrent session cap:** Enforces `max_concurrent_sessions_per_user` (`10` default) by revoking oldest excess active sessions.
- **Session controls:** `GET /api/v1/auth/sessions`, `DELETE /api/v1/auth/sessions/{session_id}`, `POST /api/v1/auth/logout`, and `POST /api/v1/auth/logout-all`.

## 4. Frontend Integration
- `frontend/src/services/apiClient.ts` sends `credentials: 'include'`, attaches `X-CSRF-Token` from `document.cookie` on mutating requests, performs **transparent single-flight refresh** on `401`, retries once on success, and triggers session-expired UX only if refresh fails for a previously authenticated user.
- `frontend/src/modules/enterprise/EnterpriseSettingsTabs.tsx` exposes Active Sessions list, single-session revoke, and Sign Out All Devices inside `/settings`.

## 5. Verification Status
- **Locally verified (Backend `test_phase12_stages3_4_5_auth_sso_governance.py`):** HttpOnly cookie flags, cookie-only `/auth/me`, CSRF `403` rejection without header, CSRF pass with matching header, refresh rotation producing distinct token, **revoked-token replay revoking family (`401`)**, active session list (zero hash leakage), and `logout-all` invalidating all sessions.
- **Locally verified (Frontend `productionUx.test.tsx`):** `authStorage.getToken() === null`, legacy `localStorage` purge, `credentials: 'include'`, `X-CSRF-Token` header attachment, single-flight `401` refresh retry, and fallback unauthorized callback.
- **Staging/Production HTTPS `Secure` flag:** Enforced in `config.py` + `docker-compose.prod.yml`; live browser test over HTTPS TLS awaits real cloud TLS ingress.
