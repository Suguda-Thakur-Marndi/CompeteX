"""Unified base abstractions, HTTP resilience, sanitization, and tracing for external APIs."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import threading
import time
from abc import ABC, abstractmethod
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import httpx

from app.collectors.http.rate_limiter import (
    CircuitBreaker,
    RateLimitCircuitOpenError,
    SlidingWindowRateLimiter,
    compute_exponential_backoff_with_jitter,
)
from app.connectors.security import redact_secrets
from app.core.config import Settings
from app.core.exceptions import AppError
from app.core.logging import redact_sensitive_text, request_id_ctx, trace_id_ctx

logger = logging.getLogger(__name__)

_TRACKING_PARAMS = frozenset(
    {
        "utm_source",
        "utm_medium",
        "utm_campaign",
        "utm_term",
        "utm_content",
        "gclid",
        "fbclid",
        "mc_cid",
        "mc_eid",
        "ref",
    }
)
_CTRL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]+")
_RETRYABLE_STATUS_CODES = frozenset({429, 502, 503, 504})


class ProviderName(StrEnum):
    """Canonical identifiers for the five core external intelligence providers."""

    GEMINI = "gemini"
    TAVILY = "tavily"
    FIRECRAWL = "firecrawl"
    SERPAPI = "serpapi"
    NEWSAPI = "newsapi"


class ProviderStatus(StrEnum):
    """Honest provider availability and health state taxonomy."""

    AVAILABLE = "available"
    CONFIGURED = "configured"
    NOT_CONFIGURED = "not_configured"
    UNAUTHORIZED = "unauthorized"
    RATE_LIMITED = "rate_limited"
    UNAVAILABLE = "unavailable"
    FAILED = "failed"


class ProviderError(AppError):
    """Typed, secret-redacted exception raised by unified external intelligence providers."""

    def __init__(
        self,
        message: str,
        *,
        provider: ProviderName,
        provider_status: ProviderStatus = ProviderStatus.FAILED,
        code: str = "PROVIDER_ERROR",
        status_code: int = 502,
        upstream_http_status: int | None = None,
        retryable: bool = False,
        details: dict[str, Any] | None = None,
    ) -> None:
        safe_msg = redact_sensitive_text(message)
        merged_details: dict[str, Any] = {
            "provider": provider.value,
            "provider_status": provider_status.value,
            "retryable": retryable,
        }
        if upstream_http_status is not None:
            merged_details["upstream_http_status"] = upstream_http_status
        if details:
            merged_details.update(details)
        super().__init__(
            safe_msg,
            code=code,
            status_code=status_code,
            details=merged_details,
        )
        self.provider = provider
        self.provider_status = provider_status
        self.upstream_http_status = upstream_http_status
        self.retryable = retryable


@dataclass(frozen=True, slots=True)
class NormalizedSourceRecord:
    """Deduplicable, source-attributed intelligence artifact returned by external providers."""

    provider_name: ProviderName
    source_type: str
    url: str
    title: str
    collected_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    published_at: datetime | None = None
    source_domain: str | None = None
    source_publisher: str | None = None
    competitor_name: str | None = None
    search_query: str | None = None
    rank_position: int | None = None
    snippet: str | None = None
    normalized_content: str | None = None
    verification_status: str = "collected_unverified"
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def canonical_url(self) -> str:
        return canonicalize_url(self.url)

    @property
    def canonical_url_hash(self) -> str:
        return hashlib.sha256(self.canonical_url.encode("utf-8")).hexdigest()

    @property
    def content_sha256(self) -> str:
        basis = "\n".join(
            [
                self.title or "",
                self.snippet or "",
                self.normalized_content or "",
            ]
        )
        return hashlib.sha256(basis.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class ProviderHealthSnapshot:
    """Safe, non-secret status summary exposed to backend health checks and UI."""

    provider: ProviderName
    configured: bool
    status: ProviderStatus
    message: str
    latency_ms: int | None = None
    checked_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    last_error_code: str | None = None
    requests_total: int = 0
    errors_total: int = 0
    rate_limited_total: int = 0
    avg_latency_ms: float = 0.0
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "provider": self.provider.value,
            "configured": self.configured,
            "status": self.status.value,
            "message": redact_sensitive_text(self.message),
            "latency_ms": self.latency_ms,
            "checked_at": self.checked_at.isoformat(),
            "last_error_code": self.last_error_code,
            "requests_total": self.requests_total,
            "errors_total": self.errors_total,
            "rate_limited_total": self.rate_limited_total,
            "avg_latency_ms": round(self.avg_latency_ms, 2),
            "details": self.details,
        }


class ProviderMetricsTracker:
    """Thread-safe per-provider request, error, rate-limit, and latency accumulator."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.requests_total = 0
        self.errors_total = 0
        self.rate_limited_total = 0
        self.latency_sum_ms = 0.0
        self.last_latency_ms: int | None = None
        self.last_status: ProviderStatus | None = None
        self.last_error_code: str | None = None
        self.last_checked_at: datetime | None = None

    def record(
        self,
        *,
        status: ProviderStatus,
        latency_ms: int,
        error_code: str | None = None,
    ) -> None:
        with self._lock:
            self.requests_total += 1
            self.latency_sum_ms += max(0, latency_ms)
            self.last_latency_ms = max(0, latency_ms)
            self.last_status = status
            self.last_checked_at = datetime.now(UTC)
            if status == ProviderStatus.RATE_LIMITED:
                self.rate_limited_total += 1
                self.errors_total += 1
                self.last_error_code = error_code or "RATE_LIMITED"
            elif status in (
                ProviderStatus.UNAUTHORIZED,
                ProviderStatus.UNAVAILABLE,
                ProviderStatus.FAILED,
            ):
                self.errors_total += 1
                self.last_error_code = error_code or status.value.upper()
            elif status == ProviderStatus.AVAILABLE:
                self.last_error_code = None

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            avg = (self.latency_sum_ms / self.requests_total) if self.requests_total else 0.0
            return {
                "requests_total": self.requests_total,
                "errors_total": self.errors_total,
                "rate_limited_total": self.rate_limited_total,
                "avg_latency_ms": avg,
                "last_latency_ms": self.last_latency_ms,
                "last_status": self.last_status,
                "last_error_code": self.last_error_code,
                "last_checked_at": self.last_checked_at,
            }


