"""Abstract base contract for permitted product and price data source connectors."""

import asyncio
from abc import ABC, abstractmethod
from typing import Any

from app.collectors.base import (
    CollectionMethod,
    CollectionRequest,
    ExtractedPriceCandidate,
    ExtractedProductCandidate,
    SourceCollectionResult,
)
from app.collectors.browser.playwright_client import PlaywrightCollectionClient
from app.collectors.http.client import AsyncHttpCollectionClient
from app.core.exceptions import AppError
from app.proxy.config import ProxyEndpoint


class SourceConfigurationError(AppError):
    """Raised when a collection request violates a source's permissions or constraints."""

    def __init__(self, message: str) -> None:
        super().__init__(message, code="SOURCE_CONFIGURATION_ERROR", status_code=400)


class BaseSource(ABC):
    """Interface implemented by all CompeteX AI data acquisition connectors."""

    source_key: str
    source_name: str
    source_type: str
    base_url: str
    supported_markets: tuple[str, ...]
    supported_methods: tuple[CollectionMethod, ...]
    requires_proxy: bool = False
    permissions_notes: str = ""
    config_metadata: dict[str, Any] = {}

    @abstractmethod
    def validate_configuration(self, request: CollectionRequest) -> None:
        """Verify market support, transport method, and query/URL prerequisites."""

    @abstractmethod
    async def discover_products(
        self,
        request: CollectionRequest,
        *,
        http_client: AsyncHttpCollectionClient,
        browser_client: PlaywrightCollectionClient | None = None,
        proxy: ProxyEndpoint | None = None,
        cancel_event: asyncio.Event | None = None,
    ) -> tuple[list[dict[str, Any]], list[Any]]:
        """Discover candidate product payloads alongside raw evidence snapshots."""

    @abstractmethod
    async def extract_product(
        self,
        raw_item: dict[str, Any],
        request: CollectionRequest,
        *,
        http_client: AsyncHttpCollectionClient,
        browser_client: PlaywrightCollectionClient | None = None,
        proxy: ProxyEndpoint | None = None,
        cancel_event: asyncio.Event | None = None,
    ) -> ExtractedProductCandidate | None:
        """Transform a discovered source payload into a normalized candidate product."""

    @abstractmethod
    async def extract_prices(
        self,
        product: ExtractedProductCandidate,
        request: CollectionRequest,
        *,
        http_client: AsyncHttpCollectionClient,
        proxy: ProxyEndpoint | None = None,
        cancel_event: asyncio.Event | None = None,
    ) -> list[ExtractedPriceCandidate]:
        """Extract attributed price observations for a discovered product."""

    @abstractmethod
    async def collect(
        self,
        request: CollectionRequest,
        *,
        http_client: AsyncHttpCollectionClient,
        browser_client: PlaywrightCollectionClient | None = None,
        proxy: ProxyEndpoint | None = None,
        cancel_event: asyncio.Event | None = None,
    ) -> SourceCollectionResult:
        """Run end-to-end discovery, extraction, and evidence capture for a request."""

    def describe(self) -> dict[str, Any]:
        """Return non-sensitive metadata describing this connector."""
        return {
            "source_key": self.source_key,
            "name": self.source_name,
            "source_type": self.source_type,
            "base_url": self.base_url,
            "supported_countries": list(self.supported_markets),
            "supported_methods": [method.value for method in self.supported_methods],
            "requires_proxy": self.requires_proxy,
            "permissions_notes": self.permissions_notes,
            "config_metadata": dict(self.config_metadata),
        }
