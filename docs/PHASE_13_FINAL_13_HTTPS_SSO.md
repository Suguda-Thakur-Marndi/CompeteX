# CompeteX AI — Phase 13 Final 13: HTTPS and Enterprise SSO

**Date:** `2026-12-23`  
**Live HTTPS Staging Status:** **`BLOCKED`** *(no staging domain, DNS zone, or ACM certificate ARN supplied).*  
**Live Enterprise IdP Status:** **`BLOCKED`** *(no real Microsoft Entra ID, Google Workspace, or Okta test tenant credentials configured — **NOT marked accepted based on mocks or local crypto tests**).*

## 1. Local Cryptographic & Container Verification Completed
- **Nginx HSTS behind ALB HTTPS:** Fixed [nginx.conf](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/infrastructure/nginx/nginx.conf) (`map $http_x_forwarded_proto $competex_hsts_header`); verified `nginx -t` exit `0` + `Strict-Transport-Security: max-age=31536000; includeSubDomains` emitted when `X-Forwarded-Proto: https` and omitted on plain HTTP.
- **No `localhost` SSO callback fallback:** `resolve_sso_callback_base_url()` fails closed (`500 SSO_MISCONFIGURED`) in `staging`/`production` unless `SSO_CALLBACK_BASE_URL` is a non-localhost `https://` URL.
- **Live `xmlsec1 1.2.41` SAML XML-DSig (`competex-backend:p13-complete` mounting patched `sso.py`):** **`XMLSEC_LIVE_VERIFY=10/10_PASS`** (`XMLSEC_EXIT=0`):
  1. Valid signed response with `Destination`, `Audience`, `Recipient`, `NotBefore`, `NotOnOrAfter`, `StatusCode=Success` — **PASS**
  2. Tampered `NameID` — **REJECTED**
  3. Wrong IdP certificate — **REJECTED**
  4. Wrong `Audience` — **REJECTED**
  5. Missing `Destination` (`verify_signature=True`) — **REJECTED**
  6. Missing `AudienceRestriction` (`verify_signature=True`) — **REJECTED**
  7. Missing `Recipient` (`verify_signature=True`) — **REJECTED**
  8. Missing `NotOnOrAfter` (`verify_signature=True`) — **REJECTED**
  9. Non-`Success` `StatusCode` (`AuthnFailed`) — **REJECTED**
  10. Expired assertion — **REJECTED**
- **Unit/integration SSO negative guards:** Atomic Redis `GETDEL` state replay, OIDC `nonce`/MFA/JWKS RSA-only, XXE `422`, XSW duplicate `Assertion` rejection, URL scheme validation, and empty `allowed_domains` pre-account-takeover guard — all covered in pytest.

## 2. Live Verification Required (Blocked on Domain & Real IdP Tenant)
1. Execute `tls_probe.py --base-url https://<staging-domain>` against real ACM TLS cert + ALB HTTPS.
2. Verify browser console has zero mixed content, zero `localhost` URLs, and zero security-header gaps.
3. Configure one real test tenant (Microsoft Entra ID recommended first, or Google Workspace / Okta) with real redirect/logout URIs, signing cert/JWKS, role/org mapping, and execute live positive + negative SSO tests (invalid signature, expired assertion, wrong issuer, wrong audience, invalid state, replay, unauthorized org).
