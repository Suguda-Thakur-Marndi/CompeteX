"""Phase 8 connector adapters bridging existing Phase 2/6.1 sources and new providers."""

from app.connectors.adapters.legacy_bridges import (
    FrankfurterCurrencyGeoConnector,
    MerchantFeedConnector,
    OpenFoodFactsConnector,
    PermittedJsonLdConnector,
    ShopifyCatalogConnector,
)
from app.connectors.adapters.review_providers import (
    BazaarvoiceMerchantConnector,
    TrustpilotLicensedConnector,
    YotpoMerchantConnector,
)
from app.connectors.adapters.search_shopping import (
    DataForSEOShoppingConnector,
    SerpApiShoppingConnector,
)

__all__ = [
    "BazaarvoiceMerchantConnector",
    "DataForSEOShoppingConnector",
    "FrankfurterCurrencyGeoConnector",
    "MerchantFeedConnector",
    "OpenFoodFactsConnector",
    "PermittedJsonLdConnector",
    "SerpApiShoppingConnector",
    "ShopifyCatalogConnector",
    "TrustpilotLicensedConnector",
    "YotpoMerchantConnector",
]
