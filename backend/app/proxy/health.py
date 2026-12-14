"""Proxy health verification service against authorized check targets."""

import logging
import time
from datetime import UTC, datetime
from typing import Any

import httpx

from app.proxy.exceptions import (
    ProxyAuthenticationError,
    ProxyConfigurationError,
    ProxyCountryUnsupportedError,
)
from app.proxy.manager import ProxyManager

logger = logging.getLogger(__name__)


class ProxyHealthService:
    """Runs bounded proxy connectivity probes without exposing credentials."""

    def __init__(self, proxy_manager: ProxyManager) -> None:
        self.proxy_manager = proxy_manager

    async def check_health(
        self,
        *,
        country_code: str | None = None,
        run_live_probe: bool = False,
    ) -> dict[str, Any]:
        """Return proxy configuration status and optional live gateway probe result."""
        status_payload = self.proxy_manager.get_public_status()
        checked_at = datetime.now(UTC).isoformat()

        if not self.proxy_manager.is_configured:
            return {
                **status_payload,
                "health_status": "unconfigured",
                "probe_executed": False,
                "checked_at": checked_at,
                "probe_result": None,
            }

        if not run_live_probe:
            return {
                **status_payload,
                "health_status": "configured",
                "probe_executed": False,
                "checked_at": checked_at,
                "probe_result": None,
            }

        target_country = country_code or (
            self.proxy_manager.config.allowed_countries[0]
            if self.proxy_manager.config.allowed_countries
            else None
        )
        probe_result = await self._probe_gateway(country_code=target_country)
        return {
            **status_payload,
            "health_status": "healthy" if probe_result["reachable"] else "unhealthy",
            "probe_executed": True,
            "checked_at": checked_at,
            "probe_result": probe_result,
        }

    async def _probe_gateway(self, *, country_code: str | None) -> dict[str, Any]:
        """Send a bounded GET request through the proxy to the configured healthcheck URL."""
        start = time.perf_counter()
        try:
            endpoint = await self.proxy_manager.get_proxy(country_code=country_code)
        except (ProxyConfigurationError, ProxyCountryUnsupportedError) as exc:
            return {
                "reachable": False,
                "country_code": country_code,
                "latency_ms": None,
                "status_code": None,
                "error": exc.message,
            }

        timeout = httpx.Timeout(self.proxy_manager.config.timeout_seconds)
        transport = httpx.AsyncHTTPTransport(
            retries=self.proxy_manager.config.max_retries,
            proxy=endpoint.authenticated_url,
        )

        try:
            async with (
                self.proxy_manager.acquire_slot(),
                httpx.AsyncClient(
                    transport=transport,
                    timeout=timeout,
                    follow_redirects=True,
                ) as client,
            ):
                response = await client.get(self.proxy_manager.config.healthcheck_url)

            latency_ms = round((time.perf_counter() - start) * 1000, 2)
            if response.status_code == 407:
                self.proxy_manager.record_failure("Proxy returned HTTP 407 authentication failure")
                raise ProxyAuthenticationError()

            if response.status_code >= 400:
                message = f"Proxy probe received HTTP {response.status_code}"
                self.proxy_manager.record_failure(message)
                return {
                    "reachable": False,
                    "country_code": country_code,
                    "latency_ms": latency_ms,
                    "status_code": response.status_code,
                    "error": message,
                }

            self.proxy_manager.record_success()
            return {
                "reachable": True,
                "country_code": country_code,
                "latency_ms": latency_ms,
                "status_code": response.status_code,
                "error": None,
            }
        except ProxyAuthenticationError as exc:
            return {
                "reachable": False,
                "country_code": country_code,
                "latency_ms": round((time.perf_counter() - start) * 1000, 2),
                "status_code": 407,
                "error": exc.message,
            }
        except httpx.TimeoutException as exc:
            latency_ms = round((time.perf_counter() - start) * 1000, 2)
            reason = f"Proxy probe timed out after {self.proxy_manager.config.timeout_seconds}s"
            self.proxy_manager.record_failure(reason)
            logger.warning(
                "Proxy probe timed out for country=%s: %s", country_code, type(exc).__name__
            )
            return {
                "reachable": False,
                "country_code": country_code,
                "latency_ms": latency_ms,
                "status_code": 504,
                "error": reason,
            }
        except (httpx.HTTPError, OSError) as exc:
            latency_ms = round((time.perf_counter() - start) * 1000, 2)
            reason = f"Proxy transport failure: {type(exc).__name__}"
            self.proxy_manager.record_failure(reason)
            logger.warning("Proxy probe failed for country=%s: %s", country_code, reason)
            return {
                "reachable": False,
                "country_code": country_code,
                "latency_ms": latency_ms,
                "status_code": None,
                "error": reason,
            }
