# CompeteX AI — Phase 13 Final 05: Application Security Audit

**Date:** `2026-12-23`  
**Secret Scan:** **`SECRET_SCAN_HITS=0`** across `backend/app`, `frontend/src`, `infrastructure`, `.github`; zero tracked `.env`, `*.tfvars`, `*.pem`, or `*.key` files.  
**Frontend Dependency Audit:** `npm audit --omit=dev --audit-level=high` -> **`found 0 vulnerabilities`** (`EXIT=0`).  
**Backend Dependency Check:** `pip check` -> **`No broken requirements found`** (`EXIT=0`). *(Note: `pip-audit` and `trivy` are not installed on Windows host; both are enforced in GitHub Actions [ci.yml](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/.github/workflows/ci.yml) / [deploy.yml](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/.github/workflows/deploy.yml).)*

## 1. Security Controls Verified
### Authentication & Sessions
- Argon2id password hashing (`argon2-cffi`), automatic rehash check, lockout (`429 AUTH_LOCKED`).
- HttpOnly `competex_access_token` (`/`), HttpOnly `competex_refresh_token` (`/api/v1/auth`), readable double-submit `competex_csrf_token` (`/`). `SameSite=lax` default; `COOKIE_SECURE=true` enforced in `production` (advisory added for `staging`).
- Zero JWT in `localStorage` (`frontend/src/services/apiClient.ts` actively purges legacy keys and `getToken()` always returns `null`).
- Refresh token rotation (`FOR UPDATE`), SHA-256 hashed storage, reuse detection revoking entire token family, Redis `jti` revocation, concurrent session cap, `logout` and `logout-all`.
- CSRF double-submit + `Origin` allowlist check enforced on cookie-authenticated mutations.
- Proxy-aware IP hashing (`_resolve_client_ip`) **fixed** across `auth.py` and `enterprise.py`.
- *Open Low-severity tradeoff:* `is_token_revoked()` in `backend/app/core/security.py` fails open on transient `RedisError`.

### Authorization & Governance
- RBAC roles, org membership checks, last-owner demotion `409` guard, admin/owner-only SSO and governance endpoints, `403 SSO_REQUIRED` password-login block when `enforce_sso=true` and `allow_password_fallback=false`, MFA `amr` claim enforcement, secret-scrubbed immutable audit trail (`enterprise_audit_events`), 5-gate HITL approvals.
- Live DB integrity confirms `cross_tenant_evidence_links: 0`, `cross_tenant_approvals: 0`, `orphan_*: 0`.

### OIDC / OAuth 2.0
- RFC 7636 PKCE `S256`, single-use **atomic Redis `GETDEL` state** (**fixed** TOCTOU race in `sso.py`), nonce check, RSA-only JWKS verification (`RS256`/`RS384`/`RS512` — blocks `alg: none` & `HS256` confusion), `iss`/`aud`/`exp`/`iat`/`sub`/`nonce` required, verified-email check.
- SSRF firewall (`validate_external_url`) + `follow_redirects=False` on discovery, `token_endpoint`, and `jwks_uri`.
- URL scheme validation (**fixed**) on `authorization_endpoint`/`saml_sso_url` in `upsert_config()`.
- Cross-tenant pre-account-takeover guard (**fixed**): rejects email-based linking of an existing account when `allowed_domains` is empty and no prior `(issuer, subject)` link exists.
- No `localhost` callback fallback in `staging`/`production` (**fixed** via `resolve_sso_callback_base_url()`).

### SAML 2.0
- XXE defense (`<!doctype`/`<!entity` rejected `422`).
- XSW defense: strictly 1 direct-child `saml:Assertion`, rejects `>1` `ds:Signature`, binds `ds:Reference/@URI` to `Assertion`/`Response` `ID`, scopes all claim reads inside `assertion_el`.
- **Fixed in this execution:** `<samlp:StatusCode>` must be `...status:Success`; `NameID` rejects nested XML elements; when `verify_signature=True` (`staging`/`production`), `Destination`, `Conditions`/`NotOnOrAfter`, `AudienceRestriction`, and `Recipient` are **strictly required** (never silently skipped).
- Atomic Redis `SET NX EX` replay prevention (`consume_saml_assertion_id`).
- Verified **`10/10` live `xmlsec1 1.2.41` XML-DSig checks PASS** inside `competex-backend:p13-complete` mounting patched `sso.py`.

### Application & Infrastructure
- SQLAlchemy ORM parameterized queries, security headers (`X-Content-Type-Options`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`, `CSP`, conditional Nginx `HSTS` **fixed**), request size limit (`413`), tiered Redis rate limits (`429`), upload extension/MIME/size/XXE validation, Fernet secret vault, Sentry PII scrubber, non-root containers (`uid=1001` backend, `nginx-unprivileged` frontend), KMS/TLS encryption, S3 public-access block + HTTPS-only policy.
- *Open Infrastructure Note:* ElastiCache Redis AUTH (`user_group_ids`) not yet attached in Terraform (kept out of HCL to prevent secret-in-state).
