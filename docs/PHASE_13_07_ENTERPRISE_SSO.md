# CompeteX AI — Phase 13 Enterprise SSO (`07`)

**Live Enterprise IdP Login Status:** **`NOT VERIFIED` (`BLOCKED`)** *(no Entra ID, Google Workspace, or Okta test tenant credentials)*  
**Local Cryptographic `xmlsec1 1.2.41` SAML Suite:** **`PASSED (8/8)`** inside baked `competex-backend:p13-1`.

## 1. OIDC / OAuth 2.0 & SAML 2.0 Controls
- **OIDC / OAuth 2.0 ([sso.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/services/sso.py), [enterprise.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/backend/app/api/v1/enterprise.py)):**
  - Microsoft Entra ID, Google Workspace, Okta, and custom presets.
  - Authorization Code flow with RFC 7636 PKCE `S256`, single-use Redis `state` & `nonce`.
  - RSA JWKS verification (`RS256`/`384`/`512`), `iss`, `aud`, `exp`, `iat`, `nonce`, and `amr` MFA enforcement.
  - SSRF firewall (`validate_external_url`) + `follow_redirects=False` on discovery, `token_endpoint`, and `jwks_uri`.
  - HTTPS-only discovered endpoints in `staging`/`production` (`502 SSO_INSECURE_ENDPOINT`).
  - ECS `SSO_CALLBACK_BASE_URL` wired to `https://${var.domain_name}/api/v1` (fixed in this pass).
- **SAML 2.0 (`xmlsec1 1.2.41` baked into `competex-backend:p13-1`):**
  - XML-DSig verification via `xmlsec1 --verify --enabled-reference-uris empty,same-doc` (fail-closed `501 SAML_XMLSEC_REQUIRED` if binary absent, `401` on invalid signature/cert).
  - Validates `Issuer`, `Audience`, `Destination`, `Recipient`, `NotBefore`, `NotOnOrAfter`, blocks XXE (`422 UNSAFE_SAML_XML`), and rejects assertion replays atomically via Redis `SET NX EX` (`consume_saml_assertion_id`).
- **Sessions:** HttpOnly `competex_access_token` + `competex_refresh_token` (SHA-256 hash stored only in `auth_sessions`), double-submit `competex_csrf_token`, `FOR UPDATE` rotation with **token-family reuse detection**, concurrent session cap, and `logout-all`.