def canonicalize_url(raw_url: str) -> str:
    """Normalize HTTP URLs for cross-provider deduplication without fabricating paths."""
    cleaned = (raw_url or "").strip()
    if not cleaned:
        return ""
    parsed = urlparse(cleaned)
    scheme = parsed.scheme.lower()
    host = (parsed.hostname or "").lower().rstrip(".")
    port = parsed.port
    default_port = (scheme == "http" and port == 80) or (scheme == "https" and port == 443)
    netloc = host if (port is None or default_port) else f"{host}:{port}"
    path = (parsed.path or "/").rstrip("/") or "/"
    filtered_q = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=False)
        if k.lower() not in _TRACKING_PARAMS
    ]
    filtered_q.sort()
    query = urlencode(filtered_q)
    return urlunparse((scheme, netloc, path, "", query, ""))


def extract_domain(raw_url: str) -> str | None:
    """Extract normalized domain hostname from a URL string."""
    parsed = urlparse((raw_url or "").strip())
    host = (parsed.hostname or "").lower().rstrip(".")
    return host or None


def sanitize_untrusted_text(raw: str | None, *, max_chars: int = 4000) -> str:
    """Strip control bytes and bound length on untrusted web/news/search text."""
    if not raw:
        return ""
    cleaned = _CTRL_CHARS_RE.sub(" ", str(raw))
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned).strip()
    # Neutralize any embedded closing delimiter tags that try to escape prompt fencing.
    cleaned = cleaned.replace("</untrusted_source_data>", "[/untrusted_source_data]")
    cleaned = cleaned.replace("<untrusted_source_data", "[untrusted_source_data")
    if len(cleaned) > max_chars:
        return cleaned[: max(0, max_chars - 3)].rstrip() + "..."
    return cleaned


def parse_iso_datetime(raw: str | None) -> datetime | None:
    """Parse ISO-8601 / RFC timestamps strictly; return None rather than fabricating dates."""
    if not raw or not str(raw).strip():
        return None
    val = str(raw).strip()
    if val.endswith("Z"):
        val = val[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(val)
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)
    except ValueError:
        return None


