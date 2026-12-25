# CompeteX AI — Phase 13 Complete 05: Application Security & Hardening

**Secret Pattern Scan (`task-1005`):** **`SECRET_SCAN_CLEAN=0_HITS`** across `backend/app`, `frontend/src`, `infrastructure`, `.github`, and `docs`.

## 1. Critical/High Fix Applied in This Audit
- **SAML XML Signature Wrapping (XSW) Hardening ([sso.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/services/sso.py)):**
  - Enforces **strictly one** direct-child `saml:Assertion` (`len(all_assertions) == 1 and len(direct_assertions) == 1`).
  - Rejects responses containing `> 1` `ds:Signature` element (`saml_xsw_rejected`).
  - When `verify_signature=True`, confirms at least one `ds:Reference/@URI` binds `#<Assertion/@ID>` or `#<Response/@ID>`.
  - Scopes `Issuer`, `Conditions`, `AudienceRestriction`, `SubjectConfirmationData/@Recipient`, and single `NameID` strictly inside the verified `assertion_el`.
  - **Verified:** `test_phase13_complete_saml_xsw_rejects_duplicate_assertion` **PASS** (`task-1004` & `task-1063`) + **`8/8` live RSA-2048 X.509 `xmlsec1 1.2.41` checks PASS** inside rebuilt `competex-backend:p13-complete` (`task-1017`).

## 2. Controls Audited & Verified
- **Authentication & Sessions:** Argon2id hashing, HttpOnly access/refresh cookies, SHA-256 refresh hashes only in `auth_sessions`, `COOKIE_SECURE=true` enforced in `production`, `FOR UPDATE` rotation + token-family reuse detection, Redis `jti` revocation, concurrent caps, `logout-all`, CSRF double-submit + `Origin` validation. Zero JWTs in `localStorage`.
- **Authorization & Governance:** RBAC, org ownership, last-owner `409` protection, cross-tenant `403`/FK trigger denial, `403 SSO_REQUIRED`, MFA `amr` enforcement, encrypted org AI key vault, immutable audit trail, 5-gate HITL approvals.
- **OIDC:** PKCE `S256`, single-use Redis `state`/`nonce`, RSA JWKS, `iss`/`aud`/`exp`/`iat`/`nonce`, SSRF firewall + `follow_redirects=False` on discovery/`token_endpoint`/`jwks_uri`, HTTPS-only endpoints.
- **API & Infrastructure:** Request size limit (`413`), rate limits (`429`), lockout (`429`), non-root backend (`uid=1001`), unprivileged Nginx (`server_tokens off`, lazy DNS, `nosniff` on `/assets/`, strict CSP), TLS 1.2/1.3, S3 HTTPS-only bucket policy, least-privilege `ecs_execution_secrets` & GitHub OIDC.
- **Remaining External Security Checks:** Live HTTPS staging WAF/ALB pen-test, host `trivy`/`pip-audit`/`bandit` scans (run in CI), and live Enterprise IdP tenant validation.
