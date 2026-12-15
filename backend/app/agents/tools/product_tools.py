"""Controlled tools for reading collected products, competitors, and authorized reviews."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlparse
from uuid import UUID

from sqlalchemy import desc, select
from sqlalchemy.orm import selectinload

from app.agents.tools.context import AgentToolContext
from app.models.competitor import Competitor
from app.models.product import Product
from app.repositories.collection import ResearchSourceRepository


async def read_product_observations(
    ctx: AgentToolContext,
    *,
    product_ids: list[str] | None = None,
    search: str | None = None,
    country_codes: list[str] | None = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    """Read tenant-scoped Phase 2 normalized Product records."""
    async with ctx.session_factory() as session:
        stmt = (
            select(Product)
            .options(
                selectinload(Product.market),
                selectinload(Product.source),
                selectinload(Product.competitor),
                selectinload(Product.variants),
            )
            .where(Product.organization_id == ctx.organization_id)
        )
        if product_ids:
            parsed_ids = [UUID(pid) for pid in product_ids]
            stmt = stmt.where(Product.id.in_(parsed_ids))
        if search:
            pattern = f"%{search.strip()}%"
            stmt = stmt.where(
                Product.title.ilike(pattern)
                | Product.brand.ilike(pattern)
                | Product.category.ilike(pattern)
            )
        stmt = stmt.order_by(desc(Product.collected_at)).limit(limit)
        products = list((await session.execute(stmt)).scalars().all())

    allowed_countries = {c.strip().upper() for c in country_codes} if country_codes else None
    results: list[dict[str, Any]] = []
    for product in products:
        country_code = product.market.country_code.upper() if product.market else None
        if allowed_countries and country_code and country_code not in allowed_countries:
            continue
        results.append(
            {
                "product_id": str(product.id),
                "external_id": product.external_id,
                "title": product.title,
                "brand": product.brand,
                "description": product.description,
                "model_number": product.model_number,
                "sku": product.sku,
                "gtin": product.gtin,
                "category": product.category,
                "country_code": country_code,
                "market_id": str(product.market_id) if product.market_id else None,
                "competitor_id": str(product.competitor_id) if product.competitor_id else None,
                "competitor_name": product.competitor.name if product.competitor else None,
                "competitor_domain": product.competitor.domain if product.competitor else None,
                "product_url": product.product_url,
                "source_url": product.source_url,
                "source_key": product.source.source_key if product.source else None,
                "image_urls": list(product.image_urls or []),
                "variants_count": len(product.variants or []),
                "specifications": dict(product.specifications or {}),
                "availability": product.availability,
                "collected_at": product.collected_at.isoformat(),
                "data_quality_status": product.data_quality_status,
            }
        )
    return results


async def read_observed_competitor_evidence(
    ctx: AgentToolContext,
    *,
    product_ids: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Extract deduplicated brand/store/merchant candidates grounded in collected records."""
    async with ctx.session_factory() as session:
        stmt = (
            select(Product)
            .options(
                selectinload(Product.competitor),
                selectinload(Product.market),
                selectinload(Product.source),
            )
            .where(Product.organization_id == ctx.organization_id)
        )
        if product_ids:
            stmt = stmt.where(Product.id.in_([UUID(pid) for pid in product_ids]))
        products = list((await session.execute(stmt)).scalars().all())

        comp_stmt = (
            select(Competitor)
            .options(selectinload(Competitor.market))
            .where(Competitor.organization_id == ctx.organization_id)
        )
        competitors = list((await session.execute(comp_stmt)).scalars().all())

    by_key: dict[str, dict[str, Any]] = {}

    for comp in competitors:
        key = comp.name.strip().lower()
        if not key:
            continue
        website_url = comp.website_url or (f"https://{comp.domain}" if comp.domain else None)
        entry = by_key.setdefault(
            key,
            {
                "name": comp.name.strip(),
                "competitor_id": str(comp.id),
                "competitor_type": "store" if comp.domain else "brand",
                "domain": comp.domain,
                "website_url": website_url,
                "market_id": str(comp.market_id) if comp.market_id else None,
                "country_codes": set(),
                "categories": set(),
                "evidence_urls": set(),
                "source_key": comp.source_key,
                "product_count": 0,
            },
        )
        if comp.market is not None:
            entry["country_codes"].add(comp.market.country_code.upper())

    for prod in products:
        country_code = prod.market.country_code.upper() if prod.market else None
        source_key = prod.source.source_key if prod.source else None
        parsed_domain = urlparse(prod.product_url).netloc.lower() or None

        candidates_for_product: list[tuple[str, str, str | None, str | None, str | None]] = []
        if prod.competitor is not None:
            comp = prod.competitor
            website = comp.website_url or (f"https://{comp.domain}" if comp.domain else None)
            candidates_for_product.append(
                (
                    comp.name.strip(),
                    "store" if comp.domain else "brand",
                    comp.domain,
                    website,
                    str(comp.id),
                )
            )
        if prod.brand and prod.brand.strip():
            brand_name = prod.brand.strip()
            candidates_for_product.append((brand_name, "brand", None, None, None))

        for name, comp_type, domain, website_url, comp_id in candidates_for_product:
            key = name.lower()
            entry = by_key.setdefault(
                key,
                {
                    "name": name,
                    "competitor_id": comp_id,
                    "competitor_type": comp_type,
                    "domain": domain or (parsed_domain if comp_type == "store" else None),
                    "website_url": website_url,
                    "market_id": str(prod.market_id) if prod.market_id else None,
                    "country_codes": set(),
                    "categories": set(),
                    "evidence_urls": set(),
                    "source_key": source_key,
                    "product_count": 0,
                },
            )
            if comp_id and not entry["competitor_id"]:
                entry["competitor_id"] = comp_id
            if domain and not entry["domain"]:
                entry["domain"] = domain
            if website_url and not entry["website_url"]:
                entry["website_url"] = website_url
            if country_code:
                entry["country_codes"].add(country_code)
            if prod.category:
                entry["categories"].add(prod.category)
            if prod.source_url:
                entry["evidence_urls"].add(prod.source_url)
            if prod.product_url:
                entry["evidence_urls"].add(prod.product_url)
            entry["product_count"] += 1

    observed: list[dict[str, Any]] = []
    for entry in by_key.values():
        if not entry["evidence_urls"]:
            continue
        observed.append(
            {
                "name": entry["name"],
                "competitor_id": entry["competitor_id"],
                "competitor_type": entry["competitor_type"],
                "domain": entry["domain"],
                "website_url": entry["website_url"],
                "market_id": entry["market_id"],
                "country_codes": sorted(entry["country_codes"]),
                "categories": sorted(entry["categories"]),
                "evidence_urls": sorted(entry["evidence_urls"]),
                "source_key": entry["source_key"],
                "product_count": entry["product_count"],
            }
        )
    observed.sort(key=lambda item: item["product_count"], reverse=True)
    return observed


