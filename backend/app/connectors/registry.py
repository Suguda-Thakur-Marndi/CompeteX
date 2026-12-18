"""Unified Phase 8 connector registry and strict lifecycle state resolution."""

from __future__ import annotations

from app.connectors.adapters import (
    BazaarvoiceMerchantConnector,
    DataForSEOShoppingConnector,
    FrankfurterCurrencyGeoConnector,
    MerchantFeedConnector,
    OpenFoodFactsConnector,
    PermittedJsonLdConnector,
    SerpApiShoppingConnector,
    ShopifyCatalogConnector,
    TrustpilotLicensedConnector,
    YotpoMerchantConnector,
)
from app.connectors.contracts import ConnectorAdapter, ConnectorLifecycleState
from app.core.config import Settings
from app.core.exceptions import NotFoundError


class UnifiedConnectorRegistry:
    """Central registry tracking all supported adapters and computing strict lifecycle state."""

    def __init__(self) -> None:
        self._adapters: dict[str, ConnectorAdapter] = {}

    def register(self, adapter: ConnectorAdapter) -> None:
        key = adapter.descriptor.connector_key.strip().lower()
        if not key:
            raise ValueError("Connector key cannot be empty")
        if key in self._adapters:
            raise ValueError(f"Connector '{key}' is already registered")
        self._adapters[key] = adapter

    def get(self, connector_key: str) -> ConnectorAdapter:
        key = connector_key.strip().lower()
        adapter = self._adapters.get(key)
        if adapter is None:
            raise NotFoundError(f"Connector '{connector_key}' is not registered")
        return adapter

    def has(self, connector_key: str) -> bool:
        return connector_key.strip().lower() in self._adapters

    def list_adapters(self) -> list[ConnectorAdapter]:
        return list(self._adapters.values())

    @staticmethod
    def resolve_lifecycle_state(
        adapter: ConnectorAdapter,
        *,
        is_configured: bool,
        enabled: bool,
        permission_granted: bool,
        credentials: dict[str, str],
        last_health_passed: bool | None,
        last_health_state: str | None = None,
        target_url_present: bool = False,
    ) -> ConnectorLifecycleState:
        """Determine lifecycle state strictly; never mark unverified configurations ACTIVE."""
        if not is_configured:
            return ConnectorLifecycleState.NOT_CONFIGURED
        if not enabled:
            return ConnectorLifecycleState.DISABLED
        if not permission_granted:
            return ConnectorLifecycleState.PERMISSION_REQUIRED
        missing_auth = [k for k in adapter.descriptor.auth_requirements if not credentials.get(k)]
        if missing_auth:
            return ConnectorLifecycleState.AUTHENTICATION_REQUIRED
        if adapter.descriptor.requires_target_url and not target_url_present:
            return ConnectorLifecycleState.CONFIGURED
        if last_health_state == ConnectorLifecycleState.RATE_LIMITED.value:
            return ConnectorLifecycleState.RATE_LIMITED
        if last_health_state == ConnectorLifecycleState.DEGRADED.value:
            return ConnectorLifecycleState.DEGRADED
        if last_health_passed is False:
            return ConnectorLifecycleState.ERROR
        if last_health_passed is True:
            return ConnectorLifecycleState.ACTIVE
        return ConnectorLifecycleState.CONFIGURED


def build_unified_connector_registry(settings: Settings) -> UnifiedConnectorRegistry:
    """Build default Phase 8 connector registry preserving Phase 2 and Phase 6.1 integrations."""
    registry = UnifiedConnectorRegistry()
    registry.register(OpenFoodFactsConnector(settings))
    registry.register(ShopifyCatalogConnector())
    registry.register(MerchantFeedConnector(max_feed_bytes=settings.connector_max_feed_bytes))
    registry.register(PermittedJsonLdConnector())
    registry.register(SerpApiShoppingConnector(settings))
    registry.register(DataForSEOShoppingConnector(settings))
    registry.register(TrustpilotLicensedConnector(settings))
    registry.register(YotpoMerchantConnector(settings))
    registry.register(BazaarvoiceMerchantConnector(settings))
    registry.register(FrankfurterCurrencyGeoConnector(settings))
    return registry
