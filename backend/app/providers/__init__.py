"""Five Core External Intelligence API Providers package."""

from app.providers.base import (
    BaseExternalProvider,
    NormalizedSourceRecord,
    ProviderError,
    ProviderHealthSnapshot,
    ProviderName,
    ProviderStatus,
    canonicalize_url,
    deduplicate_sources,
    fence_untrusted_sources,
    sanitize_untrusted_text,
)
from app.providers.firecrawl_provider import FirecrawlProvider
from app.providers.gemini_provider import GeminiProvider
from app.providers.newsapi_provider import NewsApiProvider
from app.providers.registry import (
    ExternalProviderRegistry,
    get_external_provider_registry,
    reset_external_provider_registry,
)
from app.providers.serpapi_provider import SerpApiProvider
from app.providers.tavily_provider import TavilyProvider

__all__ = [
    "BaseExternalProvider",
    "ExternalProviderRegistry",
    "FirecrawlProvider",
    "GeminiProvider",
    "NewsApiProvider",
    "NormalizedSourceRecord",
    "ProviderError",
    "ProviderHealthSnapshot",
    "ProviderName",
    "ProviderStatus",
    "SerpApiProvider",
    "TavilyProvider",
    "canonicalize_url",
    "deduplicate_sources",
    "fence_untrusted_sources",
    "get_external_provider_registry",
    "reset_external_provider_registry",
    "sanitize_untrusted_text",
]
