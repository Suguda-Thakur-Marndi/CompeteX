"""Proxy manager coordinating concurrency limits, health stats, and failure tracking."""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime

from app.core.config import Settings, get_settings
from app.proxy.config import ProxyConfiguration, ProxyEndpoint
from app.proxy.dataimpulse import DataImpulseProxyProvider

logger = logging.getLogger(__name__)


@dataclass
class ProxyUsageStats:
    """In-memory counters for proxy usage and failure diagnostics."""

    requests_total: int = 0
    requests_succeeded: int = 0
    requests_failed: int = 0
    last_error: str | None = None
    last_checked_at: datetime | None = None


class ProxyManager:
    """Single entry point for resolving and tracking proxy connections."""

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()
        self.config = ProxyConfiguration.from_settings(self._settings)
        self.provider = DataImpulseProxyProvider(self.config)
        self._semaphore = asyncio.Semaphore(self.config.max_concurrency)
        self.stats = ProxyUsageStats()

    @property
    def is_configured(self) -> bool:
        return self.config.is_configured

    async def get_proxy(
        self,
        *,
        country_code: str | None = None,
        session_id: str | None = None,
        sticky: bool = False,
        sticky_ttl_minutes: int | None = None,
    ) -> ProxyEndpoint:
        """Resolve a DataImpulse proxy endpoint for a given country/session."""
        endpoint = self.provider.get_endpoint(
            country_code=country_code,
            session_id=session_id,
            sticky=sticky,
            sticky_ttl_minutes=sticky_ttl_minutes,
        )
        logger.info(
            "Allocated proxy endpoint provider=%s gateway=%s country=%s sticky=%s",
            endpoint.provider,
            f"{endpoint.host}:{endpoint.port}",
            endpoint.country_code or "ANY",
            endpoint.sticky,
        )
        return endpoint

    @asynccontextmanager
    async def acquire_slot(self) -> AsyncIterator[None]:
        """Enforce global proxy concurrency bounds across collectors."""
        async with self._semaphore:
            yield

    def record_success(self) -> None:
        self.stats.requests_total += 1
        self.stats.requests_succeeded += 1
        self.stats.last_checked_at = datetime.now(UTC)

    def record_failure(self, reason: str) -> None:
        self.stats.requests_total += 1
        self.stats.requests_failed += 1
        self.stats.last_error = reason[:300]
        self.stats.last_checked_at = datetime.now(UTC)

    def get_public_status(self) -> dict[str, object]:
        """Return sanitized proxy configuration status with zero credentials."""
        return {
            "provider": self.provider.provider_name,
            "enabled": self.config.enabled,
            "configured": self.config.is_configured,
            "protocol": self.config.protocol,
            "gateway_host": self.config.host,
            "rotating_port": self.config.rotating_port,
            "sticky_port_range": [
                self.config.sticky_port_start,
                self.config.sticky_port_end,
            ],
            "allowed_countries": list(self.config.allowed_countries),
            "timeout_seconds": self.config.timeout_seconds,
            "max_retries": self.config.max_retries,
            "max_concurrency": self.config.max_concurrency,
            "usage": {
                "requests_total": self.stats.requests_total,
                "requests_succeeded": self.stats.requests_succeeded,
                "requests_failed": self.stats.requests_failed,
                "last_error": self.stats.last_error,
                "last_checked_at": (
                    self.stats.last_checked_at.isoformat() if self.stats.last_checked_at else None
                ),
            },
        }
