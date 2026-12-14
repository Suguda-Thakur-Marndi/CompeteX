"""DataImpulse proxy provider implementing verified gateway formatting."""

import hashlib
import re

from app.proxy.config import ProxyConfiguration, ProxyEndpoint
from app.proxy.exceptions import ProxyConfigurationError, ProxyCountryUnsupportedError

_SESSION_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


class DataImpulseProxyProvider:
    """Builds DataImpulse HTTP/HTTPS proxy endpoints with country and session targeting."""

    provider_name = "dataimpulse"

    def __init__(self, config: ProxyConfiguration) -> None:
        self.config = config

    def build_username(
        self,
        *,
        country_code: str | None = None,
        session_id: str | None = None,
        sticky: bool = False,
        sticky_ttl_minutes: int | None = None,
    ) -> str:
        """Format DataImpulse inline parameter username (`login__cr.us;sessid.abc`)."""
        self.config.validate_for_use()
        base_username = self.config.username or ""
        params: list[str] = []

        if country_code:
            normalized_country = country_code.strip().upper()
            if (
                self.config.allowed_countries
                and normalized_country not in self.config.allowed_countries
            ):
                raise ProxyCountryUnsupportedError(normalized_country)
            params.append(f"cr.{normalized_country.lower()}")

        if session_id:
            cleaned_session = session_id.strip()
            if not _SESSION_ID_RE.match(cleaned_session):
                raise ProxyConfigurationError(
                    "Session ID must be 1-64 alphanumeric, underscore, or hyphen characters"
                )
            if not sticky:
                params.append(f"sessid.{cleaned_session}")

        if sticky:
            ttl = (
                sticky_ttl_minutes
                if sticky_ttl_minutes is not None
                else self.config.sticky_ttl_minutes
            )
            if not 1 <= ttl <= 120:
                raise ProxyConfigurationError(
                    "DataImpulse sticky session TTL must be between 1 and 120 minutes"
                )
            params.append(f"sessttl.{ttl}")

        if not params:
            return base_username
        return f"{base_username}__{';'.join(params)}"

    def resolve_port(self, *, session_id: str | None = None, sticky: bool = False) -> int:
        """Select rotating HTTP/HTTPS port (823) or deterministic sticky port (10000-20000)."""
        if not sticky:
            return self.config.rotating_port

        start = self.config.sticky_port_start
        end = self.config.sticky_port_end
        if not session_id:
            return start

        span = (end - start) + 1
        digest = hashlib.sha256(session_id.encode("utf-8")).digest()
        offset = int.from_bytes(digest[:4], "big") % span
        return start + offset

    def get_endpoint(
        self,
        *,
        country_code: str | None = None,
        session_id: str | None = None,
        sticky: bool = False,
        sticky_ttl_minutes: int | None = None,
    ) -> ProxyEndpoint:
        """Return a configured DataImpulse proxy endpoint without leaking secrets."""
        self.config.validate_for_use()
        normalized_country = country_code.strip().upper() if country_code else None
        username = self.build_username(
            country_code=normalized_country,
            session_id=session_id,
            sticky=sticky,
            sticky_ttl_minutes=sticky_ttl_minutes,
        )
        port = self.resolve_port(session_id=session_id, sticky=sticky)
        return ProxyEndpoint(
            provider=self.provider_name,
            protocol=self.config.protocol,
            host=self.config.host,
            port=port,
            username=username,
            password=self.config.password or "",
            country_code=normalized_country,
            session_id=session_id,
            sticky=sticky,
            sticky_ttl_minutes=(
                sticky_ttl_minutes or self.config.sticky_ttl_minutes if sticky else None
            ),
        )
