"""NewsAPI competitor news, announcements, funding, and industry monitoring provider.

Never stores or reproduces full copyrighted article bodies. Keeps publication dates
strictly distinct from collection timestamps.
"""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import UTC, datetime, timedelta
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
    parse_iso_datetime,
    sanitize_untrusted_text,
)


class NewsApiProvider(BaseExternalProvider):
    """Async REST client for NewsAPI /everything and /top-headlines endpoints."""

    provider_name = ProviderName.NEWSAPI

    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        super().__init__(
            settings,
            rate_limit_rpm=settings.newsapi_rate_limit_rpm,
            transport=transport,
        )

    def _api_key(self) -> str | None:
        return self.settings.resolved_newsapi_api_key

    def is_configured(self) -> bool:
        return bool(self._api_key())

    def _require_key(self) -> str:
        key = self._api_key()
        if not key:
            raise ProviderError(
                "NEWSAPI_API_KEY is not configured.",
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
            items = await self.search_news("technology", page_size=1, lookback_days=7)
            snap = self.get_status_snapshot()
            return replace(
                snap,
                status=ProviderStatus.AVAILABLE,
                message=f"NewsAPI live probe succeeded ({len(items)} article).",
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

    def _parse_articles(
        self,
        data: dict[str, Any],
        *,
        api_key: str,
        query: str,
        competitor_name: str | None,
        source_type: str,
    ) -> list[NormalizedSourceRecord]:
        if data.get("status") == "error":
            msg = self._redact(str(data.get("message") or "NewsAPI error"), (api_key,))
            code_raw = str(data.get("code") or "NEWSAPI_ERROR")
            if code_raw in ("apiKeyInvalid", "apiKeyDisabled", "apiKeyMissing"):
                p_status = ProviderStatus.UNAUTHORIZED
            elif code_raw == "rateLimited":
                p_status = ProviderStatus.RATE_LIMITED
            else:
                p_status = ProviderStatus.FAILED
            raise ProviderError(
                msg,
                provider=self.provider_name,
                provider_status=p_status,
                code=code_raw.upper(),
                status_code=429 if p_status == ProviderStatus.RATE_LIMITED else 502,
                retryable=p_status == ProviderStatus.RATE_LIMITED,
            )

        articles = data.get("articles")
        if not isinstance(articles, list):
            raise ProviderError(
                "NewsAPI response missing expected 'articles' list.",
                provider=self.provider_name,
                provider_status=ProviderStatus.FAILED,
                code="PROVIDER_MALFORMED_RESPONSE",
                status_code=502,
                retryable=False,
            )

        collected_at = datetime.now(UTC)
        max_desc = max(80, self.settings.newsapi_max_description_chars)
        records: list[NormalizedSourceRecord] = []
        for item in articles:
            if not isinstance(item, dict):
                continue
            url = str(item.get("url") or "").strip()
            title = sanitize_untrusted_text(str(item.get("title") or "").strip(), max_chars=400)
            if not url.startswith(("http://", "https://")) or not title or title == "[Removed]":
                continue
            src_obj = item.get("source") if isinstance(item.get("source"), dict) else {}
            publisher = sanitize_untrusted_text(
                str(src_obj.get("name") or extract_domain(url) or ""), max_chars=160
            )
            # Copyright compliance: keep only short description, NEVER full article content.
            short_desc = sanitize_untrusted_text(
                str(item.get("description") or ""), max_chars=max_desc
            )
            pub_dt = parse_iso_datetime(item.get("publishedAt"))
            records.append(
                NormalizedSourceRecord(
                    provider_name=self.provider_name,
                    source_type=source_type,
                    url=url,
                    title=title,
                    collected_at=collected_at,
                    published_at=pub_dt,
                    source_domain=extract_domain(url),
                    source_publisher=publisher or extract_domain(url),
                    competitor_name=competitor_name,
                    search_query=query,
                    snippet=short_desc or None,
                    normalized_content=short_desc or None,
                    verification_status="news_headline_metadata",
                    metadata={
                        "copyright_notice": (
                            "Metadata and truncated description only; full article text "
                            "is intentionally not stored or redistributed."
                        ),
                        "author": sanitize_untrusted_text(
                            str(item.get("author") or ""), max_chars=120
                        )
                        or None,
                    },
                )
            )
        return deduplicate_sources(records)

    async def search_news(
        self,
        query: str,
        *,
        from_date: datetime | None = None,
        to_date: datetime | None = None,
        lookback_days: int | None = None,
        language: str = "en",
        page_size: int = 10,
        sort_by: str = "publishedAt",
        competitor_name: str | None = None,
        source_type: str = "news_article",
        cancel_event: asyncio.Event | None = None,
    ) -> list[NormalizedSourceRecord]:
        """Search NewsAPI /everything with explicit date filtering & copyright-safe storage."""
        api_key = self._require_key()
        cleaned_query = query.strip()
        if not cleaned_query:
            raise ProviderError(
                "NewsAPI query must be non-empty.",
                provider=self.provider_name,
                provider_status=ProviderStatus.FAILED,
                code="INVALID_QUERY",
                status_code=422,
                retryable=False,
            )
        days = (
            lookback_days
            if lookback_days is not None
            else self.settings.newsapi_default_lookback_days
        )
        eff_from = from_date or (datetime.now(UTC) - timedelta(days=max(1, min(30, days))))
        params: dict[str, Any] = {
            "q": cleaned_query,
            "from": eff_from.strftime("%Y-%m-%d"),
            "language": language.strip().lower()[:2] or "en",
            "sortBy": sort_by
            if sort_by in ("relevancy", "popularity", "publishedAt")
            else "publishedAt",
            "pageSize": max(1, min(25, int(page_size))),
            "apiKey": api_key,
        }
        if to_date is not None:
            params["to"] = to_date.strftime("%Y-%m-%d")

        data, _status, _latency_ms = await self._request_json(
            "GET",
            f"{self.settings.newsapi_base_url.rstrip('/')}/everything",
            params=params,
            headers={"X-Api-Key": api_key},
            secret_values=(api_key,),
            cancel_event=cancel_event,
        )
        return self._parse_articles(
            data,
            api_key=api_key,
            query=cleaned_query,
            competitor_name=competitor_name,
            source_type=source_type,
        )

    async def monitor_competitor_news(
        self,
        *,
        competitor_name: str,
        industry: str | None = None,
        lookback_days: int | None = None,
        page_size: int = 8,
        cancel_event: asyncio.Event | None = None,
    ) -> list[NormalizedSourceRecord]:
        terms = (
            f'"{competitor_name}" AND (launch OR announcement OR funding OR acquisition OR pricing)'
        )
        if industry:
            terms = f'"{competitor_name}" OR ({competitor_name} AND {industry})'
        return await self.search_news(
            terms,
            lookback_days=lookback_days,
            page_size=page_size,
            competitor_name=competitor_name,
            source_type="competitor_news",
            cancel_event=cancel_event,
        )