async def retrieve_review_observations(
    ctx: AgentToolContext,
    *,
    product_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Read authorized review observations from collected Schema.org attributes if present."""
    async with ctx.session_factory() as session:
        sources = await ResearchSourceRepository(session).list_all()
        authorized_sources_checked = [src.source_key for src in sources if src.is_active]

        stmt = (
            select(Product)
            .options(selectinload(Product.source))
            .where(Product.organization_id == ctx.organization_id)
        )
        if product_ids:
            stmt = stmt.where(Product.id.in_([UUID(pid) for pid in product_ids]))
        products = list((await session.execute(stmt)).scalars().all())

    observations: list[dict[str, Any]] = []
    source_references: set[str] = set()
    ratings: list[float] = []

    for prod in products:
        raw = prod.raw_attributes if isinstance(prod.raw_attributes, dict) else {}
        source_key = prod.source.source_key if prod.source else "unknown"
        agg = raw.get("aggregateRating")
        agg_rating_val: float | None = None
        agg_count: int | None = None
        if isinstance(agg, dict):
            agg_rating_val = _to_float(agg.get("ratingValue"))
            agg_count = _to_int(agg.get("reviewCount") or agg.get("ratingCount"))
            if agg_rating_val is not None:
                ratings.append(agg_rating_val)

        raw_reviews = raw.get("review")
        review_nodes = (
            raw_reviews
            if isinstance(raw_reviews, list)
            else ([raw_reviews] if isinstance(raw_reviews, dict) else [])
        )

        if review_nodes:
            for item in review_nodes:
                if not isinstance(item, dict):
                    continue
                review_body = _clean_text(item.get("reviewBody") or item.get("description"))
                rating_obj = item.get("reviewRating")
                rating_val = (
                    _to_float(rating_obj.get("ratingValue"))
                    if isinstance(rating_obj, dict)
                    else None
                )
                if rating_val is not None:
                    ratings.append(rating_val)
                author_obj = item.get("author")
                author = (
                    _clean_text(author_obj.get("name"))
                    if isinstance(author_obj, dict)
                    else _clean_text(author_obj)
                )
                if review_body or rating_val is not None:
                    source_references.add(prod.source_url)
                    observations.append(
                        {
                            "product_id": str(prod.id),
                            "product_title": prod.title,
                            "source_key": source_key,
                            "source_url": prod.source_url,
                            "rating_value": rating_val,
                            "rating_count": agg_count,
                            "review_text": review_body,
                            "author": author,
                            "published_at": _clean_text(item.get("datePublished")),
                            "sentiment": _infer_sentiment_from_rating(rating_val),
                        }
                    )
        elif agg_rating_val is not None:
            source_references.add(prod.source_url)
            observations.append(
                {
                    "product_id": str(prod.id),
                    "product_title": prod.title,
                    "source_key": source_key,
                    "source_url": prod.source_url,
                    "rating_value": agg_rating_val,
                    "rating_count": agg_count,
                    "review_text": None,
                    "author": None,
                    "published_at": None,
                    "sentiment": _infer_sentiment_from_rating(agg_rating_val),
                }
            )

    if not observations:
        return {
            "available": False,
            "availability_status": "unavailable",
            "unavailable_reason": (
                "No authorized review source or embedded Schema.org review observations "
                "were present for the collected products."
            ),
            "authorized_sources_checked": authorized_sources_checked,
            "observations": [],
            "source_references": [],
            "average_rating": None,
        }

    avg_rating = round(sum(ratings) / len(ratings), 2) if ratings else None
    has_text = any(bool(obs.get("review_text")) for obs in observations)
    return {
        "available": True,
        "availability_status": "available" if has_text else "partial",
        "unavailable_reason": (
            None
            if has_text
            else (
                "Only aggregate rating counts were published by permitted sources; "
                "no review body texts were provided."
            )
        ),
        "authorized_sources_checked": authorized_sources_checked,
        "observations": observations,
        "source_references": sorted(source_references),
        "average_rating": avg_rating,
    }


def _to_float(value: Any) -> float | None:
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _to_int(value: Any) -> int | None:
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _clean_text(value: Any) -> str | None:
    if value is None:
        return None
    cleaned = str(value).strip()
    return cleaned or None


def _infer_sentiment_from_rating(rating: float | None) -> str:
    if rating is None:
        return "unknown"
    if rating >= 4.0:
        return "positive"
    if rating >= 3.0:
        return "neutral"
    return "negative"
