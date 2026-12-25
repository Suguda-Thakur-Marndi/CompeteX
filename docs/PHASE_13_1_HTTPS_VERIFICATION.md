# CompeteX AI — Phase 13.1 HTTPS, Domain & TLS Verification Report

**Status:** Local container Nginx/CSP/header checks **PASSED** | Live staging HTTPS domain, ACM cert & `tls_probe.py`: **`BLOCKED`** *(no registered staging domain or ACM certificate ARN configured)*.

## 1. Local Full-Stack Nginx & Browser Verification (`task-845`, `competex-frontend:p13-prod` -> `competex-backend:p13-1`)
Executed headless Chromium Playwright across Desktop (`1440×900`) and Mobile (`390×844`) proxying live `/api/` requests through Nginx lazy DNS (`resolver 127.0.0.11`):
- **`/login`**, **`/register`**, and **`/autonomous-research/approvals`** (deep link redirects cleanly to login): **HTTP `200`**, **`0 px` horizontal overflow**, **`0` HTTP 5xx errors**, `<div id="root">` mounted on **6/6** checks.
- **Google Fonts CSP Live Proof:** `https://fonts.gstatic.com/s/inter/...woff2` -> HTTP **`200`** and `https://fonts.gstatic.com/s/jetbrainsmono/...woff2` -> HTTP **`200`**.
- **Reverse Proxy Live Proof:** `/api/v1/auth/me` and `/api/v1/auth/refresh` cleanly proxied via `proxy_pass $api_upstream;` returning expected guest `401`.
- **Headers Verified:** `Server: nginx` (`server_tokens off`), strict `script-src 'self'` CSP, `nosniff`, `DENY`, HSTS configured on [nginx-tls.conf](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/infrastructure/nginx/nginx-tls.conf) & AWS ALB TLS 1.3 policy.

## 2. Live Staging Manual Prerequisite
Once domain ownership and ACM DNS validation complete, run:
```bash
python infrastructure/cloud/tls_probe.py --base-url https://<real-staging-domain> --json-out tls_status.json
```
Expected PASS: negotiated `TLSv1.2`/`TLSv1.3`, `days_remaining >= 30`, HTTP→HTTPS `301`, all 4 OWASP headers present, `/`, `/api/v1/health`, `/api/v1/health/database`, `/api/v1/health/redis` all HTTP `200`. *(Not executed — no real staging hostname exists yet.)*
