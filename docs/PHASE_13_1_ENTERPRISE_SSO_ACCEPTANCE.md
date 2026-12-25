# CompeteX AI — Phase 13.1 Enterprise SSO Acceptance Report

**Live Enterprise IdP Login Status:** **`NOT VERIFIED` (`BLOCKED`)** *(no Microsoft Entra ID, Google Workspace, or Okta test tenant credentials configured)*  
**Local Cryptographic `xmlsec1 1.2.41` SAML Verification Status:** **`PASSED (8/8)`** inside baked `competex-backend:p13-1`!

## 1. Phase 13.1 SAML Hardening Implemented
- Added `expected_destination` (`samlp:Response/@Destination`) validation to `parse_and_validate_saml_response()` in [sso.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/services/sso.py) and wired `expected_destination=expected_recipient` in [enterprise.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/api/v1/enterprise.py).
- Rebuilt **`competex-backend:p13-1`** cleanly in **`49s`** (cached Playwright/deps layer — **17.5× faster** than uncached rebuilds!).

## 2. Live Baked-Image `xmlsec1 1.2.41` Cryptographic Verification (`task-831`)
Executed `saml_xmlsec_live_test.py` with ephemeral RSA-2048 X.509 certificate directly inside **`competex-backend:p13-1`** (zero bind mounts, zero `PYTHONPATH` override):

| Test Case | Result |
|---|---|
| Valid RSA-2048 signed SAML XML (Issuer, Audience, Recipient, Destination, time window) | **`true` (accepted)** |
| Unsigned SAML assertion | **`true` (rejected)** |
| Tampered signed SAML assertion (`NameID` altered) | **`true` (rejected)** |
| Wrong IdP X.509 signing certificate | **`true` (rejected)** |
| Wrong `Destination` attribute | **`true` (rejected)** |
| Expired `NotOnOrAfter` signed assertion | **`true` (rejected)** |
| XXE `<!DOCTYPE` / `<!ENTITY` payload | **`true` (rejected — `UNSAFE_SAML_XML`)** |
| Replayed `Assertion/@ID` | **`true` (rejected — atomic replay guard)** |

## 3. Live IdP Setup Checklist (To Move From `NOT VERIFIED` to `VERIFIED`)
1. **Microsoft Entra ID / Google Workspace / Okta:** Register an OIDC confidential app with redirect URI `https://<staging-domain>/api/v1/auth/sso/<org-slug>/callback`, PKCE `S256` enabled, scopes `openid email profile`, and `email_verified` / `amr` claims emitted.
2. In `/settings` -> **Enterprise SSO**, enter issuer/discovery URL, client ID/secret, allowed email domains, and optionally enable `enforce_sso` + `require_mfa_claim`.
3. Execute interactive login, verify HttpOnly cookies, `sso_login_succeeded` audit event, refresh rotation, and `logout-all` session revocation.
4. For SAML 2.0, upload the IdP's X.509 signing PEM certificate and download SP metadata from `/api/v1/auth/sso/<org-slug>/saml/metadata`.
