"""Managed Playwright service for permitted dynamic-page data acquisition."""

import asyncio
import logging
from dataclasses import dataclass
from datetime import UTC, datetime

from playwright.async_api import (
    Browser,
    Playwright,
    async_playwright,
)
from playwright.async_api import TimeoutError as PlaywrightTimeoutError

from app.core.exceptions import AppError
from app.proxy.config import ProxyEndpoint

logger = logging.getLogger(__name__)


class BrowserCollectionError(AppError):
    """Raised when Playwright browser rendering or page loading fails."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "BROWSER_COLLECTION_ERROR",
        status_code: int = 502,
    ) -> None:
        super().__init__(message, code=code, status_code=status_code)


@dataclass(frozen=True, slots=True)
class BrowserFetchResult:
    """Rendered HTML content and load telemetry from Playwright."""

    url: str
    final_url: str
    status_code: int
    html: str
    captured_at: datetime


class PlaywrightCollectionClient:
    """Lifecycle-managed Chromium runner with strict context isolation and cleanup."""

    def __init__(
        self,
        *,
        headless: bool = True,
        timeout_ms: int = 30_000,
        user_agent: str | None = None,
    ) -> None:
        self.headless = headless
        self.timeout_ms = timeout_ms
        self.user_agent = user_agent
        self._playwright: Playwright | None = None
        self._browser: Browser | None = None
        self._lock = asyncio.Lock()

    async def _ensure_browser(self) -> Browser:
        async with self._lock:
            if self._browser is None:
                self._playwright = await async_playwright().start()
                self._browser = await self._playwright.chromium.launch(headless=self.headless)
            return self._browser

    async def fetch_page(
        self,
        url: str,
        *,
        proxy: ProxyEndpoint | None = None,
        timeout_ms: int | None = None,
    ) -> BrowserFetchResult:
        """Render a permitted webpage inside an isolated browser context."""
        browser = await self._ensure_browser()
        effective_timeout = timeout_ms if timeout_ms is not None else self.timeout_ms
        context_kwargs: dict[str, object] = {
            "viewport": {"width": 1280, "height": 800},
        }
        if self.user_agent:
            context_kwargs["user_agent"] = self.user_agent
        if proxy is not None:
            context_kwargs["proxy"] = proxy.to_playwright_proxy()

        context = await browser.new_context(**context_kwargs)
        context.set_default_timeout(effective_timeout)
        page = await context.new_page()
        try:
            response = await page.goto(
                url,
                wait_until="domcontentloaded",
                timeout=effective_timeout,
            )
            if response is None:
                raise BrowserCollectionError(
                    f"No HTTP response received while loading {url}",
                    code="BROWSER_EMPTY_RESPONSE",
                )
            if response.status >= 400:
                raise BrowserCollectionError(
                    f"Target page returned HTTP {response.status}",
                    code=f"BROWSER_HTTP_{response.status}",
                )
            html = await page.content()
            logger.info(
                "Playwright page loaded url=%s status=%s proxied=%s",
                page.url,
                response.status,
                proxy is not None,
            )
            return BrowserFetchResult(
                url=url,
                final_url=page.url,
                status_code=response.status,
                html=html,
                captured_at=datetime.now(UTC),
            )
        except PlaywrightTimeoutError as exc:
            logger.warning("Playwright navigation timed out for url=%s", url)
            raise BrowserCollectionError(
                f"Browser navigation timed out after {effective_timeout} ms",
                code="BROWSER_TIMEOUT",
                status_code=504,
            ) from exc
        except BrowserCollectionError:
            raise
        except Exception as exc:
            logger.exception("Unexpected Playwright failure for url=%s", url)
            raise BrowserCollectionError(
                f"Playwright execution failed: {type(exc).__name__}",
                code="BROWSER_FAILURE",
            ) from exc
        finally:
            await context.close()

    async def close(self) -> None:
        """Close Chromium browser and Playwright driver cleanly."""
        async with self._lock:
            if self._browser is not None:
                await self._browser.close()
                self._browser = None
            if self._playwright is not None:
                await self._playwright.stop()
                self._playwright = None
