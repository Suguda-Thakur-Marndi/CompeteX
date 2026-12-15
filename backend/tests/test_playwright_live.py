"""Live Chromium tests for PlaywrightCollectionClient and PermittedJsonLdSource."""

import json
import threading
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from uuid import uuid4

import pytest
from app.collectors.base import CollectionMethod, CollectionRequest
from app.collectors.browser.playwright_client import (
    BrowserCollectionError,
    PlaywrightCollectionClient,
)
from app.collectors.http.client import AsyncHttpCollectionClient
from app.collectors.sources.permitted_jsonld import PermittedJsonLdSource


class _FixtureHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        if self.path == "/missing":
            self.send_response(404)
            self.end_headers()
            self.wfile.write(b"Not found")
            return

        jsonld = json.dumps(
            {
                "@context": "https://schema.org",
                "@type": "Product",
                "name": "Observatory Thermal Carafe",
                "brand": {"@type": "Brand", "name": "KettlerLab"},
                "sku": "KL-CAR-09",
                "gtin13": "4006381333931",
                "offers": {
                    "@type": "Offer",
                    "price": "64.50",
                    "priceCurrency": "EUR",
                    "availability": "https://schema.org/InStock",
                },
            }
        )
        # Inject JSON-LD dynamically via DOM script to verify real JS execution.
        html = f"""
        <!doctype html>
        <html>
          <head><title>Permitted Product Page</title></head>
          <body>
            <h1 id="title">Loading...</h1>
            <script>
              document.getElementById("title").textContent = "Observatory Thermal Carafe";
              const script = document.createElement("script");
              script.type = "application/ld+json";
              script.textContent = {json.dumps(jsonld)};
              document.head.appendChild(script);
            </script>
          </body>
        </html>
        """.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(html)))
        self.end_headers()
        self.wfile.write(html)

    def log_message(self, format: str, *args) -> None:
        return


@pytest.mark.asyncio
async def test_playwright_browser_lifecycle_extraction_and_error_handling() -> None:
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(_FixtureHandler))
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    browser_client = PlaywrightCollectionClient(
        headless=True,
        timeout_ms=15_000,
        user_agent="CompeteX-PlaywrightTest/0.2",
    )
    http_client = AsyncHttpCollectionClient(
        user_agent="CompeteX-PlaywrightTest/0.2",
        min_request_interval_seconds=0.0,
    )
    source = PermittedJsonLdSource()

    try:
        request = CollectionRequest(
            organization_id=uuid4(),
            job_id=uuid4(),
            country_code="DE",
            currency_code="EUR",
            collection_method=CollectionMethod.BROWSER,
            target_url=f"http://127.0.0.1:{port}/product",
            max_items=5,
        )
        result = await source.collect(
            request,
            http_client=http_client,
            browser_client=browser_client,
        )
        assert len(result.products) == 1
        product = result.products[0]
        assert product.title == "Observatory Thermal Carafe"
        assert product.brand == "KettlerLab"
        assert product.sku == "KL-CAR-09"
        assert len(product.prices) == 1
        assert product.prices[0].raw_price == "64.50"
        assert product.prices[0].currency_code == "EUR"

        with pytest.raises(BrowserCollectionError) as exc_info:
            await browser_client.fetch_page(f"http://127.0.0.1:{port}/missing")
        assert exc_info.value.code == "BROWSER_HTTP_404"
    finally:
        await browser_client.close()
        server.shutdown()
        server.server_close()
