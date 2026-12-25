# CompeteX AI — Phase 13 Activation 10: Enterprise SSO

**Status:** **`BLOCKED` (`NOT VERIFIED`)** *(no real Microsoft Entra ID, Google Workspace, or Okta test tenant credentials configured)*

- Recommended first activation target: **Microsoft Entra ID** (single OIDC test app with redirect URI `https://<staging-domain>/api/v1/auth/sso/<org-slug>/callback`, PKCE `S256`, `email_verified`, and `amr` MFA claim).
- Prior local cryptographic baseline (`2026-12-19` morning, pre-restart): **`8/8`** real RSA-2048 X.509 XML-DSig tests passed inside baked `competex-backend:p13-1` (`xmlsec1 1.2.41`), rejecting unsigned, tampered, wrong-cert, wrong-Destination, expired, XXE, and replayed assertions.
- Live IdP login, MFA claim enforcement, role mapping, and negative cases against staging remain **`NOT EXECUTED`**.
