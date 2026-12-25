# CompeteX AI — Phase 13 Final 08: Domain and TLS

**Date:** `2026-12-23`  
**Live Status:** **`BLOCKED`** *(no staging domain, Route 53 hosted zone ID, ACM certificate ARN, or DNS ownership verification supplied; zero DNS or certificate changes made).*

## 1. Static & Container-Verified Controls
| Control | Evidence | Status |
|---|---|---|
| ALB HTTP `80` -> HTTPS `301` redirect | `aws_lb_listener.http_redirect` in `main.tf` | **PASS** (static) |
| ALB TLS policy | `ELBSecurityPolicy-TLS13-1-2-2021-06`, `drop_invalid_header_fields = true` | **PASS** (static) |
| Route 53 optional alias | `aws_route53_record.app` exposed via `environments/staging/main.tf` (`route53_zone_id`) | **PASS** (static, fixed in this run) |
| Nginx HSTS behind ALB HTTPS | **Fixed:** conditional `map $http_x_forwarded_proto $competex_hsts_header` in [nginx.conf](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/infrastructure/nginx/nginx.conf); live container verified `Strict-Transport-Security: max-age=31536000; includeSubDomains` when `https`, omitted on plain HTTP | **PASS** (local container) |
| Nginx security headers & lazy DNS | `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, CSP, `server_tokens off`, lazy DNS `resolver 127.0.0.11` | **PASS** (local container) |
| SSO callback base URL (no localhost fallback) | **Fixed:** `SSO_CALLBACK_BASE_URL = "https://${var.domain_name}/api/v1"` in ECS `api` task def + `resolve_sso_callback_base_url()` fails closed (`500 SSO_MISCONFIGURED`) on missing/HTTP/localhost values in `staging`/`production` | **PASS** (unit tested) |
| External TLS probe script | [tls_probe.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/infrastructure/cloud/tls_probe.py) ready (`--base-url https://<staging-domain>`) | **Ready** (`NOT EXECUTED` live) |

## 2. User-Provided Inputs Needed to Unblock
- Real staging domain (e.g. `staging.<your-domain>`).
- Route 53 hosted zone ID (or confirmation of external DNS CNAME management).
- Issued ACM certificate ARN in the exact deployment AWS region covering the staging domain.
- Confirmation of DNS ownership and approval before creating Route 53 records.
