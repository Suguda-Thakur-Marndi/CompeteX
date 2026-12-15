"""Scheduling bounds, frequency helpers, and deterministic severity utilities."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.core.exceptions import AppError

FREQUENCY_TIMEDELTA: dict[str, timedelta | None] = {
    "hourly": timedelta(hours=1),
    "every_6h": timedelta(hours=6),
    "every_12h": timedelta(hours=12),
    "daily": timedelta(days=1),
    "weekly": timedelta(weeks=1),
    "manual": None,
}

SEVERITY_RANK: dict[str, int] = {
    "informational": 0,
    "low": 1,
    "medium": 2,
    "high": 3,
    "critical": 4,
}


def normalize_frequency(frequency: str) -> str:
    """Validate and normalize a monitoring cadence key."""
    freq = frequency.strip().lower()
    if freq not in FREQUENCY_TIMEDELTA:
        supported = ", ".join(FREQUENCY_TIMEDELTA.keys())
        raise AppError(
            f"Unsupported monitoring frequency '{frequency}'. Supported: {supported}",
            code="INVALID_FREQUENCY",
            status_code=422,
        )
    return freq


def compute_next_run_at(
    frequency: str,
    *,
    now: datetime | None = None,
    min_interval_minutes: int = 60,
) -> datetime | None:
    """Return the next UTC run timestamp bounded by configured minimum interval."""
    norm = normalize_frequency(frequency)
    delta = FREQUENCY_TIMEDELTA[norm]
    if delta is None:
        return None
    min_delta = timedelta(minutes=max(1, min_interval_minutes))
    effective_delta = max(delta, min_delta)
    ref = now or datetime.now(UTC)
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=UTC)
    return ref.astimezone(UTC) + effective_delta
