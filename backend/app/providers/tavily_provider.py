"""Tavily web search and research discovery provider."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any, Literal

import httpx

from app.core.config import Settings
from app.providers.base import (
    BaseExternalProvider,
    NormalizedSourceRecord,
    ProviderError,
    ProviderHealthSnapshot,
    ProviderName,
    ProviderStatus,
    deduplicate_sources,
    extract_domain,
    parse_iso_datetime,
    sanitize_untrusted_text,
)


class TavilyProvider(BaseExternalProvider):
    """Async REST integration for Tavily search and URL extraction."""

    provider_name = ProviderName.TAVILY

    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        super().__init__(
            settings,
            rate_limit_rpm=settings.tavily_rate_limit_rpm,
            transport=transport,
        )

    def _api_key(self) -> str | None:
        return self.settings.resolved_tavily_api_key

    def is_configured(self) -> bool:
        return bool(self._api_key())

    def _require_key(self) -> str:
        key = self._api_key()
        if not key:
            raise ProviderError(
                "TAVILY_API_KEY is not configured.",
                provider=self.provider_name,
                provider_status=ProviderStatus.NOT_CONFIGURED,
                code="PROVIDER_NOT_CONFIGURED",
                status_code=503,
                retryable=False,
            )
        return key

    async def health_check(self, *, live_probe: bool = False) -> ProviderHealthSnapshot:
        if not self.is_configured():
            return self.get_status_snapshot()
        if not live_probe:
            return self.get_status_snapshot()
        try:
            results = await self.search("competitor analysis", max_results=1, search_depth="basic")
            snap = self.get_status_snapshot()
            return replace(
                snap,
                status=ProviderStatus.AVAILABLE,
                message=f"Tavily live probe succeeded ({len(results)} result).",
            )
        except ProviderError as exc:
            return ProviderHealthSnapshot(
                provider=self.provider_name,
                configured=True,
                status=exc.provider_status,
                message=exc.message,
                last_error_code=exc.code,
                requests_total=self._metrics.snapshot()["requests_total"],
                errors_total=self._metrics.snapshot()["errors_total"],
                rate_limited_total=self._metrics.snapshot()["rate_limited_total"],
                avg_latency_ms=self._metrics.snapshot()["avg_latency_ms"],
            )

    async def search(
        self,
        query: str,
        *,
        search_depth: Literal["basic", "advanced"] | None = None,
        max_results: int = 8,
        topic: Literal["general", "news"] = "general",
        include_domains: list[str] | None = None,
        exclude_domains: list[str] | None = None,
        competitor_name: str | None = None,
        source_type: str = "web_search",
        cancel_event: asyncio.Event | None = None,
    ) -> list[NormalizedSourceRecord]:
        """Execute a Tavily search and return deduplicated source-attributed records."""
        api_key = self._require_key()
        cleaned_query = query.strip()
        if not cleaned_query:
            raise ProviderError(
                "Tavily search query must be non-empty.",
                provider=self.provider_name,
                provider_status=ProviderStatus.FAILED,
                code="INVALID_QUERY",
                status_code=422,
                retryable=False,
            )
        payload: dict[str, Any] = {
            "api_key": api_key,
            "query": cleaned_query,
            "search_depth": search_depth or self.settings.tavily_default_depth,
            "max_results": max(1, min(20, int(max_results))),
            "topic": topic,
            "include_answer": False,
        }
        if include_domains:
            payload["include_domains"] = include_domains
        if exclude_domains:
            payload["exclude_domains"] = exclude_domains

        data, _status, _latency_ms = await self._request_json(
            "POST",
            f"{self.settings.tavily_base_url.rstrip('/')}/search",
            json_body=payload,
            headers={"Authorization": f"Bearer {api_key}"},
            secret_values=(api_key,),
            cancel_event=cancel_event,
        )
        raw_results = data.get("results")
        if not isinstance(raw_results, list):
            raise ProviderError(
                "Tavily response missing expected 'results' list.",
                provider=self.provider_name,
                provider_status=ProviderStatus.FAILED,
                code="PROVIDER_MALFORMED_RESPONSE",
                status_code=502,
                retryable=False,
            )
        collected_at = datetime.now(UTC)
        records: list[NormalizedSourceRecord] = []
        for idx, item in enumerate(raw_results, start=1):
            if not isinstance(item, dict):
                continue
            url = str(item.get("url") or "").strip()
            title = sanitize_untrusted_text(str(item.get("title") or "").strip(), max_chars=450)
            if not url.startswith(("http://", "https://")) or not title:
                continue
            snippet = sanitize_untrusted_text(
                str(item.get("content") or item.get("snippet") or ""),
                max_chars=1800,
            )
            pub_dt = parse_iso_datetime(item.get("published_date"))
            records.append(
                NormalizedSourceRecord(
                    provider_name=self.provider_name,
                    source_type=source_type,
                    url=url,
                    title=title,
                    collected_at=collected_at,
                    published_at=pub_dt,
                    source_domain=extract_domain(url),
                    source_publisher=extract_domain(url),
                    competitor_name=competitor_name,
                    search_query=cleaned_query,
                    rank_position=idx,
                    snippet=snippet or None,
                    normalized_content=snippet or None,
                    verification_status="search_discovered",
                    metadata={
                        "search_depth": payload["search_depth"],
                        "topic": topic,
                        "provider_score": item.get("score"),
                    },
                )
            )
        return deduplicate_sources(records)

    async def discover_competitors(
        self,
        *,
        company_name: str,
        industry: str,
        max_results: int = 8,
        cancel_event: asyncio.Event | None = None,
    ) -> list[NormalizedSourceRecord]:
        return await self.search(
            f"{company_name} competitors {industry} alternatives pricing",
            max_results=max_results,
            source_type="competitor_discovery",
            cancel_event=cancel_event,
        )

    async def discover_announcements(
        self,
        *,
        competitor_name: str,
        max_results: int = 5,
        cancel_event: asyncio.Event | None = None,
    ) -> list[NormalizedSourceRecord]:
        return await self.search(
            f"{competitor_name} product launch announcement pricing update",
            max_results=max_results,
            topic="news",
            competitor_name=competitor_name,
            source_type="announcement_discovery",
            cancel_event=cancel_event,
        )

    async def extract_urls(
        self,
        urls: list[str],
        *,
        cancel_event: asyncio.Event | None = None,
    ) -> list[NormalizedSourceRecord]:
        """Extract clean text from public URLs via Tavily /extract endpoint."""
        api_key = self._require_key()
        clean_urls = [
            u.strip() for u in urls if u and u.strip().startswith(("http://", "https://"))
        ]
        if not clean_urls:
            return []
        data, _status, _latency_ms = await self._request_json(
            "POST",
            f"{self.settings.tavily_base_url.rstrip('/')}/extract",
            json_body={"api_key": api_key, "urls": clean_urls[:10]},
            headers={"Authorization": f"Bearer {api_key}"},
            secret_values=(api_key,),
            cancel_event=cancel_event,
        )
        raw_results = data.get("results") or []
        if not isinstance(raw_results, list):
            return []
        collected_at = datetime.now(UTC)
        records: list[NormalizedSourceRecord] = []
        for item in raw_results:
            if not isinstance(item, dict):
                continue
            url = str(item.get("url") or "").strip()
            if not url.startswith(("http://", "https://")):
                continue
            raw_content = sanitize_untrusted_text(
                str(item.get("raw_content") or item.get("content") or ""),
                max_chars=8000,
            )
            if not raw_content:
                continue
            records.append(
                NormalizedSourceRecord(
                    provider_name=self.provider_name,
                    source_type="extracted_page",
                    url=url,
                    title=extract_domain(url) or url,
                    collected_at=collected_at,
                    source_domain=extract_domain(url),
                    snippet=raw_content[:400],
                    normalized_content=raw_content,
                    verification_status="extracted_unverified",
                )
            )
        return deduplicate_sources(records)
