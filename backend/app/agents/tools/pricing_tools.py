"""Controlled tools for reading historical prices and detecting anomalies."""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import desc, select
from sqlalchemy.orm import selectinload

from app.agents.tools.context import AgentToolContext
from app.models.price_observation import PriceObservation
from app.models.product import Product


async def read_historical_prices(
    ctx: AgentToolContext,
    *,
    product_ids: list[str] | None = None,
    anomaly_threshold_pct: float = 20.0,
) -> dict[str, Any]:
    """Read tenant-scoped append-only PriceObservations preserving original currencies."""
    async with ctx.session_factory() as session:
        stmt = (
            select(PriceObservation)
            .options(
                selectinload(PriceObservation.product),
                selectinload(PriceObservation.market),
            )
            .where(PriceObservation.organization_id == ctx.organization_id)
        )
        if product_ids:
            stmt = stmt.where(PriceObservation.product_id.in_([UUID(pid) for pid in product_ids]))
        stmt = stmt.order_by(desc(PriceObservation.observed_at), desc(PriceObservation.created_at))
        rows = list((await session.execute(stmt)).scalars().all())

    if not rows:
        return {
            "snapshots": [],
            "anomalies": [],
            "currencies_observed": [],
            "total_observations": 0,
        }

    grouped: dict[tuple[UUID, str], list[PriceObservation]] = defaultdict(list)
    currencies: set[str] = set()
    for obs in rows:
        currencies.add(obs.currency_code)
        grouped[(obs.product_id, obs.currency_code)].append(obs)

    snapshots: list[dict[str, Any]] = []
    anomalies: list[dict[str, Any]] = []

    for (product_id, currency_code), series in grouped.items():
        # series is ordered newest -> oldest
        latest = series[0]
        product: Product | None = latest.product
        title = product.title if product else str(product_id)
        amounts = [obs.price_amount for obs in series]
        min_amt = min(amounts)
        max_amt = max(amounts)

        snapshots.append(
            {
                "price_observation_id": str(latest.id),
                "product_id": str(product_id),
                "product_title": title,
                "country_code": latest.market.country_code if latest.market else None,
                "currency_code": currency_code,
                "latest_price": str(latest.price_amount),
                "original_price": (
                    str(latest.original_price_amount)
                    if latest.original_price_amount is not None
                    else None
                ),
                "is_discounted": latest.is_discounted,
                "min_price": str(min_amt),
                "max_price": str(max_amt),
                "observation_count": len(series),
                "availability": latest.availability,
                "shipping_info": latest.shipping_info,
                "conversion_status": latest.conversion_status,
                "data_quality_status": latest.data_quality_status,
                "is_verified_market_price": latest.data_quality_status == "valid",
                "source_url": latest.source_url,
                "observed_at": latest.observed_at.isoformat(),
            }
        )

        # Detect unusual historical price changes in the exact same currency.
        if len(series) >= 2:
            previous = series[1]
            if previous.price_amount > Decimal("0"):
                diff = latest.price_amount - previous.price_amount
                pct = float((diff / previous.price_amount) * Decimal("100"))
                if abs(pct) >= anomaly_threshold_pct:
                    direction = "increase" if diff > 0 else "decrease"
                    anomalies.append(
                        {
                            "product_id": str(product_id),
                            "product_title": title,
                            "currency_code": currency_code,
                            "previous_price": str(previous.price_amount),
                            "latest_price": str(latest.price_amount),
                            "change_percent": round(pct, 2),
                            "direction": direction,
                            "observed_at": latest.observed_at.isoformat(),
                            "source_url": latest.source_url,
                            "explanation": (
                                f"Observed {abs(pct):.2f}% {direction} in {currency_code} "
                                f"from {previous.price_amount} to {latest.price_amount}."
                            ),
                        }
                    )

    return {
        "snapshots": snapshots,
        "anomalies": anomalies,
        "currencies_observed": sorted(currencies),
        "total_observations": len(rows),
    }
