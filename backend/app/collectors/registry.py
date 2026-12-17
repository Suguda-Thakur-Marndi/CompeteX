"""Source connector registry and default connector wiring."""

from app.collectors.sources.base_source import BaseSource
from app.collectors.sources.merchant_product_feed import MerchantProductFeedSource
from app.collectors.sources.open_food_facts import (
    OpenFoodFactsRatePolicy,
    OpenFoodFactsSource,
    get_default_openfoodfacts_policy,
)
from app.collectors.sources.permitted_jsonld import PermittedJsonLdSource
from app.collectors.sources.shopify_catalog import ShopifyPublicCatalogSource
from app.core.config import Settings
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


def build_default_registry(settings: Settings | None = None) -> SourceRegistry:
    """Construct the default source registry with authorized connectors."""
    registry = SourceRegistry()
    if settings is not None:
        policy = OpenFoodFactsRatePolicy(
            product_read_rpm=settings.openfoodfacts_product_read_rpm,
            search_rpm=settings.openfoodfacts_search_rpm,
            failure_threshold=settings.openfoodfacts_circuit_failure_threshold,
            recovery_seconds=settings.openfoodfacts_circuit_recovery_seconds,
        )
        off_source = OpenFoodFactsSource(
            environment=settings.openfoodfacts_environment,
            contact_email=settings.openfoodfacts_contact_email,
            app_name=settings.openfoodfacts_app_name,
            production_base_url=settings.openfoodfacts_production_base_url,
            staging_base_url=settings.openfoodfacts_staging_base_url,
            prices_base_url=settings.openfoodfacts_prices_base_url,
            staging_username=settings.openfoodfacts_staging_username,
            staging_password=settings.openfoodfacts_staging_password,
            require_contact_email=(settings.environment != "test"),
            timeout_seconds=settings.openfoodfacts_timeout_seconds,
            max_retries=settings.openfoodfacts_max_retries,
            rate_policy=policy,
        )
    else:
        off_source = OpenFoodFactsSource(rate_policy=get_default_openfoodfacts_policy())
    registry.register(off_source)
    registry.register(PermittedJsonLdSource())
    registry.register(MerchantProductFeedSource())
    registry.register(ShopifyPublicCatalogSource())
    return registry
