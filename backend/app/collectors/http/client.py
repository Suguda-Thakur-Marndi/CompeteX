"""Asynchronous HTTP collection client with pooling, rate limits, and retries."""

import asyncio
import logging
import time
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import urlparse

import httpx

from app.collectors.http.rate_limiter import (
    CircuitBreaker,
    RateLimitCircuitOpenError,
    SlidingWindowRateLimiter,
    compute_exponential_backoff_with_jitter,
)
from app.core.exceptions import AppError
from app.proxy.config import ProxyEndpoint

logger = logging.getLogger(__name__)

_RETRYABLE_STATUS_CODES = {429, 502, 503, 504}


class HttpCollectionError(AppError):
    """Raised when an HTTP collection request fails or is cancelled."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "HTTP_COLLECTION_ERROR",
        status_code: int = 502,
        target_url: str | None = None,
        retryable: bool = False,
    ) -> None:
        super().__init__(
            message,
            code=code,
            status_code=status_code,
            details={"target_url": target_url, "retryable": retryable},
        )
        self.target_url = target_url
        self.retryable = retryable


class CollectionCancelledError(HttpCollectionError):
    """Raised when an active collection task is cancelled mid-flight."""

    def __init__(self, target_url: str | None = None) -> None:
        super().__init__(
            "Collection request cancelled",
            code="COLLECTION_CANCELLED",
            status_code=499,
            target_url=target_url,
            retryable=False,
        )


@dataclass(frozen=True, slots=True)
class HttpFetchResponse:
    """Normalized HTTP response captured by AsyncHttpCollectionClient."""

    url: str
    status_code: int
    content: bytes
    content_type: str
    headers: dict[str, str]
    fetched_at: datetime


class AsyncHttpCollectionClient:
    """Bounded async HTTPX collector supporting proxies, rate limits, and cancellation."""

    def __init__(
        self,
        *,
        user_agent: str,
        timeout_seconds: float = 20.0,
        max_concurrency: int = 5,
        max_retries: int = 2,
        min_request_interval_seconds: float = 0.5,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if max_concurrency <= 0:
            raise ValueError("max_concurrency must be positive")
        self.user_agent = user_agent
        self.timeout_seconds = timeout_seconds
        self.max_retries = max(0, max_retries)
        self.min_request_interval_seconds = max(0.0, min_request_interval_seconds)
        self._semaphore = asyncio.Semaphore(max_concurrency)
        self._host_locks: dict[str, asyncio.Lock] = {}
        self._host_last_request: dict[str, float] = {}
        self._custom_transport = transport

    async def get(
        self,
        url: str,
        *,
        params: Mapping[str, str | int] | None = None,
        headers: Mapping[str, str] | None = None,
        auth: tuple[str, str] | None = None,
        proxy: ProxyEndpoint | None = None,
        cancel_event: asyncio.Event | None = None,
        min_interval_override: float | None = None,
        timeout_override: float | None = None,
        max_retries_override: int | None = None,
        rate_limiter: SlidingWindowRateLimiter | None = None,
        rate_limit_key: str | None = None,
        circuit_breaker: CircuitBreaker | None = None,
        circuit_breaker_key: str | None = None,
        allowed_status_codes: tuple[int, ...] = (),
    ) -> HttpFetchResponse:
        """Perform a bounded, rate-limited GET request with explicit status validation."""
        request_headers = {"User-Agent": self.user_agent, "Accept": "application/json, text/html"}
        if headers:
            request_headers.update(headers)

        effective_timeout = (
            timeout_override if timeout_override is not None else self.timeout_seconds
        )
        timeout = httpx.Timeout(
            connect=min(10.0, effective_timeout),
            read=effective_timeout,
            write=min(10.0, effective_timeout),
            pool=5.0,
        )
        limits = httpx.Limits(max_connections=20, max_keepalive_connections=10)
        proxy_url = proxy.authenticated_url if proxy is not None else None
        host = urlparse(url).netloc.lower()
        breaker_key = circuit_breaker_key or host
        effective_retries = (
            max(0, max_retries_override) if max_retries_override is not None else self.max_retries
        )
        interval = (
            min_interval_override
            if min_interval_override is not None
            else self.min_request_interval_seconds
        )

        last_exc: Exception | None = None
        for attempt in range(effective_retries + 1):
            self._ensure_not_cancelled(cancel_event, url)
            if circuit_breaker is not None:
                try:
                    circuit_breaker.ensure_closed(breaker_key, target_url=url)
                except RateLimitCircuitOpenError as exc:
                    raise HttpCollectionError(
                        exc.message,
                        code=exc.code,
                        status_code=503,
                        target_url=url,
                        retryable=True,
                    ) from exc

            if rate_limiter is not None and rate_limit_key:
                try:
                    await rate_limiter.acquire(rate_limit_key, cancel_event=cancel_event)
                except asyncio.CancelledError as exc:
                    raise CollectionCancelledError(target_url=url) from exc
            else:
                await self._wait_for_host_slot(host, interval, cancel_event)

            try:
                async with (
                    self._semaphore,
                    httpx.AsyncClient(
                        timeout=timeout,
                        limits=limits,
                        follow_redirects=True,
                        auth=auth,
                        proxy=proxy_url if self._custom_transport is None else None,
                        transport=self._custom_transport,
                    ) as client,
                ):
                    response = await client.get(url, params=params, headers=request_headers)

                if response.status_code == 407:
                    raise HttpCollectionError(
                        "Proxy authentication failed (HTTP 407)",
                        code="PROXY_AUTH_FAILED",
                        status_code=502,
                        target_url=str(response.url),
                        retryable=False,
                    )

                if response.status_code in _RETRYABLE_STATUS_CODES:
                    if circuit_breaker is not None:
                        circuit_breaker.record_failure(breaker_key)
                    if attempt < effective_retries:
                        delay = self._compute_backoff(attempt, response.headers.get("Retry-After"))
                        logger.warning(
                            "Transient HTTP %s for host=%s attempt=%s/%s; retrying in %.2fs",
                            response.status_code,
                            host,
                            attempt + 1,
                            effective_retries + 1,
                            delay,
                        )
                        await self._cancellable_sleep(delay, cancel_event, url)
                        continue

                if response.status_code >= 400 and response.status_code not in allowed_status_codes:
                    raise HttpCollectionError(
                        f"Source returned HTTP {response.status_code}",
                        code=f"SOURCE_HTTP_{response.status_code}",
                        status_code=502,
                        target_url=str(response.url),
                        retryable=response.status_code in _RETRYABLE_STATUS_CODES,
                    )

                if circuit_breaker is not None:
                    circuit_breaker.record_success(breaker_key)

                content_type = response.headers.get("content-type", "application/octet-stream")
                logger.info(
                    "HTTP fetch succeeded host=%s status=%s bytes=%s proxied=%s",
                    host,
                    response.status_code,
                    len(response.content),
                    proxy is not None,
                )
                return HttpFetchResponse(
                    url=str(response.url),
                    status_code=response.status_code,
                    content=response.content,
                    content_type=content_type,
                    headers={k.lower(): v for k, v in response.headers.items()},
                    fetched_at=datetime.now(UTC),
                )
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_exc = exc
                if circuit_breaker is not None:
                    circuit_breaker.record_failure(breaker_key)
                if attempt < effective_retries:
                    delay = self._compute_backoff(attempt)
                    logger.warning(
                        "HTTP transport error host=%s err=%s attempt=%s/%s; retrying in %.2fs",
                        host,
                        type(exc).__name__,
                        attempt + 1,
                        effective_retries + 1,
                        delay,
                    )
                    await self._cancellable_sleep(delay, cancel_event, url)
                    continue
                is_timeout = isinstance(exc, httpx.TimeoutException)
                raise HttpCollectionError(
                    f"HTTP {'timeout' if is_timeout else 'transport'} error after "
                    f"{attempt + 1} attempts: {type(exc).__name__}",
                    code="HTTP_TIMEOUT" if is_timeout else "HTTP_TRANSPORT_ERROR",
                    status_code=504 if is_timeout else 502,
                    target_url=url,
                    retryable=True,
                ) from exc

        raise HttpCollectionError(
            f"HTTP collection failed for {url}: {last_exc}",
            code="HTTP_COLLECTION_FAILED",
            status_code=502,
            target_url=url,
            retryable=True,
        )

    async def _wait_for_host_slot(
        self,
        host: str,
        interval: float,
        cancel_event: asyncio.Event | None,
    ) -> None:
        if interval <= 0:
            return
        lock = self._host_locks.setdefault(host, asyncio.Lock())
        async with lock:
            last = self._host_last_request.get(host)
            now = time.monotonic()
            if last is not None:
                elapsed = now - last
                if elapsed < interval:
                    await self._cancellable_sleep(interval - elapsed, cancel_event, host)
            self._host_last_request[host] = time.monotonic()

    @staticmethod
    def _compute_backoff(attempt: int, retry_after_header: str | None = None) -> float:
        return compute_exponential_backoff_with_jitter(
            attempt,
            retry_after_header=retry_after_header,
            base_seconds=0.5,
            max_seconds=30.0,
            jitter=True,
        )

    @staticmethod
    def _ensure_not_cancelled(cancel_event: asyncio.Event | None, target: str) -> None:
        if cancel_event is not None and cancel_event.is_set():
            raise CollectionCancelledError(target_url=target)

    async def _cancellable_sleep(
        self,
        seconds: float,
        cancel_event: asyncio.Event | None,
        target: str,
    ) -> None:
        if cancel_event is None:
            await asyncio.sleep(seconds)
            return
        try:
            await asyncio.wait_for(cancel_event.wait(), timeout=seconds)
        except TimeoutError:
            return
        raise CollectionCancelledError(target_url=target)
