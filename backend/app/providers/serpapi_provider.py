"""SerpApi Google organic search & ranking snapshot provider.

Complements (does NOT replace) existing `SerpApiShoppingConnector` (`engine=google_shopping`).
"""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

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
    sanitize_untrusted_text,
)


class SerpApiProvider(BaseExternalProvider):
    """Async REST provider for Google organic search, keyword visibility, and discovery."""

    provider_name = ProviderName.SERPAPI

    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        super().__init__(
            settings,
            rate_limit_rpm=settings.serpapi_rate_limit_rpm,
            transport=transport,
        )

    def _api_key(self) -> str | None:
        return self.settings.resolved_serpapi_api_key

    def is_configured(self) -> bool:
        return bool(self._api_key())

    def _require_key(self) -> str:
        key = self._api_key()
        if not key:
            raise ProviderError(
                "SERPAPI_API_KEY is not configured.",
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
        api_key = self._require_key()
        try:
            data, _status, _latency_ms = await self._request_json(
                "GET",
                f"{self.settings.serpapi_base_url.rstrip('/')}/account.json",
                params={"api_key": api_key},
                secret_values=(api_key,),
            )
            left = data.get("total_searches_left")
            snap = self.get_status_snapshot()
            return replace(
                snap,
                status=ProviderStatus.AVAILABLE,
                message=f"SerpApi account verified (searches_left={left}).",
                details={
                    "plan_name": data.get("plan_name"),
                    "total_searches_left": left,
                },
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

    async def search_organic(
        self,
        query: str,
        *,
        num_results: int = 10,
        country_code: str = "us",
        language: str = "en",
        competitor_name: str | None = None,
        source_type: str = "serp_organic",
        cancel_event: asyncio.Event | None = None,
    ) -> list[NormalizedSourceRecord]:
        """Fetch Google organic search results as a single timestamped snapshot."""
        api_key = self._require_key()
        cleaned_query = query.strip()
        if not cleaned_query:
            raise ProviderError(
                "SerpApi search query must be non-empty.",
                provider=self.provider_name,
                provider_status=ProviderStatus.FAILED,
                code="INVALID_QUERY",
                status_code=422,
                retryable=False,
            )
        data, _status, _latency_ms = await self._request_json(
            "GET",
            f"{self.settings.serpapi_base_url.rstrip('/')}/search.json",
            params={
                "engine": "google",
                "q": cleaned_query,
                "num": max(1, min(20, int(num_results))),
                "gl": country_code.strip().lower()[:2] or "us",
                "hl": language.strip().lower()[:2] or "en",
                "api_key": api_key,
            },
            secret_values=(api_key,),
            cancel_event=cancel_event,
        )
        if "error" in data and not data.get("organic_results"):
            err_text = self._redact(str(data.get("error") or "SerpApi error"), (api_key,))
            is_auth = "api key" in err_text.lower() or "invalid" in err_text.lower()
            raise ProviderError(
                err_text,
                provider=self.provider_name,
                provider_status=(ProviderStatus.UNAUTHORIZED if is_auth else ProviderStatus.FAILED),
                code="SERPAPI_ERROR",
                status_code=502,
                retryable=False,
            )

        organic = data.get("organic_results") or []
        if not isinstance(organic, list):
            raise ProviderError(
                "SerpApi response missing expected 'organic_results' list.",
                provider=self.provider_name,
                provider_status=ProviderStatus.FAILED,
                code="PROVIDER_MALFORMED_RESPONSE",
                status_code=502,
                retryable=False,
            )

        collected_at = datetime.now(UTC)
        records: list[NormalizedSourceRecord] = []
        for idx, item in enumerate(organic[:num_results], start=1):
            if not isinstance(item, dict):
                continue
            url = str(item.get("link") or "").strip()
            title = sanitize_untrusted_text(str(item.get("title") or "").strip(), max_chars=450)
            if not url.startswith(("http://", "https://")) or not title:
                continue
            snippet = sanitize_untrusted_text(str(item.get("snippet") or ""), max_chars=1200)
            raw_pos = item.get("position")
            pos = int(raw_pos) if isinstance(raw_pos, int) and raw_pos > 0 else idx
            records.append(
                NormalizedSourceRecord(
                    provider_name=self.provider_name,
                    source_type=source_type,
                    url=url,
                    title=title,
                    collected_at=collected_at,
                    published_at=None,
                    source_domain=extract_domain(url),
                    source_publisher=str(item.get("source") or extract_domain(url) or ""),
                    competitor_name=competitor_name,
                    search_query=cleaned_query,
                    rank_position=pos,
                    snippet=snippet or None,
                    normalized_content=snippet or None,
                    verification_status="serp_snapshot",
                    metadata={
                        "engine": "google",
                        "gl": country_code.strip().lower()[:2] or "us",
                        "is_historical_trend": False,
                        "snapshot_note": (
                            "Single search snapshot; historical trend requires "
                            "multiple timestamped collections."
                        ),
                        "displayed_link": sanitize_untrusted_text(
                            str(item.get("displayed_link") or ""), max_chars=240
                        ),
                    },
                )
            )
        return deduplicate_sources(records)

    async def discover_competitors(
        self,
        *,
        company_name: str,
        industry: str,
        num_results: int = 8,
        cancel_event: asyncio.Event | None = None,
    ) -> list[NormalizedSourceRecord]:
        return await self.search_organic(
            f"{company_name} {industry} competitors alternatives",
            num_results=num_results,
            source_type="serp_competitor_discovery",
            cancel_event=cancel_event,
        )

    async def track_branded_keyword(
        self,
        *,
        keyword: str,
        competitor_name: str | None = None,
        num_results: int = 10,
        cancel_event: asyncio.Event | None = None,
    ) -> dict[str, Any]:
        """Return single-point ranking snapshot metadata (never claims historical trend)."""
        rows = await self.search_organic(
            keyword,
            num_results=num_results,
            competitor_name=competitor_name,
            source_type="serp_keyword_snapshot",
            cancel_event=cancel_event,
        )
        return {
            "query": keyword,
            "collected_at": rows[0].collected_at.isoformat()
            if rows
            else datetime.now(UTC).isoformat(),
            "is_historical_trend": False,
            "results_count": len(rows),
            "records": rows,
        }
