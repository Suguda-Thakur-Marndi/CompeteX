"""Structured JSON logging, correlation/trace context, and automatic secret redaction."""

from __future__ import annotations

import json
import logging
import re
import sys
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

request_id_ctx: ContextVar[str] = ContextVar("request_id", default="-")
trace_id_ctx: ContextVar[str] = ContextVar("trace_id", default="-")
span_id_ctx: ContextVar[str] = ContextVar("span_id", default="-")

_EXTRA_FIELDS = (
    "http_method",
    "http_path",
    "status_code",
    "duration_ms",
    "event_type",
    "organization_id",
    "user_id",
    "component",
    "attempt",
)

_SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(Bearer\s+)[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE), r"\1***REDACTED***"),
    (
        re.compile(r"(postgresql(?:\+asyncpg)?://[^:\s/@]+:)[^@\s/]+(@)", re.IGNORECASE),
        r"\1***REDACTED***\2",
    ),
    (re.compile(r"(redis(?:s)?://[^:\s/@]*:)[^@\s/]+(@)", re.IGNORECASE), r"\1***REDACTED***\2"),
    (
        re.compile(
            r"\b(sk-[A-Za-z0-9_\-\*]{6,}|AIza[A-Za-z0-9_\-]{8,}|AQ\.[A-Za-z0-9_\-\.]{8,})\b"
        ),
        "***REDACTED***",
    ),
    (
        re.compile(
            r"""(["']?(?:password|passwd|secret|api[_-]?key|access[_-]?token|refresh[_-]?token|jwt[_-]?secret[_-]?key|authorization|bearer[_-]?token|encryption[_-]?key)["']?\s*[:=]\s*["']?)([^\s"',}&\]]+)""",
            re.IGNORECASE,
        ),
        r"\1***REDACTED***",
    ),
    (
        re.compile(r"([?&](?:key|api_key|token|secret|password)=)[^&\s]+", re.IGNORECASE),
        r"\1***REDACTED***",
    ),
)


def redact_sensitive_text(text: str) -> str:
    """Scrub API keys, bearer tokens, passwords, and connection-string secrets from text."""
    if not text:
        return text
    sanitized = text
    for pattern, replacement in _SECRET_PATTERNS:
        sanitized = pattern.sub(replacement, sanitized)
    return sanitized


class JsonLogFormatter(logging.Formatter):
    """Formats log records as single-line JSON objects with correlation IDs and redaction."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "request_id": request_id_ctx.get(),
            "trace_id": trace_id_ctx.get(),
            "span_id": span_id_ctx.get(),
            "message": redact_sensitive_text(record.getMessage()),
        }
        for field_name in _EXTRA_FIELDS:
            value = getattr(record, field_name, None)
            if value is not None:
                if isinstance(value, str):
                    payload[field_name] = redact_sensitive_text(value)
                else:
                    payload[field_name] = value
        if record.exc_info:
            payload["exception"] = redact_sensitive_text(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(log_level: str = "INFO") -> None:
    """Configure root and server loggers with structured JSON formatting."""
    level = getattr(logging, log_level.upper(), logging.INFO)

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonLogFormatter())

    root_logger = logging.getLogger()
    root_logger.handlers.clear()
    root_logger.addHandler(handler)
    root_logger.setLevel(level)

    for logger_name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        server_logger = logging.getLogger(logger_name)
        server_logger.handlers.clear()
        server_logger.addHandler(handler)
        server_logger.setLevel(level)
        server_logger.propagate = False
