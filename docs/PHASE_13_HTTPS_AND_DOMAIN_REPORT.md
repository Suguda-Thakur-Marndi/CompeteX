# CompeteX AI — Phase 13 HTTPS, Domain & TLS Report

**Verification Level:** `Implemented` / `Local Docker verified` — **`Live HTTPS certificate verified: NO`** (no real domain or ACM certificate provisioned).

## 1. Domain, Route 53 & ACM Configuration
- **Terraform Route 53 Alias:** Optional `aws_route53_record.app` (`A` alias with `evaluate_target_health = true`) added to [main.tf](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/infrastructure/cloud/terraform/modules/competex_stack/main.tf), pointing `var.domain_name` to `aws_lb.main`.
- **ALB TLS Enforcement:** Port `80` redirects `HTTP_301 -> HTTPS 443`; port `443` uses `ELBSecurityPolicy-TLS13-1-2-2021-06` and `var.acm_certificate_arn`.
- **Nginx Self-Managed TLS Reference:** [nginx-tls.conf](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/infrastructure/nginx/nginx-tls.conf) enforces HTTP/2, TLS 1.2/1.3, modern ECDHE-GCM ciphers, HSTS preload, `server_tokens off`, and OWASP headers.
- **Standalone Frontend Fix (Phase 13):** Fixed [nginx.conf](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/infrastructure/nginx/nginx.conf) to use lazy DNS resolution (`resolver 127.0.0.11 valid=30s ipv6=off; set $api_upstream http://backend:8000; proxy_pass $api_upstream;`) after catching `host not found in upstream "backend"` when running standalone (as on AWS ECS Fargate behind ALB). Re-verified `nginx -t` PASS inside `competex-frontend:p13-prod`.

## 2. Automated External TLS Probe (`infrastructure/cloud/tls_probe.py`)
Stdlib-only probe validating:
1. Peer TLS certificate validity, hostname match, negotiated version (`TLSv1.2` / `TLSv1.3`), and days remaining (`<30d` warning, `<14d` critical).
2. HTTP→HTTPS `301`/`308` redirect.
3. Required headers (`strict-transport-security`, `x-content-type-options`, `x-frame-options`, `content-security-policy`).
4. Live health checks (`/`, `/api/v1/health`, `/api/v1/health/database`, `/api/v1/health/redis`).
5. Optional `--json-out` feeding `competex_tls_cert_expiry_days` into `/api/v1/metrics` -> `CompeteXCertificateExpiringSoon` Prometheus alert.

## 3. Observed Local Container Header Verification (`competex-frontend:p13-prod`)
- `GET http://127.0.0.1:8089/autonomous-research/approvals` -> HTTP **`200`** (`<div id="root">`)
- `Content-Security-Policy` -> verified allowing `https://fonts.googleapis.com` (`style-src`) & `https://fonts.gstatic.com` (`font-src`) with strict `script-src 'self'`
- `Server` header -> **`nginx`** (version hidden via `server_tokens off`)
- **Not verified:** Real domain DNS resolution, ACM certificate issuance, and public TLS 1.3 handshake (`Blocked by missing domain & AWS account authorization`).
