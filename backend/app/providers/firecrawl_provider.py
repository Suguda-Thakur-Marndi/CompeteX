"""Firecrawl website scraping, crawling, sitemap mapping, and SSRF-guarded extraction."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

import httpx

from app.connectors.security import SSRFBlockedError, validate_external_url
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


class FirecrawlProvider(BaseExternalProvider):
    """SSRF-safe Firecrawl REST client for competitor website, pricing, and feature extraction."""

    provider_name = ProviderName.FIRECRAWL

    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        resolve_dns: bool = True,
    ) -> None:
        super().__init__(
            settings,
            rate_limit_rpm=settings.firecrawl_rate_limit_rpm,
            transport=transport,
        )
        self._resolve_dns = resolve_dns

    def _api_key(self) -> str | None:
        return self.settings.resolved_firecrawl_api_key

    def is_configured(self) -> bool:
        return bool(self._api_key())

    def _require_key(self) -> str:
        key = self._api_key()
        if not key:
            raise ProviderError(
                "FIRECRAWL_API_KEY is not configured.",
                provider=self.provider_name,
                provider_status=ProviderStatus.NOT_CONFIGURED,
                code="PROVIDER_NOT_CONFIGURED",
                status_code=503,
                retryable=False,
            )
        return key

    async def _guard_url(
        self,
        target_url: str,
        *,
        allowed_domains: list[str] | None = None,
    ) -> str:
        effective_allow = allowed_domains or self.settings.firecrawl_allowed_domains_list
        try:
            safe_url = await validate_external_url(
                target_url,
                allowed_domains=effective_allow,
                resolve_dns=self._resolve_dns,
            )
        except SSRFBlockedError as exc:
            raise ProviderError(
                exc.message,
                provider=self.provider_name,
                provider_status=ProviderStatus.FAILED,
                code="SSRF_URL_BLOCKED",
                status_code=422,
                retryable=False,
            ) from exc

        host = extract_domain(safe_url) or ""
        denied = self.settings.firecrawl_denied_domains_list
        if any(host == d or host.endswith(f".{d}") for d in denied):
            raise ProviderError(
                f"Domain '{host}' is blocked by Firecrawl denylist policy.",
                provider=self.provider_name,
                provider_status=ProviderStatus.FAILED,
                code="DOMAIN_DENIED",
                status_code=422,
                retryable=False,
            )
        return safe_url

    async def health_check(self, *, live_probe: bool = False) -> ProviderHealthSnapshot:
        if not self.is_configured():
            return self.get_status_snapshot()
        if not live_probe:
            return self.get_status_snapshot()
        try:
            api_key = self._require_key()
            base = self.settings.firecrawl_base_url.rstrip("/")
            v2_base = base[:-3] + "/v2" if base.endswith("/v1") else base
            data, _status, _latency_ms = await self._request_json(
                "GET",
                f"{v2_base}/team/credit-usage",
                headers={"Authorization": f"Bearer {api_key}"},
                secret_values=(api_key,),
            )
            credit_data = data.get("data") if isinstance(data.get("data"), dict) else {}
            remaining = credit_data.get("remainingCredits")
            snap = self.get_status_snapshot()
            return replace(
                snap,
                status=ProviderStatus.AVAILABLE,
                message=(
                    f"Firecrawl live health probe succeeded (remainingCredits={remaining})."
                    if remaining is not None
                    else "Firecrawl live health probe succeeded."
                ),
                details={
                    "remaining_credits": remaining,
                    "plan_credits": credit_data.get("planCredits"),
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

    def _bound_content(self, text: str | None) -> str:
        if not text:
            return ""
        raw_bytes = str(text).encode("utf-8", errors="ignore")
        max_bytes = max(1024, self.settings.firecrawl_max_content_bytes)
        if len(raw_bytes) > max_bytes:
            text = raw_bytes[:max_bytes].decode("utf-8", errors="ignore")
        return sanitize_untrusted_text(text, max_chars=min(12000, max_bytes))

    def _to_record(
        self,
        item: dict[str, Any],
        *,
        fallback_url: str,
        source_type: str,
        competitor_name: str | None,
        collected_at: datetime,
    ) -> NormalizedSourceRecord | None:
        meta = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
        url = str(meta.get("sourceURL") or item.get("url") or fallback_url).strip()
        if not url.startswith(("http://", "https://")):
            return None
        title = sanitize_untrusted_text(
            str(meta.get("title") or item.get("title") or extract_domain(url) or url),
            max_chars=450,
        )
        markdown = self._bound_content(
            item.get("markdown") or item.get("content") or item.get("description")
        )
        snippet = self._bound_content(
            meta.get("description") or (markdown[:400] if markdown else "")
        )
        return NormalizedSourceRecord(
            provider_name=self.provider_name,
            source_type=source_type,
            url=url,
            title=title,
            collected_at=collected_at,
            source_domain=extract_domain(url),
            source_publisher=extract_domain(url),
            competitor_name=competitor_name,
            snippet=snippet or None,
            normalized_content=markdown or snippet or None,
            verification_status="crawled_unverified",
            metadata={
                "robots_respected": self.settings.firecrawl_respect_robots,
                "http_status": meta.get("statusCode"),
                "extract_json": item.get("extract") or item.get("json"),
            },
        )

    async def scrape_page(
        self,
        url: str,
        *,
        competitor_name: str | None = None,
        source_type: str = "website_scrape",
        allowed_domains: list[str] | None = None,
        extract_schema: dict[str, Any] | None = None,
        cancel_event: asyncio.Event | None = None,
    ) -> NormalizedSourceRecord:
        """Scrape a single SSRF-validated public page into sanitized Markdown / structured JSON."""
        api_key = self._require_key()
        safe_url = await self._guard_url(url, allowed_domains=allowed_domains)
        formats: list[Any] = ["markdown"]
        body: dict[str, Any] = {
            "url": safe_url,
            "formats": formats,
            "onlyMainContent": True,
        }
        if extract_schema:
            formats.append({"type": "json", "schema": extract_schema})

        data, _status, _latency_ms = await self._request_json(
            "POST",
            f"{self.settings.firecrawl_base_url.rstrip('/')}/scrape",
            json_body=body,
            headers={"Authorization": f"Bearer {api_key}"},
            secret_values=(api_key,),
            cancel_event=cancel_event,
        )
        page_data = data.get("data") if isinstance(data.get("data"), dict) else data
        # Re-validate returned canonical/redirected sourceURL to block unsafe redirects.
        meta = page_data.get("metadata") if isinstance(page_data.get("metadata"), dict) else {}
        returned_url = str(meta.get("sourceURL") or safe_url).strip()
        if returned_url != safe_url:
            await self._guard_url(returned_url, allowed_domains=allowed_domains)

        rec = self._to_record(
            page_data,
            fallback_url=safe_url,
            source_type=source_type,
            competitor_name=competitor_name,
            collected_at=datetime.now(UTC),
        )
        if rec is None:
            raise ProviderError(
                "Firecrawl returned an empty or invalid page payload.",
                provider=self.provider_name,
                provider_status=ProviderStatus.FAILED,
                code="PROVIDER_MALFORMED_RESPONSE",
                status_code=502,
                retryable=False,
            )
        return rec

    async def map_site(
        self,
        url: str,
        *,
        limit: int = 15,
        allowed_domains: list[str] | None = None,
        cancel_event: asyncio.Event | None = None,
    ) -> list[str]:
        """Discover public sitemap links for a validated target site."""
        api_key = self._require_key()
        safe_url = await self._guard_url(url, allowed_domains=allowed_domains)
        map_payload: dict[str, Any] = {
            "url": safe_url,
            "limit": max(1, min(self.settings.firecrawl_max_pages * 5, limit)),
            "sitemap": "include" if self.settings.firecrawl_respect_robots else "skip",
        }
        data, _status, _latency_ms = await self._request_json(
            "POST",
            f"{self.settings.firecrawl_base_url.rstrip('/')}/map",
            json_body=map_payload,
            headers={"Authorization": f"Bearer {api_key}"},
            secret_values=(api_key,),
            cancel_event=cancel_event,
        )
        raw_links = data.get("links") or data.get("data") or []
        if not isinstance(raw_links, list):
            return []
        safe_links: list[str] = []
        for link in raw_links:
            if isinstance(link, dict):
                candidate = str(link.get("url") or "").strip()
            else:
                candidate = str(link).strip()
            if not candidate.startswith(("http://", "https://")):
                continue
            try:
                safe_links.append(await self._guard_url(candidate, allowed_domains=allowed_domains))
            except ProviderError:
                continue
        return list(dict.fromkeys(safe_links))[:limit]

    async def crawl_site(
        self,
        url: str,
        *,
        competitor_name: str | None = None,
        max_depth: int | None = None,
        max_pages: int | None = None,
        allowed_domains: list[str] | None = None,
        cancel_event: asyncio.Event | None = None,
    ) -> list[NormalizedSourceRecord]:
        """Bounded crawl via Firecrawl /crawl honoring depth, page caps, robots, and SSRF."""
        api_key = self._require_key()
        safe_url = await self._guard_url(url, allowed_domains=allowed_domains)
        eff_depth = min(
            self.settings.firecrawl_max_depth,
            max(1, max_depth if max_depth is not None else self.settings.firecrawl_max_depth),
        )
        eff_pages = min(
            self.settings.firecrawl_max_pages,
            max(1, max_pages if max_pages is not None else self.settings.firecrawl_max_pages),
        )
        json_payload: dict[str, Any] = {
            "url": safe_url,
            "maxDiscoveryDepth": eff_depth,
            "limit": eff_pages,
            "allowBackwardLinks": False,
            "scrapeOptions": {"formats": ["markdown"], "onlyMainContent": True},
        }
        if not self.settings.firecrawl_respect_robots:
            json_payload["sitemap"] = "include"
        data, _status, _latency_ms = await self._request_json(
            "POST",
            f"{self.settings.firecrawl_base_url.rstrip('/')}/crawl",
            json_body=json_payload,
            headers={"Authorization": f"Bearer {api_key}"},
            secret_values=(api_key,),
            cancel_event=cancel_event,
        )
        items = data.get("data")
        if not isinstance(items, list):
            # Firecrawl async crawl may return job id without inline data yet.
            return []
        collected_at = datetime.now(UTC)
        records: list[NormalizedSourceRecord] = []
        for item in items[:eff_pages]:
            if not isinstance(item, dict):
                continue
            meta = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
            item_url = str(meta.get("sourceURL") or item.get("url") or "").strip()
            if item_url:
                try:
                    await self._guard_url(item_url, allowed_domains=allowed_domains)
                except ProviderError:
                    continue
            rec = self._to_record(
                item,
                fallback_url=safe_url,
                source_type="website_crawl",
                competitor_name=competitor_name,
                collected_at=collected_at,
            )
            if rec is not None:
                records.append(rec)
        return deduplicate_sources(records)
