# CompeteX AI — Phase 12 Enterprise SSO Implementation

**Scope:** Stage 3 OpenID Connect (OIDC), OAuth 2.0 (PKCE S256), SAML 2.0 integration architecture, Microsoft Entra ID & Google Workspace compatibility, domain restrictions, account linking, and audit logging.

## 1. Data Model (`20261219_0014`)
- `organization_sso_configs` — per-org protocol (`oidc`, `oauth2`, `saml`), preset (`entra_id`, `google_workspace`, `okta`, `custom`), discovery/auth/token/JWKS endpoints, `encrypted_client_secret` (Fernet via existing `SecretVault`), `secret_hint`, `allowed_domains`, `auto_provision_users`, `default_role`, `is_enabled`, `is_enforced`.
- `user_external_identities` — verified `(issuer, subject)` uniqueness mapping external IdP identities to local `users` + `organizations`.

## 2. API Endpoints (`backend/app/api/v1/enterprise.py`)

| Method & Path | Auth | Purpose |
|---|---|---|
| `GET /api/v1/auth/sso/providers?email=...` | Public | Safe non-secret lookup indicating whether an email domain has SSO enabled/enforced. |
| `POST /api/v1/auth/sso/{org_slug}/initiate` | Public | Issues CSPRNG `state`, `nonce`, and RFC 7636 PKCE (`S256`) challenge; persists single-use state in Redis (TTL `600s`). |
| `GET /api/v1/auth/sso/{org_slug}/callback` | Public | Consumes single-use `state`, exchanges code with `code_verifier`, fetches JWKS, validates RSA ID token signature/iss/aud/exp/nonce/MFA claim, links/provisions account, issues **HttpOnly cookies + CSRF token**. |
| `GET /api/v1/auth/sso/{org_slug}/saml/metadata` | Public | Emits standards-compliant SAML 2.0 SP `EntityDescriptor` XML. |
| `POST /api/v1/auth/sso/{org_slug}/saml/acs` | Public | Parses `application/x-www-form-urlencoded` `SAMLResponse` using stdlib `parse_qs` (no `python-multipart` dep) and XXE-defused XML validation. Production fails closed (`501 SAML_XMLSEC_REQUIRED`) until `xmlsec1` XML-DSig verification is bound. |
| `GET/PUT /api/v1/organizations/{org_id}/sso` | Owner/Admin | Read/update org SSO config; secrets encrypted at rest, never returned in plaintext. |
| `POST /api/v1/organizations/{org_id}/sso/discover` | Owner/Admin | Fetches OIDC discovery document through `validate_external_url` SSRF firewall. |

## 3. Security Controls Implemented
- **Microsoft Entra ID & Google Workspace presets** pre-populated in `SSO_PRESET_DISCOVERY`.
- **PKCE S256** (`code_verifier` + SHA-256 `code_challenge`) on all OIDC/OAuth 2.0 initiation flows.
- **Single-use `state` & `nonce` validation** stored in Redis with TTL and deleted immediately upon consumption.
- **Cryptographic ID token validation** (`verify_oidc_id_token`): RSA JWKS `kid` lookup, signature verification, `iss`, `aud`, `exp`, `iat`, `nonce`, and optional `amr` MFA enforcement when `OrganizationSecurityPolicy.require_mfa_claim=true`.
- **Email verification & domain restriction**: Rejects `email_verified=false` and any email domain outside `allowed_domains`.
- **Safe account linking**: Prevents cross-organization `(issuer, subject)` binding (`409 Conflict`).
- **SAML XXE protection**: Rejects `<!DOCTYPE` / `<!ENTITY` payloads (`422 UNSAFE_SAML_XML`) and checks `Issuer` + `NotOnOrAfter`.
- **Audit trail**: Emits `sso_config_updated`, `sso_login_succeeded`, `sso_login_failed`, and `password_login_blocked_by_sso_policy`.

## 4. Verification Classification
- **Implemented & Locally verified (`tests/test_phase12_stages3_4_5_auth_sso_governance.py`):** RSA-2048 JWKS verification, nonce mismatch rejection, MFA `amr` enforcement, PKCE S256 generation, SAML SP metadata generation, XXE rejection, Entra ID config vaulting (zero secret echo), public domain lookup, PKCE initiate URL, SSO policy blocking password login (`403 SSO_REQUIRED`), and audit event persistence.
- **Blocked by missing external credentials:** Live Microsoft Entra ID / Google Workspace / Okta interactive tenant login (`NOT VERIFIED` — no enterprise IdP tenant credentials configured). Production SAML 2.0 XML-DSig verification requires installing `xmlsec1` on the container image and enabling signature verification (fail-closed `501` prevents unsigned assertion acceptance).
