"""Optional Sentry error-tracking bootstrap with PII suppression & secret scrubbing."""

from __future__ import annotations

import logging
from typing import Any

from app.core.config import Settings
from app.core.logging import redact_sensitive_text

logger = logging.getLogger(__name__)
_sentry_initialized = False

_REDACTED_HEADER_KEYS = frozenset(
    {"authorization", "cookie", "set-cookie", "x-csrf-token", "x-api-key", "proxy-authorization"}
)
_REDACTED_DATA_TOKENS = (
    "secret",
    "password",
    "passwd",
    "token",
    "api_key",
    "apikey",
    "cookie",
    "authorization",
    "private_key",
    "credential",
    "client_secret",
    "dsn",
)


def _scrub_mapping(mapping: dict[str, Any]) -> dict[str, Any]:
    cleaned: dict[str, Any] = {}
    for k, v in mapping.items():
        key_str = str(k)
        key_lower = key_str.lower()
        if any(tok in key_lower for tok in _REDACTED_DATA_TOKENS):
            cleaned[key_str] = "***REDACTED***"
        elif isinstance(v, dict):
            cleaned[key_str] = _scrub_mapping(v)
        elif isinstance(v, list):
            cleaned[key_str] = [
                _scrub_mapping(item)
                if isinstance(item, dict)
                else redact_sensitive_text(item)
                if isinstance(item, str)
                else item
                for item in v
            ]
        elif isinstance(v, str):
            cleaned[key_str] = redact_sensitive_text(v)
        else:
            cleaned[key_str] = v
    return cleaned


def scrub_sentry_event(
    event: dict[str, Any], _hint: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Strip credentials, tokens, PII, query secrets & cookies before external transmission."""
    req = event.get("request")
    if isinstance(req, dict):
        if isinstance(req.get("headers"), dict):
            req["headers"] = {
                k: "***REDACTED***" if str(k).lower() in _REDACTED_HEADER_KEYS else v
                for k, v in req["headers"].items()
            }
        req.pop("cookies", None)
        if isinstance(req.get("query_string"), str):
            req["query_string"] = redact_sensitive_text(req["query_string"])
        elif isinstance(req.get("query_string"), dict):
            req["query_string"] = _scrub_mapping(req["query_string"])
        if isinstance(req.get("data"), dict):
            req["data"] = _scrub_mapping(req["data"])
        elif isinstance(req.get("data"), str):
            req["data"] = redact_sensitive_text(req["data"])

    if isinstance(event.get("user"), dict):
        # Preserve anonymous opaque user id only; never transmit email, username, or IP.
        uid = event["user"].get("id")
        event["user"] = {"id": str(uid)} if uid is not None else {}

    if isinstance(event.get("extra"), dict):
        event["extra"] = _scrub_mapping(event["extra"])

    breadcrumbs = event.get("breadcrumbs")
    if isinstance(breadcrumbs, dict) and isinstance(breadcrumbs.get("values"), list):
        for crumb in breadcrumbs["values"]:
            if isinstance(crumb, dict):
                if isinstance(crumb.get("message"), str):
                    crumb["message"] = redact_sensitive_text(crumb["message"])
                if isinstance(crumb.get("data"), dict):
                    crumb["data"] = _scrub_mapping(crumb["data"])

    if isinstance(event.get("message"), str):
        event["message"] = redact_sensitive_text(event["message"])
    exc_info = event.get("exception")
    if isinstance(exc_info, dict) and isinstance(exc_info.get("values"), list):
        for item in exc_info["values"]:
            if isinstance(item, dict) and isinstance(item.get("value"), str):
                item["value"] = redact_sensitive_text(item["value"])
    return event


def init_error_tracking(settings: Settings) -> dict[str, Any]:
    """Initialize Sentry SDK cleanly when SENTRY_DSN is set and sentry-sdk is installed."""
    global _sentry_initialized
    if not settings.sentry_dsn:
        return {"configured": False, "active": False, "reason": "SENTRY_DSN not set"}
    if _sentry_initialized:
        return {
            "configured": True,
            "active": True,
            "provider": "sentry",
            "environment": settings.environment,
            "release": f"competex-ai@{settings.app_version}",
        }
    try:
        import sentry_sdk  # type: ignore[import-not-found]
    except ImportError:
        logger.warning(
            "SENTRY_DSN is configured, but sentry-sdk is not installed; skipping external reporting"
        )
        return {"configured": True, "active": False, "reason": "sentry-sdk not installed"}

    release = f"competex-ai@{settings.app_version}"
    sentry_sdk.init(
        dsn=settings.sentry_dsn,
        environment=settings.environment,
        release=release,
        traces_sample_rate=max(0.0, min(1.0, float(settings.sentry_traces_sample_rate))),
        send_default_pii=False,
        before_send=scrub_sentry_event,
    )
    _sentry_initialized = True
    logger.info("Sentry error tracking initialized cleanly (%s)", settings.environment)
    return {
        "configured": True,
        "active": True,
        "provider": "sentry",
        "environment": settings.environment,
        "release": release,
    }


def capture_exception_safe(exc: BaseException, *, tags: dict[str, str] | None = None) -> bool:
    """Forward an exception to Sentry only when initialized; never raise or leak secrets."""
    if not _sentry_initialized:
        return False
    try:
        import sentry_sdk  # type: ignore[import-not-found]

        if tags:
            with sentry_sdk.push_scope() as scope:
                for k, v in tags.items():
                    scope.set_tag(str(k), redact_sensitive_text(str(v))[:128])
                sentry_sdk.capture_exception(exc)
        else:
            sentry_sdk.capture_exception(exc)
        return True
    except Exception:
        return False


def reset_error_tracking_for_tests() -> None:
    """Reset module init flag strictly for isolated automated tests."""
    global _sentry_initialized
    _sentry_initialized = False
