"""Source connector registry and default connector wiring."""

from app.collectors.sources.base_source import BaseSource
from app.collectors.sources.merchant_product_feed import MerchantProductFeedSource
from app.collectors.sources.open_food_facts import OpenFoodFactsSource
from app.collectors.sources.permitted_jsonld import PermittedJsonLdSource
from app.collectors.sources.shopify_catalog import ShopifyPublicCatalogSource
from app.core.exceptions import NotFoundError


class SourceRegistry:
    """Registry mapping source keys to BaseSource connector instances."""

    def __init__(self) -> None:
        self._sources: dict[str, BaseSource] = {}

    def register(self, source: BaseSource) -> None:
        key = source.source_key.strip().lower()
        if not key:
            raise ValueError("Source connector must define a non-empty source_key")
        if key in self._sources:
            raise ValueError(f"Source connector '{key}' is already registered")
        self._sources[key] = source

    def get(self, source_key: str) -> BaseSource:
        key = source_key.strip().lower()
        source = self._sources.get(key)
        if source is None:
            raise NotFoundError(f"Source connector '{source_key}' is not registered")
        return source

    def list_sources(self) -> list[BaseSource]:
        return list(self._sources.values())

    def has(self, source_key: str) -> bool:
        return source_key.strip().lower() in self._sources


def build_default_registry() -> SourceRegistry:
    """Construct the default source registry with authorized connectors."""
    registry = SourceRegistry()
    registry.register(OpenFoodFactsSource())
    registry.register(PermittedJsonLdSource())
    registry.register(MerchantProductFeedSource())
    registry.register(ShopifyPublicCatalogSource())
    return registry
