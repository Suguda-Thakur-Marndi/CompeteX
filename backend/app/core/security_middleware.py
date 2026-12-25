"""Production ASGI security middlewares: headers, payload limits, rate limiting & uploads."""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging
import math
import time
from collections import deque
from pathlib import Path
from typing import Any

from redis.exceptions import RedisError
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.config import Settings
from app.core.exceptions import AppError, build_error_payload
from app.database.session import get_redis_client

logger = logging.getLogger(__name__)

_ALLOWED_UPLOAD_EXTENSIONS = frozenset({".csv", ".json", ".jsonl", ".xml"})
_ALLOWED_UPLOAD_MIME_TYPES = frozenset(
    {
        "text/csv",
        "application/csv",
        "application/json",
        "application/x-ndjson",
        "application/xml",
        "text/xml",
        "text/plain",
    }
)
_XXE_PATTERNS = ("<!doctype", "<!entity", 'system "file:', "system 'file:")

_RATE_LIMIT_CALLBACK: Any = None


def register_security_metric_callback(callback: Any) -> None:
    """Attach optional observability callback (`metric_kind: str, detail: str`)."""
    global _RATE_LIMIT_CALLBACK
    _RATE_LIMIT_CALLBACK = callback


def _emit_security_metric(kind: str, detail: str) -> None:
    if _RATE_LIMIT_CALLBACK is not None:
        with contextlib.suppress(Exception):
            _RATE_LIMIT_CALLBACK(kind, detail)


def validate_uploaded_payload(
    *,
    filename: str,
    content_type: str | None,
    payload: bytes,
    max_bytes: int = 5_242_880,
) -> None:
    """Validate uploaded feed/import files against extension, MIME, size, and XXE threats."""
    if (
        not filename
        or "\x00" in filename
        or ".." in filename
        or "/" in filename
        or "\\" in filename
    ):
        raise AppError("Invalid upload filename", code="INVALID_UPLOAD", status_code=400)
    ext = Path(filename).suffix.lower()
    if ext not in _ALLOWED_UPLOAD_EXTENSIONS:
        raise AppError(
            f"Unsupported file extension '{ext or 'none'}'",
            code="UNSUPPORTED_UPLOAD_TYPE",
            status_code=415,
        )
    if content_type:
        norm_ct = content_type.split(";", 1)[0].strip().lower()
        if norm_ct and norm_ct not in _ALLOWED_UPLOAD_MIME_TYPES:
            raise AppError(
                f"Unsupported content type '{norm_ct}'",
                code="UNSUPPORTED_MEDIA_TYPE",
                status_code=415,
            )
    if not payload:
        raise AppError("Uploaded payload is empty", code="EMPTY_UPLOAD", status_code=400)
    if len(payload) > max_bytes:
        raise AppError(
            f"Uploaded payload exceeds {max_bytes} byte limit",
            code="PAYLOAD_TOO_LARGE",
            status_code=413,
        )
    if ext == ".xml":
        head_lower = payload[:4096].decode("utf-8", errors="ignore").lower()
        if any(pat in head_lower for pat in _XXE_PATTERNS):
            raise AppError(
                "Disallowed DTD/ENTITY declaration in XML payload",
                code="UNSAFE_XML_PAYLOAD",
                status_code=422,
            )


