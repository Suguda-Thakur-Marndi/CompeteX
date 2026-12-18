"""Security utilities: Fernet credential vault, SSRF URL firewall, and secret redaction."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import ipaddress
import json
import socket
from collections.abc import Iterable
from typing import Any
from urllib.parse import urlparse

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import Settings
from app.core.exceptions import AppError

_BLOCKED_HOSTNAMES = {
    "localhost",
    "localhost.localdomain",
    "metadata.google.internal",
    "metadata",
    "kubernetes.default",
    "postgres",
    "redis",
    "backend",
    "frontend",
}
_BLOCKED_SUFFIXES = (".localhost", ".local", ".internal", ".arpa")


class SSRFBlockedError(AppError):
    """Raised when an external URL resolves to internal/private infrastructure."""

    def __init__(self, message: str, *, target_url: str | None = None) -> None:
        super().__init__(
            message,
            code="SSRF_URL_BLOCKED",
            status_code=422,
            details={"target_url": target_url},
        )


def _derive_fernet_key(raw_key: str) -> bytes:
    """Derive a valid 32-byte URL-safe base64 Fernet key cleanly."""
    candidate = raw_key.strip().encode("utf-8")
    try:
        decoded = base64.urlsafe_b64decode(candidate)
        if len(decoded) == 32:
            Fernet(candidate)
            return candidate
    except Exception:
        pass
    digest = hashlib.sha256(b"competex-connector-vault-v1:" + candidate).digest()
    return base64.urlsafe_b64encode(digest)


class SecretVault:
    """Authenticated symmetric encryption for tenant connector credentials."""

    def __init__(self, settings: Settings) -> None:
        secret_material = settings.connector_secret_encryption_key or settings.jwt_secret_key
        self._fernet = Fernet(_derive_fernet_key(secret_material))

    def encrypt_credentials(self, payload: dict[str, str]) -> str:
        """Encrypt a non-empty credential mapping into authenticated Fernet ciphertext."""
        cleaned = {str(k): str(v).strip() for k, v in payload.items() if v and str(v).strip()}
        if not cleaned:
            return ""
        raw = json.dumps(cleaned, sort_keys=True, separators=(",", ":")).encode("utf-8")
        return self._fernet.encrypt(raw).decode("ascii")

    def decrypt_credentials(self, token: str | None) -> dict[str, str]:
        """Decrypt stored ciphertext back into a server-side secret dictionary."""
        if not token or not token.strip():
            return {}
        try:
            plaintext = self._fernet.decrypt(token.strip().encode("ascii"))
            parsed = json.loads(plaintext.decode("utf-8"))
        except (InvalidToken, ValueError, TypeError) as exc:
            raise AppError(
                "Stored connector credentials could not be decrypted cleanly.",
                code="CREDENTIAL_DECRYPT_FAILED",
                status_code=500,
            ) from exc
        if not isinstance(parsed, dict):
            return {}
        return {str(k): str(v) for k, v in parsed.items() if v is not None}

    @staticmethod
    def build_hint(credentials: dict[str, str]) -> str | None:
        """Produce a safe non-secret hint showing configured key names and last 4 characters."""
        if not credentials:
            return None
        parts: list[str] = []
        for key in sorted(credentials.keys()):
            val = str(credentials[key])
            suffix = val[-4:] if len(val) >= 4 else "****"
            parts.append(f"{key}:***{suffix}")
        return ", ".join(parts)[:180]


def redact_secrets(text: str | None, extra_secrets: Iterable[str] = ()) -> str:
    """Redact any supplied secret values or known credential token patterns from error messages."""
    if not text:
        return ""
    cleaned = str(text)
    for secret in extra_secrets:
        s = (secret or "").strip()
        if len(s) >= 4 and s in cleaned:
            cleaned = cleaned.replace(s, "***REDACTED***")
    return cleaned


def _is_disallowed_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


def validate_external_url_sync(
    url: str | None,
    *,
    allowed_domains: Iterable[str] = (),
    resolve_dns: bool = True,
) -> str:
    """Synchronously validate scheme, host, domain allowlist, and public IP resolution."""
    if not url or not url.strip():
        raise SSRFBlockedError("Target URL must be non-empty", target_url=url)
    candidate = url.strip()
    parsed = urlparse(candidate)
    if parsed.scheme not in ("http", "https"):
        raise SSRFBlockedError(
            f"Unsupported URL scheme {parsed.scheme!r}; only http and https are allowed",
            target_url=candidate,
        )
    if not parsed.netloc or not parsed.hostname:
        raise SSRFBlockedError("URL must include a valid network hostname", target_url=candidate)
    if parsed.username is not None or parsed.password is not None:
        raise SSRFBlockedError("Embedded URL credentials are prohibited", target_url=candidate)

    hostname = parsed.hostname.strip().lower().rstrip(".")
    if hostname in _BLOCKED_HOSTNAMES or any(hostname.endswith(sfx) for sfx in _BLOCKED_SUFFIXES):
        raise SSRFBlockedError(
            f"Host '{hostname}' is blocked by internal network SSRF protection",
            target_url=candidate,
        )

    # Check raw IP literals immediately.
    try:
        ip_lit = ipaddress.ip_address(hostname)
    except ValueError:
        ip_lit = None
    if ip_lit is not None and _is_disallowed_ip(ip_lit):
        raise SSRFBlockedError(
            f"Target IP '{ip_lit}' falls within a private or reserved network range",
            target_url=candidate,
        )

    # Optional explicit domain allowlist verification.
    cleaned_domains = [d.strip().lower().lstrip(".") for d in allowed_domains if d and d.strip()]
    if cleaned_domains and not any(
        hostname == dom or hostname.endswith(f".{dom}") for dom in cleaned_domains
    ):
        raise SSRFBlockedError(
            f"Domain '{hostname}' is not listed in allowed_domains {cleaned_domains}",
            target_url=candidate,
        )

    if resolve_dns and ip_lit is None:
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        try:
            infos = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
        except socket.gaierror:
            # Allow unresolved hostnames to surface as HTTP connection errors unless IP is private.
            infos = []
        for _fam, _type, _proto, _canon, sockaddr in infos:
            ip_str = str(sockaddr[0]).split("%", 1)[0]
            try:
                resolved = ipaddress.ip_address(ip_str)
            except ValueError:
                continue
            if _is_disallowed_ip(resolved):
                raise SSRFBlockedError(
                    f"Host '{hostname}' resolved to restricted internal address {resolved}",
                    target_url=candidate,
                )

    return candidate


async def validate_external_url(
    url: str | None,
    *,
    allowed_domains: Iterable[str] = (),
    resolve_dns: bool = True,
) -> str:
    """Async wrapper running DNS-backed SSRF checks off the event loop."""
    return await asyncio.to_thread(
        validate_external_url_sync,
        url,
        allowed_domains=list(allowed_domains),
        resolve_dns=resolve_dns,
    )


def extract_source_http_status(exc: Any) -> int | None:
    """Resolve upstream HTTP status from HttpCollectionError codes (`SOURCE_HTTP_403` -> 403)."""
    code = str(getattr(exc, "code", "") or "")
    if code.startswith("SOURCE_HTTP_"):
        suffix = code.removeprefix("SOURCE_HTTP_")
        if suffix.isdigit():
            return int(suffix)
    raw = getattr(exc, "status_code", None)
    return int(raw) if isinstance(raw, int) else None
