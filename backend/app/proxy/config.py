"""Proxy configuration models and credential-safe endpoint representations."""

from dataclasses import dataclass, field
from typing import Literal
from urllib.parse import quote

from app.core.config import Settings
from app.proxy.exceptions import ProxyConfigurationError


@dataclass(frozen=True, slots=True)
class ProxyConfiguration:
    """Validated runtime configuration for DataImpulse proxy routing."""

    enabled: bool
    host: str
    rotating_port: int
    sticky_port_start: int
    sticky_port_end: int
    sticky_ttl_minutes: int
    protocol: Literal["http", "https"]
    username: str | None
    password: str | None = field(repr=False)
    allowed_countries: tuple[str, ...]
    timeout_seconds: float
    max_retries: int
    max_concurrency: int
    healthcheck_url: str
    reseller_api_url: str

    @classmethod
    def from_settings(cls, settings: Settings) -> "ProxyConfiguration":
        """Build proxy configuration from environment-backed Settings."""
        return cls(
            enabled=settings.dataimpulse_enabled,
            host=settings.dataimpulse_host.strip(),
            rotating_port=settings.dataimpulse_port,
            sticky_port_start=settings.dataimpulse_sticky_port_start,
            sticky_port_end=settings.dataimpulse_sticky_port_end,
            sticky_ttl_minutes=settings.dataimpulse_sticky_ttl_minutes,
            protocol=settings.dataimpulse_protocol,
            username=settings.dataimpulse_username.strip()
            if settings.dataimpulse_username
            else None,
            password=settings.dataimpulse_password.strip()
            if settings.dataimpulse_password
            else None,
            allowed_countries=tuple(settings.dataimpulse_countries_list),
            timeout_seconds=settings.proxy_timeout_seconds,
            max_retries=settings.proxy_max_retries,
            max_concurrency=settings.proxy_max_concurrency,
            healthcheck_url=settings.proxy_healthcheck_url,
            reseller_api_url=settings.dataimpulse_reseller_api_url.rstrip("/"),
        )

    @property
    def is_configured(self) -> bool:
        """Return True when proxy usage is enabled and credentials are present."""
        return bool(
            self.enabled
            and self.host
            and self.username
            and self.password
            and self.rotating_port > 0
        )

    def validate_for_use(self) -> None:
        """Ensure configuration is active and complete before allocating proxies."""
        if not self.enabled:
            raise ProxyConfigurationError("DataImpulse proxy integration is disabled")
        if not self.host:
            raise ProxyConfigurationError("DataImpulse gateway host is missing")
        if not self.username or not self.password:
            raise ProxyConfigurationError("DataImpulse proxy credentials are not configured")
        if self.sticky_port_start > self.sticky_port_end:
            raise ProxyConfigurationError("Invalid DataImpulse sticky port range")


@dataclass(frozen=True, slots=True)
class ProxyEndpoint:
    """Resolved proxy connection details for a country/session profile."""

    provider: str
    protocol: Literal["http", "https"]
    host: str
    port: int
    username: str = field(repr=False)
    password: str = field(repr=False)
    country_code: str | None = None
    session_id: str | None = None
    sticky: bool = False
    sticky_ttl_minutes: int | None = None

    @property
    def server_url(self) -> str:
        """Return the unauthenticated proxy server URL (safe for display/logs)."""
        return f"{self.protocol}://{self.host}:{self.port}"

    @property
    def authenticated_url(self) -> str:
        """Return the full authenticated proxy URL for internal HTTP clients."""
        encoded_user = quote(self.username, safe="._;-")
        encoded_pass = quote(self.password, safe="")
        return f"{self.protocol}://{encoded_user}:{encoded_pass}@{self.host}:{self.port}"

    def to_playwright_proxy(self) -> dict[str, str]:
        """Return Playwright BrowserContext proxy dictionary."""
        return {
            "server": self.server_url,
            "username": self.username,
            "password": self.password,
        }

    def to_sanitized_dict(self) -> dict[str, object]:
        """Return credential-free metadata safe for logs and API responses."""
        return {
            "provider": self.provider,
            "protocol": self.protocol,
            "gateway": f"{self.host}:{self.port}",
            "country_code": self.country_code,
            "sticky": self.sticky,
            "sticky_ttl_minutes": self.sticky_ttl_minutes,
            "session_scoped": bool(self.session_id),
        }
