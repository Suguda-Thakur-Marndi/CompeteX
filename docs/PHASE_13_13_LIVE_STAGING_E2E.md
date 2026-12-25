# CompeteX AI — Phase 13 Live Staging E2E (`13`)

**Remote HTTPS Staging E2E:** **`BLOCKED` / `NOT EXECUTED`** *(no live AWS staging endpoint provisioned)*  
**Local Production-Container E2E:** **`PASSED`** (`competex-backend:p13-1` + `competex-frontend:p13-prod`).

## 1. Local Production-Container Checks Passed
- Non-root backend (`uid=1001`), `xmlsec1 1.2.41`, `boto3 1.45.5`, `sentry-sdk 2.78.0`, `RUN_MIGRATIONS_ON_STARTUP=false`.
- Cross-worker (`WEB_CONCURRENCY=4`) HttpOnly cookie auth (`12/12`), CSRF `403`, refresh rotation, Redis logout revocation (`12/12`), `/metrics` `401` gated + backup gauge emitted (`p13_prod_verify.py`).
- Baked `xmlsec1` SAML XML-DSig suite (`8/8`: accept valid signed, reject unsigned/tampered/wrong-cert/wrong-Destination/expired/XXE/replay).
- Playwright desktop (`1440×900`) & mobile (`390×844`) via live Nginx lazy-DNS proxy (`6/6` HTTP `200`, `fonts.gstatic.com` `200`, `0 px` overflow, `0` 5xx).
- Live encrypted DR drill (`739 ms` backup, `5,618 ms` restore, `audit_exit=0`, `20/20` tables).

## 2. Pending Live HTTPS Staging Tests (20-Item Checklist)
Items 1–20 against the real HTTPS staging ALB (registration/login with `Secure` cookies, CSRF, refresh, revocation, live IdP SSO, cross-tenant rejection, live AI/research/HITL/PDF/audit, worker restart, rate limiting, mobile, backup to S3 KMS) remain **`NOT EXECUTED`** pending AWS staging provisioning & IdP credentials.
