# CompeteX AI — Phase 13 Complete 08: Domain, DNS & TLS

**Status:** **`BLOCKED`** *(no staging domain, Route 53 hosted zone ID, or ACM certificate ARN supplied; zero DNS or certificate modifications made).*  
**Static Controls Verified:**
- ALB HTTP `80` -> `301 HTTPS 443`, `ELBSecurityPolicy-TLS13-1-2-2021-06`, `drop_invalid_header_fields = true`.
- `nginx.conf` & `nginx-tls.conf` lazy DNS resolution + `nosniff` preserved on `/assets/` + strict CSP allowing Google Fonts.
- `SSO_CALLBACK_BASE_URL = "https://${var.domain_name}/api/v1"` wired in ECS `api` task definition (no localhost fallback).
- [tls_probe.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/infrastructure/cloud/tls_probe.py) ready for live staging execution once a real domain exists.
