"""Converts parsed HTML Schema.org structures into ExtractedProductCandidate records."""

from datetime import datetime
from urllib.parse import urlparse

from app.collectors.base import ExtractedPriceCandidate, ExtractedProductCandidate
from app.collectors.extraction.schema_extractor import ExtractedJsonLdProduct, SchemaExtractor


class ProductExtractor:
    """Builds candidate product and price entities from HTML/JSON-LD payloads."""

    def __init__(self, schema_extractor: SchemaExtractor | None = None) -> None:
        self.schema_extractor = schema_extractor or SchemaExtractor()

    def extract_from_html(
        self,
        html: str,
        *,
        page_url: str,
        source_key: str,
        country_code: str,
        collected_at: datetime,
    ) -> list[ExtractedProductCandidate]:
        """Extract product candidates from HTML containing JSON-LD or product OpenGraph."""
        parsed_items = self.schema_extractor.extract_products(html, page_url=page_url)
        candidates: list[ExtractedProductCandidate] = []
        parsed_domain = urlparse(page_url).netloc.lower() or None

        for idx, item in enumerate(parsed_items):
            if not item.title:
                continue
            candidates.append(
                self._to_candidate(
                    item,
                    index=idx,
                    page_url=page_url,
                    parsed_domain=parsed_domain,
                    source_key=source_key,
                    country_code=country_code,
                    collected_at=collected_at,
                )
            )
        return candidates

    @staticmethod
    def _to_candidate(
        item: ExtractedJsonLdProduct,
        *,
        index: int,
        page_url: str,
        parsed_domain: str | None,
        source_key: str,
        country_code: str,
        collected_at: datetime,
    ) -> ExtractedProductCandidate:
        external_id = item.gtin or item.sku or f"{item.product_url or page_url}#item-{index}"
        prices: list[ExtractedPriceCandidate] = []
        competitor_name: str | None = None

        for offer in item.offers:
            raw_price = offer.get("price")
            currency = offer.get("currency")
            seller_name = offer.get("seller_name")
            if seller_name and not competitor_name:
                competitor_name = seller_name

            if raw_price is not None and currency:
                prices.append(
                    ExtractedPriceCandidate(
                        raw_price=raw_price,
                        currency_code=str(currency),
                        source_url=str(offer.get("url") or page_url),
                        observed_at=collected_at,
                        country_code=country_code,
                        tax_included=None,
                        shipping_info=offer.get("shipping_info"),
                        availability=offer.get("availability") or item.availability,
                        competitor_name=seller_name,
                        competitor_domain=parsed_domain,
                    )
                )

        return ExtractedProductCandidate(
            external_id=external_id,
            title=item.title or "",
            product_url=item.product_url or page_url,
            source_key=source_key,
            country_code=country_code,
            source_url=page_url,
            collected_at=collected_at,
            brand=item.brand,
            description=item.description,
            image_urls=item.image_urls,
            category=item.category,
            model_number=item.model_number,
            sku=item.sku,
            gtin=item.gtin,
            specifications=item.specifications,
            availability=item.availability,
            prices=prices,
            competitor_name=competitor_name or item.brand,
            competitor_domain=parsed_domain,
            raw_attributes=item.raw_jsonld,
        )
