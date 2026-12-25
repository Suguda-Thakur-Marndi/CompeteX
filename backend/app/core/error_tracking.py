"""Optional Sentry error-tracking bootstrap with PII suppression & secret scrubbing."""

from __future__ import annotations

import logging
from typing import Any

from app.core.config import Settings
from app.core.logging import redact_sensitive_text

logger = logging.getLogger(__name__)
_sentry_initialized = False


def scrub_sentry_event(
    event: dict[str, Any], _hint: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Strip credentials, tokens, authorization headers & cookies before external transmission."""
    req = event.get("request")
    if isinstance(req, dict):
        if isinstance(req.get("headers"), dict):
            req["headers"] = {
                k: "***REDACTED***"
                if k.lower() in ("authorization", "cookie", "x-csrf-token", "x-api-key")
                else v
                for k, v in req["headers"].items()
            }
        req.pop("cookies", None)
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
        return {"configured": True, "active": True, "provider": "sentry"}
    try:
        import sentry_sdk  # type: ignore[import-not-found]
    except ImportError:
        logger.warning(
            "SENTRY_DSN is configured, but sentry-sdk is not installed; skipping external reporting"
        )
        return {"configured": True, "active": False, "reason": "sentry-sdk not installed"}

    sentry_sdk.init(
        dsn=settings.sentry_dsn,
        environment=settings.environment,
        release=f"competex-ai@{settings.app_version}",
        traces_sample_rate=max(0.0, min(1.0, float(settings.sentry_traces_sample_rate))),
        send_default_pii=False,
        before_send=scrub_sentry_event,
    )
    _sentry_initialized = True
    logger.info("Sentry error tracking initialized cleanly (%s)", settings.environment)
    return {"configured": True, "active": True, "provider": "sentry"}
