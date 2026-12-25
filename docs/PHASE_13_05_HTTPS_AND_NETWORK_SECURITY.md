# CompeteX AI — Phase 13 HTTPS & Network Security (`05`)

**Status:** Local container Nginx/CSP/headers/deep-links **PASSED** | Live staging hostname, Route 53, ACM cert & `tls_probe.py`: **`BLOCKED`** *(no domain or ACM certificate provisioned)*.

## 1. Security Hardening Implemented & Re-Verified
- **[nginx.conf](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/infrastructure/nginx/nginx.conf) & [nginx-tls.conf](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/infrastructure/nginx/nginx-tls.conf):**
  - Both configs now use **lazy DNS resolution** (`resolver 127.0.0.11 valid=30s ipv6=off; set $api_upstream http://backend:8000; proxy_pass $api_upstream;`) so standalone containers boot cleanly on ECS Fargate or behind external ALBs.
  - Both configs emit `X-Content-Type-Options "nosniff" always` explicitly inside `location /assets/` alongside `Cache-Control "public, immutable" always`.
  - TLS 1.2/1.3, modern ECDHE-GCM ciphers, HSTS preload (`max-age=31536000; includeSubDomains; preload`), `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`, `server_tokens off`, and strict `script-src 'self'` CSP allowing Google Fonts stylesheets/woff2.
- **ALB (`main.tf`):** HTTP `80` -> `301 HTTPS 443`; HTTPS policy `ELBSecurityPolicy-TLS13-1-2-2021-06`; `drop_invalid_header_fields = true`.
- **Certificate Expiry Monitoring:** [tls_probe.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/infrastructure/cloud/tls_probe.py) emits `days_remaining` JSON feeding `competex_tls_cert_expiry_days` -> `CompeteXCertificateExpiringSoon` (`< 30d`).
- **Cookies & CORS:** `HttpOnly`, `SameSite=Lax`, `Secure` strictly enforced in `production` by `validate_runtime_configuration()`; `http://` / `*` / `localhost` CORS rejected in `production`.

## 2. Not Yet Verified
- Real registered domain DNS ownership, ACM validation, live TLS 1.3 negotiation, and public `tls_probe.py` execution remain **`BLOCKED`**.
