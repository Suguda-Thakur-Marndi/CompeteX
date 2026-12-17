"""Deterministic side-by-side Product Feature & Specification Comparison service."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.analytics.common import (
    build_validated_match_groups,
    ensure_utc,
    extract_product_rating,
    extract_warranty_info,
)
from app.analytics.currency_conversion import FallbackPolicy, apply_exchange_rate_quote
from app.analytics.fx_provider import BaseExchangeRateProvider
from app.models.price_observation import PriceObservation
from app.models.product import Product

COMPARISON_METHODOLOGY = (
    "Side-by-side comparisons align products strictly using validated ProductMatchResult "
    "equivalence groups (GTIN/SKU/model-verified) or caller-specified product_ids. Missing "
    "specification values are marked 'missing' directly rather than guessed or backfilled."
)


class ProductComparisonService:
    """Generates side-by-side feature, spec, variant, rating, and warranty matrices."""

    def __init__(
        self,
        *,
        fx_provider: BaseExchangeRateProvider,
        fallback_policy: FallbackPolicy = "strict",
    ) -> None:
        self.fx_provider = fx_provider
        self.fallback_policy: FallbackPolicy = fallback_policy

    async def compute_comparisons(
        self,
        session: AsyncSession,
        *,
        organization_id: UUID,
        product_ids: list[UUID] | None = None,
        country_code: str | None = None,
        target_currency: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> dict[str, Any]:
        norm_country = country_code.strip().upper() if country_code else None
        norm_target_curr = target_currency.strip().upper() if target_currency else None

        stmt = (
            select(Product)
            .options(
                selectinload(Product.variants),
                selectinload(Product.competitor),
                selectinload(Product.market),
                selectinload(Product.source),
            )
            .where(Product.organization_id == organization_id)
            .order_by(desc(Product.collected_at))
        )
        if product_ids:
            stmt = stmt.where(Product.id.in_(product_ids))

        products = list((await session.execute(stmt)).scalars().all())
        if norm_country and not product_ids:
            products = [
                p
                for p in products
                if p.market and p.market.country_code.strip().upper() == norm_country
            ]

        prod_by_id = {p.id: p for p in products}
        if not products:
            return {
                "total_count": 0,
                "limit": limit,
                "offset": offset,
                "comparisons": [],
                "methodology": COMPARISON_METHODOLOGY,
            }

        # Latest price per product
        price_stmt = (
            select(PriceObservation)
            .where(
                PriceObservation.organization_id == organization_id,
                PriceObservation.product_id.in_(list(prod_by_id.keys())),
            )
            .order_by(desc(PriceObservation.observed_at), desc(PriceObservation.created_at))
        )
        latest_price_by_prod: dict[UUID, PriceObservation] = {}
        for row in (await session.execute(price_stmt)).scalars().all():
            if row.product_id not in latest_price_by_prod:
                latest_price_by_prod[row.product_id] = row

        groups: list[tuple[str, str, list[Product]]] = []
        if product_ids:
            groups.append(("explicit:selection", "explicit_selection", products))
        else:
            match_map = await build_validated_match_groups(session, organization_id)
            by_group: dict[str, list[Product]] = defaultdict(list)
            for prod in products:
                gk = match_map.get(prod.id)
                if gk:
                    by_group[gk].append(prod)
            for gk, items in sorted(by_group.items()):
                if len(items) >= 2:
                    groups.append((gk, "validated_match", items))

        comparisons: list[dict[str, Any]] = []
        for comp_key, basis, group_products in groups:
            comparisons.append(
                await self._build_single_comparison(
                    comparison_key=comp_key,
                    comparison_basis=basis,
                    items=group_products,
                    latest_price_by_prod=latest_price_by_prod,
                    target_currency=norm_target_curr,
                )
            )

        total_count = len(comparisons)
        return {
            "total_count": total_count,
            "limit": limit,
            "offset": offset,
            "comparisons": comparisons[offset : offset + limit],
            "methodology": COMPARISON_METHODOLOGY,
        }

    async def _build_single_comparison(
        self,
        *,
        comparison_key: str,
        comparison_basis: str,
        items: list[Product],
        latest_price_by_prod: dict[UUID, PriceObservation],
        target_currency: str | None,
    ) -> dict[str, Any]:
        product_cards: list[dict[str, Any]] = []
        all_spec_keys: set[str] = set()
        norm_target_curr = target_currency.strip().upper() if target_currency else None

        for p in items:
            specs = dict(p.specifications or {})
            for k in specs:
                all_spec_keys.add(str(k))

            r_val, r_cnt = extract_product_rating(p)
            warranty = extract_warranty_info(p)
            features = _extract_features(p)
            lp = latest_price_by_prod.get(p.id)

            price_info: dict[str, Any] | None = None
            if lp is not None:
                curr = lp.currency_code.upper()
                obs_utc = ensure_utc(lp.observed_at)
                today_utc = datetime.now(UTC).date()
                converted: str | None = None
                converted_display: str | None = None
                fx_source: str | None = None
                fx_rate: str | None = None
                fx_ts: str | None = None
                fx_date: str | None = None
                fx_rate_type: str | None = None
                fx_provider_key: str | None = None
                conversion_status = "native"
                if norm_target_curr:
                    req_date: date | None = (
                        obs_utc.date() if (obs_utc and obs_utc.date() < today_utc) else None
                    )
                    q = await self.fx_provider.get_rate(
                        from_currency=curr,
                        to_currency=norm_target_curr,
                        observation_date=req_date,
                        fallback_policy=self.fallback_policy,
                    )
                    conv = apply_exchange_rate_quote(
                        amount=lp.price_amount,
                        from_currency=curr,
                        to_currency=norm_target_curr,
                        quote=q,
                        requested_date=req_date,
                        fallback_policy=self.fallback_policy,
                    )
                    conversion_status = conv.conversion_status
                    fx_source = conv.fx_source
                    fx_rate_type = conv.rate_type
                    fx_provider_key = conv.provider_key
                    fx_date = conv.observation_date.isoformat() if conv.observation_date else None
                    fx_ts = conv.rate_timestamp.isoformat() if conv.rate_timestamp else None
                    if (
                        conv.converted_amount_analytics is not None
                        and conv.exchange_rate is not None
                    ):
                        converted = str(conv.converted_amount_analytics)
                        converted_display = (
                            str(conv.converted_amount)
                            if conv.converted_amount is not None
                            else None
                        )
                        fx_rate = str(conv.exchange_rate)
                price_info = {
                    "price_amount": str(lp.price_amount.quantize(Decimal("0.0001"))),
                    "currency_code": curr,
                    "converted_price_amount": converted,
                    "converted_display_price": converted_display,
                    "target_currency": norm_target_curr,
                    "conversion_status": conversion_status,
                    "fx_source": fx_source,
                    "exchange_rate_used": fx_rate,
                    "exchange_rate_timestamp": fx_ts,
                    "exchange_rate_date": fx_date,
                    "fx_rate_type": fx_rate_type,
                    "fx_provider_key": fx_provider_key,
                    "observed_at": obs_utc.isoformat(),  # type: ignore[union-attr]
                }

            product_cards.append(
                {
                    "product_id": str(p.id),
                    "title": p.title,
                    "brand": p.brand,
                    "model_number": p.model_number,
                    "sku": p.sku,
                    "gtin": p.gtin,
                    "competitor_name": p.competitor.name if p.competitor else None,
                    "country_code": p.market.country_code if p.market else None,
                    "source_key": p.source.source_key if p.source else None,
                    "source_url": p.source_url,
                    "availability": p.availability,
                    "latest_price": price_info,
                    "avg_rating": str(r_val) if r_val is not None else None,
                    "rating_count": r_cnt,
                    "warranty_info": warranty,
                    "features": features,
                    "variants": [
                        {
                            "title": v.title,
                            "sku": v.sku,
                            "gtin": v.gtin,
                            "availability": v.availability,
                            "attributes": dict(v.attributes or {}),
                        }
                        for v in (p.variants or [])
                    ],
                    "specifications": specs,
                }
            )

        # Build aligned comparison matrix flagging missing specifications explicitly
        core_fields = [
            ("brand", "Brand"),
            ("model_number", "Model Number"),
            ("sku", "SKU"),
            ("gtin", "GTIN / EAN / UPC"),
            ("availability", "Availability"),
            ("warranty_info", "Warranty"),
            ("avg_rating", "Observed Rating"),
        ]
        attribute_rows: list[dict[str, Any]] = []
        shared_attributes: dict[str, Any] = {}
        differing_attributes: dict[str, Any] = {}
        missing_by_product: dict[str, list[str]] = {c["product_id"]: [] for c in product_cards}

        for field_key, label in core_fields:
            row_values = {c["product_id"]: c.get(field_key) for c in product_cards}
            status, non_missing = _classify_row_values(row_values)
            for pid, val in row_values.items():
                if val is None or str(val).strip() == "":
                    missing_by_product[pid].append(label)
            if status == "shared" and non_missing:
                shared_attributes[label] = non_missing[0]
            elif status == "differs":
                differing_attributes[label] = row_values
            attribute_rows.append(
                {
                    "attribute_key": field_key,
                    "label": label,
                    "status": status,
                    "values_by_product": {
                        pid: (val if val is not None else "missing")
                        for pid, val in row_values.items()
                    },
                }
            )

        for spec_key in sorted(all_spec_keys):
            row_values = {c["product_id"]: c["specifications"].get(spec_key) for c in product_cards}
            status, non_missing = _classify_row_values(row_values)
            for pid, val in row_values.items():
                if val is None or str(val).strip() == "":
                    missing_by_product[pid].append(spec_key)
            if status == "shared" and non_missing:
                shared_attributes[spec_key] = non_missing[0]
            elif status == "differs":
                differing_attributes[spec_key] = row_values
            attribute_rows.append(
                {
                    "attribute_key": f"spec:{spec_key}",
                    "label": spec_key,
                    "status": status,
                    "values_by_product": {
                        pid: (val if val is not None else "missing")
                        for pid, val in row_values.items()
                    },
                }
            )

        return {
            "comparison_key": comparison_key,
            "comparison_basis": comparison_basis,
            "title": f"{items[0].title} comparison ({len(items)} items)",
            "products": product_cards,
            "attribute_rows": attribute_rows,
            "shared_attributes": shared_attributes,
            "differing_attributes": differing_attributes,
            "missing_attributes_by_product": missing_by_product,
        }


def _extract_features(product: Product) -> list[str]:
    features: list[str] = []
    specs = product.specifications if isinstance(product.specifications, dict) else {}
    raw = product.raw_attributes if isinstance(product.raw_attributes, dict) else {}

    for candidate in (specs.get("features"), specs.get("tags"), raw.get("featureList")):
        if isinstance(candidate, list):
            for item in candidate:
                text = str(item).strip()
                if text and text not in features:
                    features.append(text)
        elif isinstance(candidate, str) and candidate.strip():
            for part in candidate.split(","):
                text = part.strip()
                if text and text not in features:
                    features.append(text)
    return features[:20]


def _classify_row_values(values: dict[str, Any]) -> tuple[str, list[Any]]:
    present = [v for v in values.values() if v is not None and str(v).strip() != ""]
    if not present:
        return "all_missing", []
    distinct = {str(v).strip().lower() for v in present}
    if len(present) < len(values):
        return ("partial_missing" if len(distinct) <= 1 else "differs"), present
    if len(distinct) == 1:
        return "shared", present
    return "differs", present