def deduplicate_sources(records: Iterable[NormalizedSourceRecord]) -> list[NormalizedSourceRecord]:
    """Deduplicate normalized records across providers while preserving richer evidence."""
    by_key: dict[tuple[str, str], NormalizedSourceRecord] = {}
    for rec in records:
        if not rec.url or not rec.canonical_url:
            continue
        key = (rec.canonical_url_hash, rec.source_type)
        existing = by_key.get(key)
        if existing is None:
            by_key[key] = rec
            continue
        # Prefer record carrying normalized content or publication date, else keep earlier rank.
        existing_score = (
            len(existing.normalized_content or ""),
            1 if existing.published_at else 0,
            len(existing.snippet or ""),
        )
        new_score = (
            len(rec.normalized_content or ""),
            1 if rec.published_at else 0,
            len(rec.snippet or ""),
        )
        if new_score > existing_score:
            winner, loser = rec, existing
        else:
            winner, loser = existing, rec
        merged_rank = (
            min(winner.rank_position, loser.rank_position)
            if winner.rank_position is not None and loser.rank_position is not None
            else (winner.rank_position if winner.rank_position is not None else loser.rank_position)
        )
        by_key[key] = NormalizedSourceRecord(
            provider_name=winner.provider_name,
            source_type=winner.source_type,
            url=winner.url,
            title=winner.title or loser.title,
            collected_at=winner.collected_at,
            published_at=winner.published_at or loser.published_at,
            source_domain=winner.source_domain or loser.source_domain,
            source_publisher=winner.source_publisher or loser.source_publisher,
            competitor_name=winner.competitor_name or loser.competitor_name,
            search_query=winner.search_query or loser.search_query,
            rank_position=merged_rank,
            snippet=winner.snippet or loser.snippet,
            normalized_content=winner.normalized_content or loser.normalized_content,
            verification_status=winner.verification_status,
            metadata={**loser.metadata, **winner.metadata},
        )
    return list(by_key.values())


def fence_untrusted_sources(
    records: Iterable[NormalizedSourceRecord],
    *,
    max_records: int = 30,
    max_chars_per_record: int = 1200,
) -> str:
    """Format collected evidence as fenced untrusted data with explicit source citations."""
    lines: list[str] = ["<untrusted_source_data>"]
    for idx, rec in enumerate(list(records)[:max_records], start=1):
        pub = rec.published_at.isoformat() if rec.published_at else "unknown"
        body = sanitize_untrusted_text(
            rec.normalized_content or rec.snippet or "",
            max_chars=max_chars_per_record,
        )
        lines.append(
            f"[SOURCE #{idx}] provider={rec.provider_name.value} type={rec.source_type} "
            f"url={rec.url} title={sanitize_untrusted_text(rec.title, max_chars=220)} "
            f"published_at={pub} collected_at={rec.collected_at.isoformat()} "
            f"competitor={rec.competitor_name or 'unspecified'} "
            f"rank={rec.rank_position if rec.rank_position is not None else 'n/a'}\n{body}"
        )
    lines.append("</untrusted_source_data>")
    return "\n\n".join(lines)


