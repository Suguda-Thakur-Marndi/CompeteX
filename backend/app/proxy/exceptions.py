"""Exceptions raised by proxy configuration, routing, and health subsystems."""

from app.core.exceptions import AppError, ServiceUnavailableError


class ProxyError(AppError):
    """Base error for proxy subsystem failures."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "PROXY_ERROR",
        status_code: int = 502,
    ) -> None:
        super().__init__(message, code=code, status_code=status_code)


class ProxyConfigurationError(ProxyError):
    """Raised when proxy configuration or credentials are incomplete or invalid."""

    def __init__(self, message: str = "Proxy is not properly configured") -> None:
        super().__init__(message, code="PROXY_CONFIGURATION_ERROR", status_code=400)


class ProxyCountryUnsupportedError(ProxyError):
    """Raised when a requested country profile is not enabled for the proxy provider."""

    def __init__(self, country_code: str) -> None:
        super().__init__(
            f"Proxy country profile '{country_code}' is not enabled",
            code="PROXY_COUNTRY_UNSUPPORTED",
            status_code=400,
        )


class ProxyUnavailableError(ServiceUnavailableError):
    """Raised when proxy gateway checks or requests fail after retries."""

    def __init__(self, message: str = "Proxy gateway unavailable") -> None:
        super().__init__(message)


class ProxyAuthenticationError(ProxyError):
    """Raised when the proxy gateway rejects account credentials (HTTP 407)."""

    def __init__(self, message: str = "Proxy gateway rejected account credentials") -> None:
        super().__init__(message, code="PROXY_AUTHENTICATION_ERROR", status_code=502)


class ProxyTimeoutError(ProxyError):
    """Raised when a proxy connection or tunnel times out."""

    def __init__(self, message: str = "Proxy connection timed out") -> None:
        super().__init__(message, code="PROXY_TIMEOUT", status_code=504)
