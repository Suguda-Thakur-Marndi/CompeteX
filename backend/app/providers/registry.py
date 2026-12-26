"""Unified registry managing the five core external intelligence API providers."""

from __future__ import annotations

import asyncio
import threading
from typing import Any

from app.agents.llm.provider import BaseModelProvider
from app.core.config import Settings, get_settings
from app.providers.base import (
    BaseExternalProvider,
    ProviderHealthSnapshot,
    ProviderName,
)
from app.providers.firecrawl_provider import FirecrawlProvider
from app.providers.gemini_provider import GeminiProvider
from app.providers.newsapi_provider import NewsApiProvider
from app.providers.serpapi_provider import SerpApiProvider
from app.providers.tavily_provider import TavilyProvider


class ExternalProviderRegistry:
    """Central runtime registry for Gemini, Tavily, Firecrawl, SerpApi, and NewsAPI."""

    def __init__(
        self,
        settings: Settings,
        *,
        model_provider: BaseModelProvider | None = None,
        gemini: GeminiProvider | None = None,
        tavily: TavilyProvider | None = None,
        firecrawl: FirecrawlProvider | None = None,
        serpapi: SerpApiProvider | None = None,
        newsapi: NewsApiProvider | None = None,
    ) -> None:
        self.settings = settings
        self.gemini = gemini or GeminiProvider(settings, model_provider=model_provider)
        self.tavily = tavily or TavilyProvider(settings)
        self.firecrawl = firecrawl or FirecrawlProvider(settings)
        self.serpapi = serpapi or SerpApiProvider(settings)
        self.newsapi = newsapi or NewsApiProvider(settings)
        self._providers: dict[ProviderName, BaseExternalProvider] = {
            ProviderName.GEMINI: self.gemini,
            ProviderName.TAVILY: self.tavily,
            ProviderName.FIRECRAWL: self.firecrawl,
            ProviderName.SERPAPI: self.serpapi,
            ProviderName.NEWSAPI: self.newsapi,
        }

    def get(self, name: ProviderName | str) -> BaseExternalProvider:
        key = name if isinstance(name, ProviderName) else ProviderName(str(name).strip().lower())
        return self._providers[key]

    def list_status_snapshots(self) -> list[dict[str, Any]]:
        """Return safe, non-secret status snapshots for all 5 providers in canonical order."""
        return [
            self._providers[p].get_status_snapshot().to_dict()
            for p in (
                ProviderName.GEMINI,
                ProviderName.TAVILY,
                ProviderName.FIRECRAWL,
                ProviderName.SERPAPI,
                ProviderName.NEWSAPI,
            )
        ]

    async def probe_provider(
        self, name: ProviderName | str, *, live_probe: bool = False
    ) -> ProviderHealthSnapshot:
        provider = self.get(name)
        return await provider.health_check(live_probe=live_probe)

    async def probe_all(self, *, live_probe: bool = False) -> list[dict[str, Any]]:
        snaps = await asyncio.gather(
            *[p.health_check(live_probe=live_probe) for p in self._providers.values()],
            return_exceptions=False,
        )
        return [s.to_dict() for s in snaps]


_registry_lock = threading.Lock()
_registry_instance: ExternalProviderRegistry | None = None


def get_external_provider_registry() -> ExternalProviderRegistry:
    """Return process-wide singleton registry bound to cached application settings."""
    global _registry_instance
    with _registry_lock:
        if _registry_instance is None:
            _registry_instance = ExternalProviderRegistry(get_settings())
        return _registry_instance


def reset_external_provider_registry() -> None:
    """Reset cached singleton (used in tests after overriding settings)."""
    global _registry_instance
    with _registry_lock:
        _registry_instance = None