class SecurityHeadersMiddleware:
    """Inject OWASP baseline security headers cleanly across all HTTP responses."""

    def __init__(self, app: ASGIApp, *, settings: Settings) -> None:
        self.app = app
        self.settings = settings

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not self.settings.security_headers_enabled:
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        raw_headers = dict(scope.get("headers") or [])
        forwarded_proto = raw_headers.get(b"x-forwarded-proto", b"").decode("latin1").lower()
        is_https_or_strict = forwarded_proto == "https" or self.settings.environment in (
            "staging",
            "production",
        )

        async def send_wrapper(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers") or [])
                existing = {k.lower() for k, _ in headers}

                def _set_if_missing(name: bytes, val: bytes) -> None:
                    if name.lower() not in existing:
                        headers.append((name, val))
                        existing.add(name.lower())

                _set_if_missing(b"x-content-type-options", b"nosniff")
                _set_if_missing(b"x-frame-options", b"DENY")
                _set_if_missing(b"referrer-policy", b"strict-origin-when-cross-origin")
                _set_if_missing(b"permissions-policy", b"geolocation=(), microphone=(), camera=()")
                _set_if_missing(b"x-xss-protection", b"0")
                _set_if_missing(
                    b"content-security-policy",
                    self.settings.csp_policy.encode("utf-8"),
                )
                if is_https_or_strict:
                    _set_if_missing(
                        b"strict-transport-security",
                        b"max-age=31536000; includeSubDomains",
                    )
                if "/auth/" in path:
                    _set_if_missing(b"cache-control", b"no-store")
                message["headers"] = headers
            await send(message)

        await self.app(scope, receive, send_wrapper)


class _BodyTooLargeError(Exception):
    """Internal control-flow signal aborted mid-stream when payload size overflows."""


class RequestSizeLimitMiddleware:
    """Reject HTTP bodies larger than configured limits cleanly with HTTP 413."""

    def __init__(self, app: ASGIApp, *, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max(1024, int(max_bytes))

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = dict(scope.get("headers") or [])
        content_len_raw = headers.get(b"content-length")
        if content_len_raw is not None:
            try:
                if int(content_len_raw.decode("latin1")) > self.max_bytes:
                    _emit_security_metric("payload_too_large", scope.get("path", ""))
                    await _send_json_error(
                        send,
                        status_code=413,
                        code="PAYLOAD_TOO_LARGE",
                        message=f"Request body exceeds maximum size of {self.max_bytes} bytes",
                    )
                    return
            except ValueError:
                pass

        received_bytes = 0

        async def limited_receive() -> Message:
            nonlocal received_bytes
            msg = await receive()
            if msg["type"] == "http.request":
                chunk = msg.get("body") or b""
                received_bytes += len(chunk)
                if received_bytes > self.max_bytes:
                    raise _BodyTooLargeError()
            return msg

        try:
            await self.app(scope, limited_receive, send)
        except _BodyTooLargeError:
            _emit_security_metric("payload_too_large", scope.get("path", ""))
            await _send_json_error(
                send,
                status_code=413,
                code="PAYLOAD_TOO_LARGE",
                message=f"Request body exceeds maximum size of {self.max_bytes} bytes",
            )


class RateLimiter:
    """Redis-backed distributed rate limiter with bounded async-safe local fallback."""

    def __init__(self) -> None:
        self._local_windows: dict[str, deque[float]] = {}
        self._lock = asyncio.Lock()

    async def check(
        self, *, key: str, limit: int, window_seconds: int = 60
    ) -> tuple[bool, int, int]:
        """Return (allowed, remaining, retry_after_seconds)."""
        eff_limit = max(1, int(limit))
        try:
            redis_client = get_redis_client()
            now_bucket = int(time.time() // window_seconds)
            r_key = f"competex:rl:{key}:{now_bucket}"
            count = await redis_client.incr(r_key)
            if count == 1:
                await redis_client.expire(r_key, window_seconds + 5)
            remaining = max(0, eff_limit - int(count))
            retry_after = max(1, window_seconds - int(time.time() % window_seconds))
            return int(count) <= eff_limit, remaining, retry_after
        except (RedisError, OSError, RuntimeError):
            return await self._check_local(
                key=key,
                limit=eff_limit,
                window_seconds=window_seconds,
            )

    async def _check_local(
        self, *, key: str, limit: int, window_seconds: int
    ) -> tuple[bool, int, int]:
        now = time.monotonic()
        cutoff = now - window_seconds
        async with self._lock:
            if len(self._local_windows) > 4096:
                stale_keys = [
                    k for k, dq in list(self._local_windows.items()) if not dq or dq[-1] < cutoff
                ]
                for k in stale_keys:
                    self._local_windows.pop(k, None)
            dq = self._local_windows.setdefault(key, deque())
            while dq and dq[0] < cutoff:
                dq.popleft()
            if len(dq) >= limit:
                retry_after = max(1, int(math.ceil(dq[0] + window_seconds - now)))
                return False, 0, retry_after
            dq.append(now)
            return True, max(0, limit - len(dq)), 0


def _resolve_client_ip(scope: Scope, *, trusted_proxy_hops: int = 0) -> str:
    headers = dict(scope.get("headers") or [])
    xff = headers.get(b"x-forwarded-for")
    if xff:
        parts = [p.strip() for p in xff.decode("latin1").split(",") if p.strip()]
        if parts:
            if trusted_proxy_hops > 0:
                idx = max(0, len(parts) - trusted_proxy_hops)
                return parts[idx][:64]
            return parts[0][:64]
    x_real = headers.get(b"x-real-ip")
    if x_real:
        val = x_real.decode("latin1").strip()
        if val:
            return val[:64]
    client = scope.get("client")
    if client and isinstance(client, tuple) and client[0]:
        return str(client[0])[:64]
    return "unknown"


class RateLimitMiddleware:
    """Apply tiered IP/path rate limits cleanly without blocking health or metrics."""

    def __init__(self, app: ASGIApp, *, settings: Settings) -> None:
        self.app = app
        self.settings = settings
        self.limiter = RateLimiter()

    def _classify_limit(self, method: str, path: str) -> tuple[str, int] | None:
        prefix = self.settings.api_v1_prefix.rstrip("/")
        if not path.startswith(prefix):
            return None
        sub = path[len(prefix) :]
        if sub.startswith("/health") or sub.startswith("/metrics"):
            return None
        if sub in ("/auth/login", "/auth/register"):
            return "auth", self.settings.rate_limit_auth_rpm
        if method in ("POST", "PUT", "PATCH", "DELETE") and any(
            marker in sub for marker in ("/executions", "/refresh", "/runs", "/sync", "/backtest")
        ):
            return "heavy", self.settings.rate_limit_heavy_rpm
        return "api", self.settings.rate_limit_api_rpm

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not self.settings.rate_limit_enabled:
            await self.app(scope, receive, send)
            return

        method = str(scope.get("method", "GET")).upper()
        if method == "OPTIONS":
            await self.app(scope, receive, send)
            return

        path = str(scope.get("path", ""))
        tier_info = self._classify_limit(method, path)
        if tier_info is None:
            await self.app(scope, receive, send)
            return

        tier, rpm_limit = tier_info
        ip_hash = hashlib.sha256(
            _resolve_client_ip(
                scope,
                trusted_proxy_hops=self.settings.trusted_proxy_hops,
            ).encode("utf-8")
        ).hexdigest()[:16]
        allowed, remaining, retry_after = await self.limiter.check(
            key=f"{tier}:{ip_hash}",
            limit=rpm_limit,
            window_seconds=60,
        )
        if not allowed:
            _emit_security_metric("rate_limit_exceeded", f"{tier}:{path}")
            logger.warning("Rate limit exceeded tier=%s path=%s", tier, path)
            await _send_json_error(
                send,
                status_code=429,
                code="RATE_LIMIT_EXCEEDED",
                message="Too many requests. Please wait before retrying.",
                extra_headers=[
                    (b"retry-after", str(retry_after).encode("ascii")),
                    (b"x-ratelimit-limit", str(rpm_limit).encode("ascii")),
                    (b"x-ratelimit-remaining", b"0"),
                ],
            )
            return

        async def send_with_rl_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers") or [])
                headers.append((b"x-ratelimit-limit", str(rpm_limit).encode("ascii")))
                headers.append((b"x-ratelimit-remaining", str(remaining).encode("ascii")))
                message["headers"] = headers
            await send(message)

        await self.app(scope, receive, send_with_rl_headers)


async def _send_json_error(
    send: Send,
    *,
    status_code: int,
    code: str,
    message: str,
    extra_headers: list[tuple[bytes, bytes]] | None = None,
) -> None:
    body = json.dumps(build_error_payload(code, message)).encode("utf-8")
    headers: list[tuple[bytes, bytes]] = [
        (b"content-type", b"application/json"),
        (b"content-length", str(len(body)).encode("ascii")),
    ]
    if extra_headers:
        headers.extend(extra_headers)
    await send({"type": "http.response.start", "status": status_code, "headers": headers})
    await send({"type": "http.response.body", "body": body})


def _parse_cookie_header(raw_cookie: bytes | None) -> dict[str, str]:
    cookies: dict[str, str] = {}
    if not raw_cookie:
        return cookies
    for part in raw_cookie.decode("latin1").split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            cookies[k.strip()] = v.strip()
    return cookies


class HttpsRedirectMiddleware:
    """Redirect plaintext HTTP requests behind TLS ingress to HTTPS (exempting health/metrics)."""

    def __init__(self, app: ASGIApp, *, settings: Settings) -> None:
        self.app = app
        self.settings = settings

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not self.settings.enforce_https_redirect:
            await self.app(scope, receive, send)
            return
        path = str(scope.get("path", ""))
        if "/health" in path or path.endswith("/metrics"):
            await self.app(scope, receive, send)
            return
        headers = dict(scope.get("headers") or [])
        proto = headers.get(b"x-forwarded-proto", b"").decode("latin1").lower()
        if proto == "http":
            host = headers.get(b"host", b"").decode("latin1")
            qs = scope.get("query_string") or b""
            target = f"https://{host}{path}" + (f"?{qs.decode('latin1')}" if qs else "")
            await send(
                {
                    "type": "http.response.start",
                    "status": 301,
                    "headers": [(b"location", target.encode("latin1"))],
                }
            )
            await send({"type": "http.response.body", "body": b""})
            return
        await self.app(scope, receive, send)


class CSRFProtectionMiddleware:
    """Double-submit CSRF protection strictly enforced for cookie-authenticated mutations."""

    _MUTATING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
    _EXEMPT_SUFFIXES = (
        "/auth/login",
        "/auth/register",
        "/saml/acs",
        "/initiate",
    )

    def __init__(self, app: ASGIApp, *, settings: Settings) -> None:
        self.app = app
        self.settings = settings

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not self.settings.csrf_protection_enabled:
            await self.app(scope, receive, send)
            return
        method = str(scope.get("method", "GET")).upper()
        if method not in self._MUTATING_METHODS:
            await self.app(scope, receive, send)
            return
        path = str(scope.get("path", ""))
        if any(path.endswith(suffix) for suffix in self._EXEMPT_SUFFIXES):
            await self.app(scope, receive, send)
            return

        headers = dict(scope.get("headers") or [])
        # Bearer-header API calls are immune to ambient browser cookie CSRF.
        auth_hdr = headers.get(b"authorization", b"").decode("latin1")
        if auth_hdr.lower().startswith("bearer "):
            await self.app(scope, receive, send)
            return

        cookies = _parse_cookie_header(headers.get(b"cookie"))
        has_auth_cookie = "competex_access_token" in cookies or "competex_refresh_token" in cookies
        if not has_auth_cookie:
            await self.app(scope, receive, send)
            return

        import hmac

        cookie_csrf = cookies.get("competex_csrf_token", "")
        header_csrf = headers.get(b"x-csrf-token", b"").decode("latin1").strip()
        if not cookie_csrf or not header_csrf or not hmac.compare_digest(cookie_csrf, header_csrf):
            _emit_security_metric("csrf_rejected", path)
            logger.warning("CSRF validation rejected mutating cookie request path=%s", path)
            await _send_json_error(
                send,
                status_code=403,
                code="CSRF_VALIDATION_FAILED",
                message="Invalid or missing CSRF token.",
            )
            return

        origin = headers.get(b"origin", b"").decode("latin1").strip()
        if origin and origin not in self.settings.cors_origins_list:
            _emit_security_metric("csrf_origin_rejected", path)
            await _send_json_error(
                send,
                status_code=403,
                code="CSRF_ORIGIN_MISMATCH",
                message="Request origin is not permitted.",
            )
            return

        await self.app(scope, receive, send)
