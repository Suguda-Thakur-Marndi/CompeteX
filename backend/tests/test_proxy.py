"""Tests for DataImpulse configuration, country routing, proxy manager, and health checks."""

from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from app.core.config import Settings
from app.proxy.config import ProxyConfiguration
from app.proxy.dataimpulse import DataImpulseProxyProvider
from app.proxy.exceptions import ProxyConfigurationError, ProxyCountryUnsupportedError
from app.proxy.health import ProxyHealthService
from app.proxy.manager import ProxyManager


def _make_settings(**overrides) -> Settings:
    base = {
        "jwt_secret_key": "test-jwt-secret-key-at-least-32-chars",
        "database_url": "postgresql+asyncpg://user:pass@localhost:5432/competex",
        "redis_url": "redis://localhost:6379/0",
        "dataimpulse_enabled": True,
        "dataimpulse_host": "gw.dataimpulse.com",
        "dataimpulse_port": 823,
        "dataimpulse_sticky_port_start": 10000,
        "dataimpulse_sticky_port_end": 20000,
        "dataimpulse_sticky_ttl_minutes": 30,
        "dataimpulse_protocol": "http",
        "dataimpulse_username": "acct_user",
        "dataimpulse_password": "super-secret-proxy-password",
        "dataimpulse_allowed_countries": "IN,US,GB,DE",
    }
    base.update(overrides)
    return Settings(**base)


def test_dataimpulse_country_and_session_username_formatting() -> None:
    config = ProxyConfiguration.from_settings(_make_settings())
    provider = DataImpulseProxyProvider(config)

    rotating_us = provider.get_endpoint(country_code="US", session_id="job_123")
    assert rotating_us.port == 823
    assert rotating_us.username == "acct_user__cr.us;sessid.job_123"
    assert rotating_us.authenticated_url == (
        "http://acct_user__cr.us;sessid.job_123:super-secret-proxy-password@gw.dataimpulse.com:823"
    )

    sticky_de = provider.get_endpoint(
        country_code="DE",
        session_id="job_sticky_1",
        sticky=True,
        sticky_ttl_minutes=45,
    )
    assert 10000 <= sticky_de.port <= 20000
    assert sticky_de.username == "acct_user__cr.de;sessttl.45"
    assert (
        sticky_de.to_playwright_proxy()["server"] == f"http://gw.dataimpulse.com:{sticky_de.port}"
    )


def test_dataimpulse_rejects_unsupported_country_and_invalid_config() -> None:
    config = ProxyConfiguration.from_settings(_make_settings())
    provider = DataImpulseProxyProvider(config)

    with pytest.raises(ProxyCountryUnsupportedError):
        provider.get_endpoint(country_code="FR")

    disabled_config = ProxyConfiguration.from_settings(_make_settings(dataimpulse_enabled=False))
    with pytest.raises(ProxyConfigurationError):
        DataImpulseProxyProvider(disabled_config).get_endpoint(country_code="US")


@pytest.mark.asyncio
async def test_proxy_manager_get_proxy_and_credential_redaction() -> None:
    manager = ProxyManager(_make_settings())
    endpoint = await manager.get_proxy(country_code="IN")
    assert endpoint.country_code == "IN"
    assert endpoint.username == "acct_user__cr.in"

    sanitized_endpoint = endpoint.to_sanitized_dict()
    public_status = manager.get_public_status()
    serialized = f"{sanitized_endpoint} {public_status}"
    assert "super-secret-proxy-password" not in serialized
    assert "acct_user" not in serialized
    assert public_status["allowed_countries"] == ["IN", "US", "GB", "DE"]


@pytest.mark.asyncio
async def test_proxy_health_service_handles_unconfigured_success_and_failures() -> None:
    unconfigured = ProxyManager(
        _make_settings(dataimpulse_enabled=False, dataimpulse_password=None)
    )
    unconfigured_result = await ProxyHealthService(unconfigured).check_health(run_live_probe=True)
    assert unconfigured_result["health_status"] == "unconfigured"
    assert unconfigured_result["probe_executed"] is False

    configured = ProxyManager(_make_settings())
    service = ProxyHealthService(configured)

    ok_response = MagicMock(status_code=200)
    with patch("app.proxy.health.httpx.AsyncClient") as client_cls:
        client_instance = AsyncMock()
        client_instance.get.return_value = ok_response
        client_cls.return_value.__aenter__.return_value = client_instance
        healthy = await service.check_health(country_code="GB", run_live_probe=True)

    assert healthy["health_status"] == "healthy"
    assert healthy["probe_result"]["reachable"] is True
    assert healthy["probe_result"]["country_code"] == "GB"

    auth_fail_response = MagicMock(status_code=407)
    with patch("app.proxy.health.httpx.AsyncClient") as client_cls:
        client_instance = AsyncMock()
        client_instance.get.return_value = auth_fail_response
        client_cls.return_value.__aenter__.return_value = client_instance
        auth_failed = await service.check_health(country_code="US", run_live_probe=True)

    assert auth_failed["health_status"] == "unhealthy"
    assert auth_failed["probe_result"]["status_code"] == 407

    with patch("app.proxy.health.httpx.AsyncClient") as client_cls:
        client_instance = AsyncMock()
        client_instance.get.side_effect = httpx.ConnectTimeout("timed out")
        client_cls.return_value.__aenter__.return_value = client_instance
        timed_out = await service.check_health(country_code="US", run_live_probe=True)

    assert timed_out["health_status"] == "unhealthy"
    assert timed_out["probe_result"]["status_code"] == 504
