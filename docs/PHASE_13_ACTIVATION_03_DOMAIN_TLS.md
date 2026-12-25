# CompeteX AI — Phase 13 Activation 03: Domain, DNS & TLS Preflight

**Status:** **`BLOCKED`** *(no registered staging domain, Route 53 hosted zone ID, or ACM certificate ARN supplied; **no DNS or certificate changes made**)*

## 1. Required User-Provided Inputs
- Staging domain (e.g. `staging.<your-domain>`) — never invented.
- Route 53 Hosted Zone ID (or external DNS CNAME access for ACM DNS validation).
- Issued ACM public TLS certificate ARN **in the same AWS region as the ALB** (`us-east-1` template default).

## 2. Static Configuration Verified
- **ALB (`main.tf`):** HTTP `80` -> `301 HTTPS 443`; TLS listener uses `ELBSecurityPolicy-TLS13-1-2-2021-06` and `drop_invalid_header_fields = true`.
- **Route 53 (`main.tf`):** Optional `aws_route53_record.app` gated by `var.route53_zone_id != ""`.
- **Nginx (`nginx.conf`, `nginx-tls.conf`):** Both use lazy DNS resolution (`resolver 127.0.0.11 valid=30s ipv6=off; set $api_upstream http://backend:8000; proxy_pass $api_upstream;`) and preserve `X-Content-Type-Options "nosniff" always` inside `location /assets/`.
- **SSO Callback URL (`main.tf`):** `SSO_CALLBACK_BASE_URL = "https://${var.domain_name}/api/v1"` wired into ECS `api` task definition.
- **Probe Tool:** [tls_probe.py](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/infrastructure/cloud/tls_probe.py) ready to execute once a live staging hostname exists.
