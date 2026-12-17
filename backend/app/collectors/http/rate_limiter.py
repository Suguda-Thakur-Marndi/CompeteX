"""Centralized rate limiting, jittered exponential backoff, and circuit breaking."""

from __future__ import annotations

import asyncio
import random
import time
from collections import deque
from email.utils import parsedate_to_datetime
from enum import StrEnum

from app.core.exceptions import AppError


class RateLimitCircuitOpenError(AppError):
    """Raised when an upstream host circuit breaker is open after repeated transient failures."""

    def __init__(self, target_url: str, *, host: str, retry_after_seconds: float) -> None:
        super().__init__(
            (
                f"Upstream circuit breaker is open for host '{host}' "
                f"(retry after {retry_after_seconds:.1f}s)"
            ),
            code="CIRCUIT_OPEN",
            status_code=503,
            details={
                "target_url": target_url,
                "host": host,
                "retry_after_seconds": round(retry_after_seconds, 2),
                "retryable": True,
            },
        )
        self.target_url = target_url
        self.retryable = True


def compute_exponential_backoff_with_jitter(
    attempt: int,
    *,
    retry_after_header: str | None = None,
    base_seconds: float = 1.0,
    max_seconds: float = 30.0,
    jitter: bool = True,
) -> float:
    """Compute bounded retry delay honoring Retry-After or exponential backoff with equal jitter."""
    if retry_after_header:
        raw = retry_after_header.strip()
        try:
            parsed = float(raw)
            if 0 < parsed <= max_seconds:
                return parsed
            if parsed > max_seconds:
                return max_seconds
        except ValueError:
            try:
                retry_dt = parsedate_to_datetime(raw)
                delta = retry_dt.timestamp() - time.time()
                if 0 < delta <= max_seconds:
                    return delta
                if delta > max_seconds:
                    return max_seconds
            except (TypeError, ValueError, OverflowError):
                pass

    cap = min(max_seconds, base_seconds * (2**attempt))
    if not jitter:
        return cap
    # Equal jitter ensures non-zero backoff floor while spreading concurrent retry spikes.
    return round(random.uniform(cap * 0.5, cap), 3)


class SlidingWindowRateLimiter:
    """Async FIFO-queued sliding-window rate limiter enforcing requests-per-window caps."""

    def __init__(self, *, max_requests: int, window_seconds: float = 60.0) -> None:
        if max_requests <= 0:
            raise ValueError("max_requests must be positive")
        if window_seconds <= 0:
            raise ValueError("window_seconds must be positive")
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._queue_lock = asyncio.Lock()
        self._timestamps: dict[str, deque[float]] = {}

    async def acquire(
        self,
        bucket_key: str,
        *,
        cancel_event: asyncio.Event | None = None,
    ) -> float:
        """Queue behind active callers and wait until a slot is available within the window."""
        total_wait = 0.0
        async with self._queue_lock:
            history = self._timestamps.setdefault(bucket_key, deque())
            while True:
                if cancel_event is not None and cancel_event.is_set():
                    raise asyncio.CancelledError(f"Cancelled waiting for rate limit '{bucket_key}'")

                now = time.monotonic()
                cutoff = now - self.window_seconds
                while history and history[0] <= cutoff:
                    history.popleft()

                if len(history) < self.max_requests:
                    history.append(now)
                    return total_wait

                wait_for = max(0.001, (history[0] + self.window_seconds) - now)
                total_wait += wait_for
                if cancel_event is None:
                    await asyncio.sleep(wait_for)
                else:
                    try:
                        await asyncio.wait_for(cancel_event.wait(), timeout=wait_for)
                        raise asyncio.CancelledError(
                            f"Cancelled during rate limit sleep '{bucket_key}'"
                        )
                    except TimeoutError:
                        pass

    def remaining_in_window(self, bucket_key: str) -> int:
        """Return currently available capacity in the sliding window without mutating state."""
        history = self._timestamps.get(bucket_key)
        if not history:
            return self.max_requests
        cutoff = time.monotonic() - self.window_seconds
        active = sum(1 for ts in history if ts > cutoff)
        return max(0, self.max_requests - active)


class CircuitState(StrEnum):
    """States supported by CircuitBreaker."""

    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


class CircuitBreaker:
    """Host/endpoint circuit breaker preventing retry storms during upstream outages/throttling."""

    def __init__(
        self,
        *,
        failure_threshold: int = 5,
        recovery_timeout_seconds: float = 60.0,
    ) -> None:
        if failure_threshold <= 0:
            raise ValueError("failure_threshold must be positive")
        if recovery_timeout_seconds <= 0:
            raise ValueError("recovery_timeout_seconds must be positive")
        self.failure_threshold = failure_threshold
        self.recovery_timeout_seconds = recovery_timeout_seconds
        self._failures: dict[str, int] = {}
        self._opened_at: dict[str, float] = {}
        self._state: dict[str, CircuitState] = {}

    def state(self, key: str) -> CircuitState:
        """Return current circuit state, advancing expired OPEN circuits to HALF_OPEN."""
        current = self._state.get(key, CircuitState.CLOSED)
        if current == CircuitState.OPEN:
            opened_at = self._opened_at.get(key, 0.0)
            elapsed = time.monotonic() - opened_at
            if elapsed >= self.recovery_timeout_seconds:
                self._state[key] = CircuitState.HALF_OPEN
                return CircuitState.HALF_OPEN
        return current

    def ensure_closed(self, key: str, *, target_url: str) -> None:
        """Raise RateLimitCircuitOpenError when the circuit is actively OPEN."""
        current = self.state(key)
        if current == CircuitState.OPEN:
            opened_at = self._opened_at.get(key, time.monotonic())
            remaining = max(0.0, self.recovery_timeout_seconds - (time.monotonic() - opened_at))
            raise RateLimitCircuitOpenError(target_url, host=key, retry_after_seconds=remaining)

    def record_success(self, key: str) -> None:
        """Reset failure counters and close the circuit after a healthy response."""
        self._failures[key] = 0
        self._opened_at.pop(key, None)
        self._state[key] = CircuitState.CLOSED

    def record_failure(self, key: str) -> CircuitState:
        """Record a transient/throttle failure (429/503/timeout) and open at threshold."""
        current = self.state(key)
        if current == CircuitState.HALF_OPEN:
            self._failures[key] = self.failure_threshold
            self._opened_at[key] = time.monotonic()
            self._state[key] = CircuitState.OPEN
            return CircuitState.OPEN

        failures = self._failures.get(key, 0) + 1
        self._failures[key] = failures
        if failures >= self.failure_threshold:
            self._opened_at[key] = time.monotonic()
            self._state[key] = CircuitState.OPEN
            return CircuitState.OPEN
        self._state[key] = CircuitState.CLOSED
        return CircuitState.CLOSED
