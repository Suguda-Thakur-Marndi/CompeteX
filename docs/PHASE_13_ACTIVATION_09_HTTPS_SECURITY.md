# CompeteX AI — Phase 13 Activation 09: Live HTTPS & Security

**Status:** **`NOT EXECUTED` (`BLOCKED`)** *(no registered staging domain, ACM cert, or deployed HTTPS endpoint exists yet)*

- Ready probe script: [tls_probe.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/infrastructure/cloud/tls_probe.py) (`TLSv1.2`/`TLSv1.3`, cert expiry, HTTP `301 -> HTTPS`, HSTS, CSP, `X-Frame-Options`, `X-Content-Type-Options`, `/`, `/api/v1/health`, `/health/database`, `/health/redis`).
- Verified prior local baseline: `nginx.conf` & `nginx-tls.conf` lazy DNS + `/assets/` `nosniff` + Google Fonts CSP (`fonts.gstatic.com` HTTP `200`, `0 px` overflow, `0` 5xx via Playwright).
- Live DNS, trusted cert chain, HSTS over HTTPS, mixed-content, and browser console checks await staging provisioning.
