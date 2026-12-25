"""External HTTPS, TLS certificate, HTTP->HTTPS redirect, security header & health probe.

Uses Python stdlib only so it runs in CI/CD, cron, or monitoring hosts with zero extra packages.
"""

from __future__ import annotations

import argparse
import json
import socket
import ssl
import sys
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

REQUIRED_SECURITY_HEADERS = (
    "strict-transport-security",
    "x-content-type-options",
    "x-frame-options",
    "content-security-policy",
)


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def inspect_tls_certificate(hostname: str, port: int = 443, timeout: float = 8.0) -> dict[str, Any]:
    """Connect over TLS and report certificate validity, issuer, expiry days, and protocol."""
    ctx = ssl.create_default_context()
    with socket.create_connection((hostname, port), timeout=timeout) as sock:
        with ctx.wrap_socket(sock, server_hostname=hostname) as tls_sock:
            cert = tls_sock.getpeercert()
            tls_version = tls_sock.version()
    if not cert:
        raise ValueError("Peer did not present a TLS certificate")
    not_after_raw = cert.get("notAfter")
    if not isinstance(not_after_raw, str):
        raise ValueError("Certificate missing notAfter field")
    expires_at = datetime.strptime(not_after_raw, "%b %d %H:%M:%S %Y %Z").replace(tzinfo=UTC)
    days_remaining = round((expires_at - datetime.now(UTC)).total_seconds() / 86400.0, 2)
    return {
        "hostname": hostname,
        "tls_version": tls_version,
        "tls_modern": tls_version in ("TLSv1.2", "TLSv1.3"),
        "expires_at": expires_at.isoformat(),
        "days_remaining": days_remaining,
        "expiry_status": (
            "critical" if days_remaining < 14 else "warning" if days_remaining < 30 else "ok"
        ),
    }


def check_http_redirect(base_url: str, timeout: float = 8.0) -> dict[str, Any]:
    parsed = urlparse(base_url)
    http_url = f"http://{parsed.netloc}/"
    opener = urllib.request.build_opener(_NoRedirectHandler)
    try:
        resp = opener.open(http_url, timeout=timeout)
        return {"http_status": resp.status, "redirects_to_https": False, "location": None}
    except urllib.error.HTTPError as exc:
        loc = exc.headers.get("Location", "")
        return {
            "http_status": exc.code,
            "redirects_to_https": exc.code in (301, 308) and loc.startswith("https://"),
            "location": loc,
        }


def check_endpoint_and_headers(base_url: str, timeout: float = 10.0) -> dict[str, Any]:
    base = base_url.rstrip("/")
    checks: dict[str, Any] = {}
    headers_lower: dict[str, str] = {}
    for label, path in (
        ("frontend", "/"),
        ("api_health", "/api/v1/health"),
        ("database_health", "/api/v1/health/database"),
        ("redis_health", "/api/v1/health/redis"),
    ):
        url = f"{base}{path}"
        try:
            with urllib.request.urlopen(url, timeout=timeout) as resp:
                if label == "frontend":
                    headers_lower = {k.lower(): v for k, v in resp.headers.items()}
                checks[label] = {"url": url, "status": resp.status, "ok": 200 <= resp.status < 300}
        except Exception as exc:
            checks[label] = {"url": url, "status": None, "ok": False, "error": type(exc).__name__}

    missing_headers = [h for h in REQUIRED_SECURITY_HEADERS if h not in headers_lower]
    return {
        "checks": checks,
        "security_headers_present": [h for h in REQUIRED_SECURITY_HEADERS if h in headers_lower],
        "security_headers_missing": missing_headers,
    }


def probe_staging_endpoint(base_url: str) -> dict[str, Any]:
    parsed = urlparse(base_url)
    if parsed.scheme != "https" or not parsed.hostname:
        raise ValueError("base_url must be an https:// URL")
    port = parsed.port or 443
    tls = inspect_tls_certificate(parsed.hostname, port=port)
    redirect = check_http_redirect(base_url)
    endpoints = check_endpoint_and_headers(base_url)
    passed = (
        tls["tls_modern"]
        and tls["days_remaining"] >= 14
        and redirect["redirects_to_https"]
        and all(v["ok"] for v in endpoints["checks"].values())
        and len(endpoints["security_headers_missing"]) == 0
    )
    return {
        "checked_at": datetime.now(UTC).isoformat(),
        "base_url": base_url,
        "passed": passed,
        "tls": tls,
        "http_redirect": redirect,
        **endpoints,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="CompeteX AI HTTPS/TLS Endpoint Probe")
    parser.add_argument("--base-url", required=True, help="Target https:// staging/prod URL")
    parser.add_argument("--json-out", default=None, help="Optional output path for JSON status")
    args = parser.parse_args(argv)
    result = probe_staging_endpoint(args.base_url)
    text = json.dumps(result, indent=2)
    if args.json_out:
        Path(args.json_out).write_text(text, encoding="utf-8")
    print(text)
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
