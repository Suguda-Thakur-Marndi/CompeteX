"""Reproducible Phase 7 baseline builder grounded in Phase 4, Phase 5, and Phase 6 records."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.analytics.common import (
    build_validated_match_groups,
    classify_freshness,
    decimal_median,
    ensure_utc,
)
from app.analytics.currency_conversion import CurrencyConversionEngine, FallbackPolicy
from app.analytics.fx_provider import BaseExchangeRateProvider
from app.models.agent_research import MatchValidationStatus, ProductMatchResult, QAStatus
from app.models.market import Market
from app.models.monitoring import DetectedChange
from app.models.price_observation import PriceObservation
from app.models.product import Product
from app.simulation.evidence import build_simulation_evidence
from app.simulation.schemas import SimulationBaselineOut, SimulationFxRecord


def _fx_record_from_conversion(conv: Any, *, label: str) -> SimulationFxRecord:
    return SimulationFxRecord(
        original_amount=str(conv.original_amount),
        original_currency=conv.original_currency,
        target_currency=conv.target_currency,
        converted_amount=str(conv.converted_amount) if conv.converted_amount is not None else None,
        exchange_rate=str(conv.exchange_rate) if conv.exchange_rate is not None else None,
        observation_date=conv.observation_date,
        rate_timestamp=conv.rate_timestamp,
        fx_source=conv.fx_source,
        rate_type=conv.rate_type,
        provider_key=conv.provider_key,
        api_version=conv.api_version,
        conversion_status=conv.conversion_status,
        fallback_applied=conv.fallback_applied,
        fallback_policy=conv.fallback_policy,
        fallback_reason=conv.fallback_reason,
        unavailable_reason=conv.unavailable_reason,
        label=label,
    )


class SimulationBaselineBuilder:
    """Constructs immutable, attributed baseline snapshots from verified stored intelligence."""

    def __init__(
        self,
        *,
        fx_provider: BaseExchangeRateProvider,
        stale_days: int = 30,
    ) -> None:
        self.fx_provider = fx_provider
        self.stale_days = stale_days

    async def build(
        self,
        session: AsyncSession,
        *,
        organization_id: UUID,
        product_id: UUID | None = None,
        market_id: UUID | None = None,
        competitor_id: UUID | None = None,
        target_currency: str | None = None,
        effective_date: date | None = None,
        fx_fallback_policy: FallbackPolicy = "strict",
    ) -> tuple[SimulationBaselineOut, list[SimulationFxRecord]]:
        """Query persisted products, prices, matches, monitoring changes, and historical FX."""
        now = datetime.now(UTC)
        conversion_engine = CurrencyConversionEngine(
            fx_provider=self.fx_provider,
            fallback_policy=fx_fallback_policy,
        )
        fx_records: list[SimulationFxRecord] = []
        missing_fields: list[str] = []
        limitations: list[str] = []

        target_market: Market | None = None
        if market_id is not None:
            target_market = await session.get(Market, market_id)

        prod_stmt = (
            select(Product)
            .options(
                selectinload(Product.competitor),
                selectinload(Product.market),
                selectinload(Product.source),
                selectinload(Product.variants),
            )
            .where(Product.organization_id == organization_id)
            .order_by(desc(Product.collected_at))
        )
        all_products = list((await session.execute(prod_stmt)).scalars().all())
        prod_by_id = {p.id: p for p in all_products}

        primary_product: Product | None = prod_by_id.get(product_id) if product_id else None
        if product_id is not None and primary_product is None:
            missing_fields.append("product_not_found_in_organization")
        if primary_product is None and not all_products:
            missing_fields.append("no_collected_products")

        match_groups = await build_validated_match_groups(session, organization_id)
        match_rows = list(
            (
                await session.execute(
                    select(ProductMatchResult).where(
                        ProductMatchResult.organization_id == organization_id,
                        ProductMatchResult.validation_status == MatchValidationStatus.MATCHED.value,
                        ProductMatchResult.qa_status != QAStatus.REJECTED.value,
                    )
                )
            )
            .scalars()
            .all()
        )

        # Load recent verified monitoring changes (Phase 5)
        chg_stmt = select(DetectedChange).where(
            DetectedChange.organization_id == organization_id,
            DetectedChange.verification_status == "verified",
            DetectedChange.detected_at >= now - timedelta(days=self.stale_days),
        )
        if primary_product is not None:
            chg_stmt = chg_stmt.where(DetectedChange.product_id == primary_product.id)
        recent_changes = list((await session.execute(chg_stmt)).scalars().all())

        # Load latest PriceObservation per product in organization
        obs_stmt = (
            select(PriceObservation)
            .where(PriceObservation.organization_id == organization_id)
            .order_by(desc(PriceObservation.observed_at), desc(PriceObservation.created_at))
        )
        all_obs = list((await session.execute(obs_stmt)).scalars().all())
        latest_obs_by_prod: dict[UUID, PriceObservation] = {}
        for obs in all_obs:
            if obs.product_id not in latest_obs_by_prod:
                latest_obs_by_prod[obs.product_id] = obs

        primary_obs = (
            latest_obs_by_prod.get(primary_product.id) if primary_product is not None else None
        )
        eff_currency = (
            target_currency.upper()
            if target_currency
            else (
                target_market.currency_code.upper()
                if target_market is not None
                else (primary_obs.currency_code.upper() if primary_obs else None)
            )
        )

        observed_price_target: Decimal | None = None
        if primary_obs is not None:
            obs_ts = ensure_utc(primary_obs.observed_at)
            obs_date = obs_ts.date() if obs_ts is not None else effective_date
            if eff_currency:
                conv = await conversion_engine.convert(
                    amount=primary_obs.price_amount,
                    from_currency=primary_obs.currency_code,
                    to_currency=eff_currency,
                    observation_date=obs_date,
                    fallback_policy=fx_fallback_policy,
                )
                bl_label = primary_product.title if primary_product else "product"
                fx_records.append(
                    _fx_record_from_conversion(
                        conv,
                        label=f"Baseline price ({bl_label})",
                    )
                )
                if conv.converted_amount is not None:
                    observed_price_target = conv.converted_amount
                elif conv.unavailable_reason:
                    limitations.append(conv.unavailable_reason)
            else:
                observed_price_target = primary_obs.price_amount
        elif primary_product is not None:
            missing_fields.append("observed_price")
            limitations.append(
                "Selected product has no recorded PriceObservation; price-based results "
                "depend on user baseline input."
            )

        # Peer cohort: prefer validated ProductMatchResult group; fallback flagged clearly
        peer_candidates: list[Product] = []
        is_validated_match = False
        match_confidence: float | None = None

        if primary_product is not None:
            group_key = match_groups.get(primary_product.id)
            if group_key:
                is_validated_match = True
                peer_candidates = [
                    p
                    for p in all_products
                    if p.id != primary_product.id and match_groups.get(p.id) == group_key
                ]
                rel_confs = [
                    float(m.confidence_score)
                    for m in match_rows
                    if primary_product.id in (m.primary_product_id, m.matched_product_id)
                ]
                if rel_confs:
                    match_confidence = round(min(rel_confs), 3)
            elif competitor_id is not None:
                peer_candidates = [
                    p
                    for p in all_products
                    if p.competitor_id == competitor_id and p.id != primary_product.id
                ]
            elif target_market is not None:
                peer_candidates = [
                    p
                    for p in all_products
                    if p.market_id == target_market.id and p.id != primary_product.id
                ]
            elif primary_product.category:
                peer_candidates = [
                    p
                    for p in all_products
                    if p.id != primary_product.id
                    and p.category
                    and p.category.strip().lower() == primary_product.category.strip().lower()
                ]
        elif competitor_id is not None:
            peer_candidates = [p for p in all_products if p.competitor_id == competitor_id]
        elif target_market is not None:
            peer_candidates = [p for p in all_products if p.market_id == target_market.id]
        else:
            peer_candidates = list(all_products[:25])

        if peer_candidates and not is_validated_match:
            limitations.append(
                "Peer cohort relies on category/market grouping rather than GTIN/SKU-verified "
                "ProductMatchResult."
            )

        peer_prices: list[Decimal] = []
        peer_items: list[dict[str, Any]] = []
        peer_obs_list: list[PriceObservation] = []
        for peer in peer_candidates[:20]:
            p_obs = latest_obs_by_prod.get(peer.id)
            converted_peer_price: Decimal | None = None
            if p_obs is not None:
                peer_obs_list.append(p_obs)
                if eff_currency is None:
                    eff_currency = p_obs.currency_code.upper()
                p_ts = ensure_utc(p_obs.observed_at)
                p_date = p_ts.date() if p_ts is not None else effective_date
                target_for_peer = eff_currency
                conv = await conversion_engine.convert(
                    amount=p_obs.price_amount,
                    from_currency=p_obs.currency_code,
                    to_currency=target_for_peer,
                    observation_date=p_date,
                    fallback_policy=fx_fallback_policy,
                )
                if p_obs.currency_code.upper() != target_for_peer.upper():
                    fx_records.append(
                        _fx_record_from_conversion(conv, label=f"Peer: {peer.title[:48]}")
                    )
                if conv.converted_amount is not None:
                    converted_peer_price = conv.converted_amount
                    peer_prices.append(conv.converted_amount)
            peer_items.append(
                {
                    "product_id": str(peer.id),
                    "title": peer.title,
                    "competitor_id": str(peer.competitor_id) if peer.competitor_id else None,
                    "competitor_name": peer.competitor.name if peer.competitor else None,
                    "availability": (p_obs.availability if p_obs else peer.availability)
                    or "unknown",
                    "observed_price": str(p_obs.price_amount) if p_obs else None,
                    "currency_code": p_obs.currency_code if p_obs else None,
                    "converted_price": str(converted_peer_price)
                    if converted_peer_price is not None
                    else None,
                    "is_discounted": bool(p_obs.is_discounted) if p_obs else False,
                    "specifications": peer.specifications or {},
                }
            )

        observed_at = (
            ensure_utc(primary_obs.observed_at)
            if primary_obs
            else (ensure_utc(primary_product.collected_at) if primary_product else None)
        )
        freshness = classify_freshness(observed_at, stale_days=self.stale_days, now=now)

        evidence_products = ([primary_product] if primary_product else []) + peer_candidates[:10]
        evidence_obs = ([primary_obs] if primary_obs else []) + peer_obs_list[:15]
        evidence_refs = build_simulation_evidence(
            products=evidence_products, observations=evidence_obs
        )

        observed_features: dict[str, Any] = {}
        if primary_product is not None:
            observed_features = dict(primary_product.specifications or {})
            if primary_product.brand:
                observed_features.setdefault("brand", primary_product.brand)
            if primary_product.availability:
                observed_features.setdefault("availability", primary_product.availability)

        baseline = SimulationBaselineOut(
            product_id=str(primary_product.id) if primary_product else None,
            product_title=primary_product.title if primary_product else None,
            competitor_id=(
                str(competitor_id)
                if competitor_id
                else (
                    str(primary_product.competitor_id)
                    if primary_product and primary_product.competitor_id
                    else None
                )
            ),
            competitor_name=(
                primary_product.competitor.name
                if primary_product and primary_product.competitor
                else (
                    peer_candidates[0].competitor.name
                    if competitor_id and peer_candidates and peer_candidates[0].competitor
                    else None
                )
            ),
            market_id=(
                str(target_market.id)
                if target_market
                else (
                    str(primary_product.market_id)
                    if primary_product and primary_product.market_id
                    else None
                )
            ),
            market_country_code=(
                target_market.country_code
                if target_market
                else (
                    primary_product.market.country_code
                    if primary_product and primary_product.market
                    else None
                )
            ),
            market_currency_code=(
                target_market.currency_code
                if target_market
                else (
                    primary_product.market.currency_code
                    if primary_product and primary_product.market
                    else None
                )
            ),
            observed_price=str(primary_obs.price_amount) if primary_obs else None,
            observed_currency=primary_obs.currency_code.upper() if primary_obs else None,
            observed_price_target_currency=(
                str(observed_price_target) if observed_price_target is not None else None
            ),
            target_currency=eff_currency,
            observed_at=observed_at,
            data_freshness=freshness,
            validated_peer_count=len(peer_prices),
            peer_min_price=str(min(peer_prices)) if peer_prices else None,
            peer_median_price=str(decimal_median(peer_prices)) if peer_prices else None,
            peer_max_price=str(max(peer_prices)) if peer_prices else None,
            peer_currency=eff_currency,
            peer_products=peer_items,
            observed_features=observed_features,
            recent_changes_count=len(recent_changes),
            match_confidence=match_confidence,
            is_validated_match=is_validated_match,
            missing_fields=list(dict.fromkeys(missing_fields)),
            limitations=list(dict.fromkeys(limitations)),
            evidence_refs=evidence_refs,
        )
        return baseline, fx_records
