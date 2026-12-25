# CompeteX AI — Phase 13 Enterprise SSO Report

**Verification Level:** `Implemented` / `Static validation passed` / `Local Docker verified` — **`Enterprise SSO live IdP login verified: NO`** (no Microsoft Entra ID, Google Workspace, or Okta tenant credentials configured).

## 1. Phase 13 Hardening Implemented
1. **OIDC Callback SSRF & Redirect Firewall ([enterprise.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/api/v1/enterprise.py)):**
   - Added `await validate_external_url(cfg.token_endpoint)` and `await validate_external_url(cfg.jwks_uri)` before token exchange and JWKS fetch.
   - Set `follow_redirects=False` on `httpx.AsyncClient` to prevent SSRF redirect bypasses.
2. **OIDC Discovery HTTPS Enforcement ([sso.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/services/sso.py)):**
   - Rejects discovered `authorization_endpoint`, `token_endpoint`, or `jwks_uri` that do not use `https://` in `staging`/`production` (`502 SSO_INSECURE_ENDPOINT`).
3. **SAML 2.0 XML-DSig Binding (`xmlsec1 1.2.41` baked into `competex-backend:p13-prod`):**
   - Added `verify_saml_xml_signature(xml_bytes, idp_certificate_pem)` executing `xmlsec1 --verify --enabled-reference-uris empty,same-doc` against IdP X.509 PEM certificate in isolated temp files.
   - Fails closed (`501 SAML_XMLSEC_REQUIRED`) when `xmlsec1` is unavailable, or `401` on invalid signature/missing PEM.
   - Enabled in both `staging` and `production` inside `POST /api/v1/auth/sso/{org_slug}/saml/acs`.
4. **SAML Audience, Recipient, `NotBefore` & Replay Protection:**
   - `parse_and_validate_saml_response()` now validates `NotBefore`, `NotOnOrAfter`, `AudienceRestriction/Audience` against SP Entity ID, `SubjectConfirmationData/@Recipient` against ACS URL, and extracts `assertion_id`.
   - `consume_saml_assertion_id()` performs atomic single-use `SET key "1" NX EX ttl` in Redis (with in-memory fallback) to strictly reject replayed assertions (`401`) and emit `saml_replay_rejected` security metric.
5. **Security Metrics Wiring:** Emits `sso_login_failed`, `saml_xxe_rejected`, `saml_signature_invalid`, and `saml_replay_rejected` into Prometheus -> `CompeteXSuspiciousSsoActivity`.

## 2. Verification Summary
- **`xmlsec1` inside `competex-backend:p13-prod`:** Confirmed `xmlsec1 1.2.41 (openssl)`.
- **Automated Tests:** Covered by `test_phase12_stages3_4_5_auth_sso_governance.py` and `test_phase13_cloud_security_ops.py` (Audience mismatch, Recipient mismatch, replay rejection, fail-closed `xmlsec1` guard).
- **Remaining External Prerequisite:** Register real redirect URI `https://<staging-domain>/api/v1/auth/sso/<org-slug>/callback` in Microsoft Entra ID / Google Workspace / Okta, enter client ID/secret via `/settings` -> Enterprise SSO, and complete an interactive login + MFA `amr` + logout test.