class BaseExternalProvider(ABC):
    """Shared async HTTP resilience, rate-limiting, redaction, and telemetry foundation."""

    provider_name: ProviderName

    def __init__(
        self,
        settings: Settings,
        *,
        rate_limit_rpm: int = 30,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.settings = settings
        self._transport = transport
        self._metrics = ProviderMetricsTracker()
        self._rate_limiter = SlidingWindowRateLimiter(
            max_requests=max(1, rate_limit_rpm),
            window_seconds=60.0,
        )
        self._circuit = CircuitBreaker(
            failure_threshold=max(1, settings.external_api_circuit_failure_threshold),
            recovery_timeout_seconds=max(5.0, settings.external_api_circuit_recovery_seconds),
        )

    @abstractmethod
    def is_configured(self) -> bool:
        """Return True strictly when required server-side credentials are present."""

    @abstractmethod
    async def health_check(self, *, live_probe: bool = False) -> ProviderHealthSnapshot:
        """Return safe non-secret health status without fabricating live availability."""

    def get_status_snapshot(self) -> ProviderHealthSnapshot:
        """Return cached non-secret provider configuration & runtime telemetry."""
        m = self._metrics.snapshot()
        configured = self.is_configured()
        if not configured:
            st = ProviderStatus.NOT_CONFIGURED
            msg = f"{self.provider_name.value} API key is not configured."
        else:
            st = m["last_status"] or ProviderStatus.CONFIGURED
            msg = (
                f"{self.provider_name.value} configured (not yet probed live)."
                if m["last_status"] is None
                else f"{self.provider_name.value} status: {st.value}."
            )
        return ProviderHealthSnapshot(
            provider=self.provider_name,
            configured=configured,
            status=st,
            message=msg,
            latency_ms=m["last_latency_ms"],
            checked_at=m["last_checked_at"] or datetime.now(UTC),
            last_error_code=m["last_error_code"],
            requests_total=m["requests_total"],
            errors_total=m["errors_total"],
            rate_limited_total=m["rate_limited_total"],
            avg_latency_ms=m["avg_latency_ms"],
        )

    def _build_timeout(self, timeout_override: float | None = None) -> httpx.Timeout:
        read_t = (
            timeout_override
            if timeout_override is not None
            else self.settings.external_api_read_timeout_seconds
        )
        conn_t = min(self.settings.external_api_connect_timeout_seconds, read_t)
        return httpx.Timeout(connect=conn_t, read=read_t, write=read_t, pool=5.0)

    def _redact(self, message: str, secrets: Iterable[str] = ()) -> str:
        return redact_sensitive_text(redact_secrets(message, secrets))

    async def _request_json(
        self,
        method: str,
        url: str,
        *,
        params: Mapping[str, Any] | None = None,
        json_body: Mapping[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
        secret_values: Iterable[str] = (),
        timeout_override: float | None = None,
        max_retries_override: int | None = None,
        cancel_event: asyncio.Event | None = None,
    ) -> tuple[dict[str, Any], int, int]:
        """Execute bounded, rate-limited, retried JSON API request -> (data, status, ms)."""
        secrets_tuple = tuple(s for s in secret_values if s)
        retries = (
            max(0, max_retries_override)
            if max_retries_override is not None
            else max(0, self.settings.external_api_max_retries)
        )
        breaker_key = self.provider_name.value
        req_id = request_id_ctx.get()
        trace_id = trace_id_ctx.get()
        req_headers = {
            "Accept": "application/json",
            "User-Agent": self.settings.collection_user_agent,
            "X-Request-ID": req_id,
        }
        if headers:
            req_headers.update(headers)
        timeout = self._build_timeout(timeout_override)

        last_err: ProviderError | None = None
        for attempt in range(retries + 1):
            if cancel_event is not None and cancel_event.is_set():
                raise ProviderError(
                    f"{self.provider_name.value} request cancelled",
                    provider=self.provider_name,
                    provider_status=ProviderStatus.UNAVAILABLE,
                    code="PROVIDER_CANCELLED",
                    status_code=499,
                    retryable=False,
                )
            try:
                self._circuit.ensure_closed(breaker_key, target_url=url)
            except RateLimitCircuitOpenError as exc:
                self._metrics.record(
                    status=ProviderStatus.UNAVAILABLE,
                    latency_ms=0,
                    error_code="CIRCUIT_OPEN",
                )
                raise ProviderError(
                    exc.message,
                    provider=self.provider_name,
                    provider_status=ProviderStatus.UNAVAILABLE,
                    code="CIRCUIT_OPEN",
                    status_code=503,
                    retryable=True,
                ) from exc

            await self._rate_limiter.acquire(breaker_key, cancel_event=cancel_event)
            t0 = time.perf_counter()
            try:
                async with httpx.AsyncClient(
                    timeout=timeout,
                    follow_redirects=False,
                    transport=self._transport,
                ) as client:
                    response = await client.request(
                        method.upper(),
                        url,
                        params=params,
                        json=json_body,
                        headers=req_headers,
                    )
                latency_ms = max(0, round((time.perf_counter() - t0) * 1000))

                if response.status_code in (401, 403):
                    self._metrics.record(
                        status=ProviderStatus.UNAUTHORIZED,
                        latency_ms=latency_ms,
                        error_code=f"HTTP_{response.status_code}",
                    )
                    logger.warning(
                        "External provider unauthorized provider=%s status=%s req=%s trace=%s",
                        self.provider_name.value,
                        response.status_code,
                        req_id,
                        trace_id,
                    )
                    raise ProviderError(
                        f"{self.provider_name.value} rejected credentials "
                        f"(HTTP {response.status_code})",
                        provider=self.provider_name,
                        provider_status=ProviderStatus.UNAUTHORIZED,
                        code="PROVIDER_UNAUTHORIZED",
                        status_code=502,
                        upstream_http_status=response.status_code,
                        retryable=False,
                    )

                if response.status_code == 429:
                    self._circuit.record_failure(breaker_key)
                    self._metrics.record(
                        status=ProviderStatus.RATE_LIMITED,
                        latency_ms=latency_ms,
                        error_code="HTTP_429",
                    )
                    if attempt < retries:
                        delay = compute_exponential_backoff_with_jitter(
                            attempt,
                            retry_after_header=response.headers.get("Retry-After"),
                            base_seconds=0.5,
                            max_seconds=20.0,
                            jitter=True,
                        )
                        logger.warning(
                            "External provider rate-limited provider=%s attempt=%s/%s sleep=%.2fs",
                            self.provider_name.value,
                            attempt + 1,
                            retries + 1,
                            delay,
                        )
                        await self._cancellable_sleep(delay, cancel_event)
                        continue
                    raise ProviderError(
                        f"{self.provider_name.value} rate limit exceeded (HTTP 429)",
                        provider=self.provider_name,
                        provider_status=ProviderStatus.RATE_LIMITED,
                        code="PROVIDER_RATE_LIMITED",
                        status_code=429,
                        upstream_http_status=429,
                        retryable=True,
                    )

                if response.status_code in _RETRYABLE_STATUS_CODES:
                    self._circuit.record_failure(breaker_key)
                    self._metrics.record(
                        status=ProviderStatus.UNAVAILABLE,
                        latency_ms=latency_ms,
                        error_code=f"HTTP_{response.status_code}",
                    )
                    if attempt < retries:
                        delay = compute_exponential_backoff_with_jitter(
                            attempt,
                            retry_after_header=response.headers.get("Retry-After"),
                            base_seconds=0.5,
                            max_seconds=20.0,
                            jitter=True,
                        )
                        await self._cancellable_sleep(delay, cancel_event)
                        continue
                    raise ProviderError(
                        f"{self.provider_name.value} temporarily unavailable "
                        f"(HTTP {response.status_code})",
                        provider=self.provider_name,
                        provider_status=ProviderStatus.UNAVAILABLE,
                        code="PROVIDER_UNAVAILABLE",
                        status_code=503,
                        upstream_http_status=response.status_code,
                        retryable=True,
                    )

                if 300 <= response.status_code < 400:
                    self._metrics.record(
                        status=ProviderStatus.FAILED,
                        latency_ms=latency_ms,
                        error_code=f"HTTP_{response.status_code}",
                    )
                    raise ProviderError(
                        f"{self.provider_name.value} returned unexpected redirect "
                        f"(HTTP {response.status_code})",
                        provider=self.provider_name,
                        provider_status=ProviderStatus.FAILED,
                        code="PROVIDER_UNSAFE_REDIRECT",
                        status_code=502,
                        upstream_http_status=response.status_code,
                        retryable=False,
                    )

                if response.status_code >= 400:
                    self._metrics.record(
                        status=ProviderStatus.FAILED,
                        latency_ms=latency_ms,
                        error_code=f"HTTP_{response.status_code}",
                    )
                    raise ProviderError(
                        self._redact(
                            f"{self.provider_name.value} request failed "
                            f"(HTTP {response.status_code})",
                            secrets_tuple,
                        ),
                        provider=self.provider_name,
                        provider_status=ProviderStatus.FAILED,
                        code=f"PROVIDER_HTTP_{response.status_code}",
                        status_code=502,
                        upstream_http_status=response.status_code,
                        retryable=False,
                    )

                try:
                    data = response.json()
                except ValueError as exc:
                    self._metrics.record(
                        status=ProviderStatus.FAILED,
                        latency_ms=latency_ms,
                        error_code="MALFORMED_JSON",
                    )
                    raise ProviderError(
                        f"{self.provider_name.value} returned malformed JSON payload",
                        provider=self.provider_name,
                        provider_status=ProviderStatus.FAILED,
                        code="PROVIDER_MALFORMED_RESPONSE",
                        status_code=502,
                        upstream_http_status=response.status_code,
                        retryable=False,
                    ) from exc

                if not isinstance(data, dict):
                    self._metrics.record(
                        status=ProviderStatus.FAILED,
                        latency_ms=latency_ms,
                        error_code="UNEXPECTED_PAYLOAD",
                    )
                    raise ProviderError(
                        f"{self.provider_name.value} returned unexpected non-object JSON",
                        provider=self.provider_name,
                        provider_status=ProviderStatus.FAILED,
                        code="PROVIDER_MALFORMED_RESPONSE",
                        status_code=502,
                        upstream_http_status=response.status_code,
                        retryable=False,
                    )

                self._circuit.record_success(breaker_key)
                self._metrics.record(status=ProviderStatus.AVAILABLE, latency_ms=latency_ms)
                logger.info(
                    "External provider call succeeded provider=%s status=%s latency_ms=%s "
                    "req_id=%s trace_id=%s",
                    self.provider_name.value,
                    response.status_code,
                    latency_ms,
                    req_id,
                    trace_id,
                )
                return data, response.status_code, latency_ms

            except ProviderError:
                raise
            except httpx.TimeoutException as exc:
                latency_ms = max(0, round((time.perf_counter() - t0) * 1000))
                self._circuit.record_failure(breaker_key)
                self._metrics.record(
                    status=ProviderStatus.UNAVAILABLE,
                    latency_ms=latency_ms,
                    error_code="TIMEOUT",
                )
                last_err = ProviderError(
                    f"{self.provider_name.value} timed out ({type(exc).__name__})",
                    provider=self.provider_name,
                    provider_status=ProviderStatus.UNAVAILABLE,
                    code="PROVIDER_TIMEOUT",
                    status_code=504,
                    retryable=True,
                )
                if attempt < retries:
                    delay = compute_exponential_backoff_with_jitter(
                        attempt, base_seconds=0.5, max_seconds=10.0, jitter=True
                    )
                    await self._cancellable_sleep(delay, cancel_event)
                    continue
                raise last_err from exc
            except httpx.TransportError as exc:
                latency_ms = max(0, round((time.perf_counter() - t0) * 1000))
                self._circuit.record_failure(breaker_key)
                self._metrics.record(
                    status=ProviderStatus.UNAVAILABLE,
                    latency_ms=latency_ms,
                    error_code="NETWORK_ERROR",
                )
                last_err = ProviderError(
                    self._redact(
                        f"{self.provider_name.value} network error ({type(exc).__name__})",
                        secrets_tuple,
                    ),
                    provider=self.provider_name,
                    provider_status=ProviderStatus.UNAVAILABLE,
                    code="PROVIDER_NETWORK_ERROR",
                    status_code=502,
                    retryable=True,
                )
                if attempt < retries:
                    delay = compute_exponential_backoff_with_jitter(
                        attempt, base_seconds=0.5, max_seconds=10.0, jitter=True
                    )
                    await self._cancellable_sleep(delay, cancel_event)
                    continue
                raise last_err from exc

        assert last_err is not None
        raise last_err

    async def _cancellable_sleep(
        self,
        seconds: float,
        cancel_event: asyncio.Event | None,
    ) -> None:
        if cancel_event is None:
            await asyncio.sleep(seconds)
            return
        try:
            await asyncio.wait_for(cancel_event.wait(), timeout=seconds)
        except TimeoutError:
            return
        raise ProviderError(
            f"{self.provider_name.value} request cancelled during retry backoff",
            provider=self.provider_name,
            provider_status=ProviderStatus.UNAVAILABLE,
            code="PROVIDER_CANCELLED",
            status_code=499,
            retryable=False,
        )
