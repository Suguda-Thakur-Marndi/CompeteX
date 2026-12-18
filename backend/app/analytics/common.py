"""Shared deterministic helpers for Phase 4 analytics services."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.agent_research import MatchValidationStatus, ProductMatchResult, QAStatus
from app.models.connector import ProductMatchReview
from app.models.product import Product


def ensure_utc(dt: datetime | None) -> datetime | None:
    """Normalize any datetime instance into timezone-aware UTC."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def classify_freshness(
    observed_at: datetime | None,
    *,
    stale_days: int = 30,
    now: datetime | None = None,
) -> str:
    """Classify observation freshness into 'fresh', 'aging', 'stale', or 'unknown'."""
    if observed_at is None:
        return "unknown"
    ref_now = ensure_utc(now) or datetime.now(UTC)
    obs_utc = ensure_utc(observed_at)
    assert obs_utc is not None
    age = ref_now - obs_utc
    if age <= timedelta(days=7):
        return "fresh"
    if age <= timedelta(days=max(1, stale_days)):
        return "aging"
    return "stale"


def decimal_mean(values: list[Decimal]) -> Decimal:
    """Compute quantized Decimal arithmetic mean."""
    if not values:
        return Decimal("0.0000")
    total = sum(values, Decimal("0"))
    return (total / Decimal(len(values))).quantize(Decimal("0.0001"))


def decimal_median(values: list[Decimal]) -> Decimal:
    """Compute exact Decimal median quantized to 4 decimal places."""
    if not values:
        return Decimal("0.0000")
    ordered = sorted(values)
    n = len(ordered)
    mid = n // 2
    if n % 2 == 1:
        return ordered[mid].quantize(Decimal("0.0001"))
    return ((ordered[mid - 1] + ordered[mid]) / Decimal("2")).quantize(Decimal("0.0001"))


async def build_validated_match_groups(
    session: AsyncSession,
    organization_id: UUID,
) -> dict[UUID, str]:
    """Build connected equivalence group keys from validated ProductMatchResult edges."""
    stmt = select(ProductMatchResult).where(
        ProductMatchResult.organization_id == organization_id,
        ProductMatchResult.validation_status == MatchValidationStatus.MATCHED.value,
        ProductMatchResult.qa_status != QAStatus.REJECTED.value,
    )
    rows = list((await session.execute(stmt)).scalars().all())
    review_stmt = select(ProductMatchReview).where(
        ProductMatchReview.organization_id == organization_id,
        ProductMatchReview.review_status == "approved",
        ProductMatchReview.classification.in_(("EXACT_MATCH", "STRONG_MATCH", "POSSIBLE_MATCH")),
    )
    approved_reviews = list((await session.execute(review_stmt)).scalars().all())
    if not rows and not approved_reviews:
        return {}

    adj: dict[UUID, set[UUID]] = defaultdict(set)
    for row in rows:
        adj[row.primary_product_id].add(row.matched_product_id)
        adj[row.matched_product_id].add(row.primary_product_id)
    for rev in approved_reviews:
        adj[rev.primary_product_id].add(rev.candidate_product_id)
        adj[rev.candidate_product_id].add(rev.primary_product_id)

    visited: set[UUID] = set()
    product_to_group: dict[UUID, str] = {}
    for start in sorted(adj.keys(), key=str):
        if start in visited:
            continue
        component: list[UUID] = []
        stack = [start]
        visited.add(start)
        while stack:
            node = stack.pop()
            component.append(node)
            for nxt in adj[node]:
                if nxt not in visited:
                    visited.add(nxt)
                    stack.append(nxt)
        group_key = f"match:{min(component, key=str)}"
        for pid in component:
            product_to_group[pid] = group_key
    return product_to_group


def extract_product_rating(product: Product) -> tuple[Decimal | None, int | None]:
    """Extract numeric rating and rating count from Schema.org raw_attributes if present."""
    raw = product.raw_attributes if isinstance(product.raw_attributes, dict) else {}
    agg = raw.get("aggregateRating")
    if isinstance(agg, dict):
        rating_val = _to_decimal(agg.get("ratingValue"))
        count_val = _to_int(agg.get("reviewCount") or agg.get("ratingCount"))
        if rating_val is not None:
            return rating_val.quantize(Decimal("0.01")), count_val

    raw_reviews = raw.get("review")
    review_nodes = (
        raw_reviews
        if isinstance(raw_reviews, list)
        else ([raw_reviews] if isinstance(raw_reviews, dict) else [])
    )
    ratings: list[Decimal] = []
    for item in review_nodes:
        if not isinstance(item, dict):
            continue
        rating_obj = item.get("reviewRating")
        if isinstance(rating_obj, dict):
            r = _to_decimal(rating_obj.get("ratingValue"))
            if r is not None:
                ratings.append(r)
    if ratings:
        avg = (sum(ratings, Decimal("0")) / Decimal(len(ratings))).quantize(Decimal("0.01"))
        return avg, len(ratings)
    return None, None


def extract_warranty_info(product: Product) -> str | None:
    """Inspect specifications and raw Schema.org attributes for explicit warranty statements."""
    specs = product.specifications if isinstance(product.specifications, dict) else {}
    for key in ("warranty", "warranty_info", "warrantyDuration", "guarantee"):
        val = specs.get(key)
        if val is not None and str(val).strip():
            return str(val).strip()

    raw = product.raw_attributes if isinstance(product.raw_attributes, dict) else {}
    warranty = raw.get("warranty") or raw.get("warrantyPromise")
    if isinstance(warranty, dict):
        desc = warranty.get("description") or warranty.get("name")
        dur = warranty.get("durationOfWarranty")
        if isinstance(dur, dict) and dur.get("value"):
            unit = dur.get("unitCode") or ""
            return f"{dur['value']} {unit}".strip()
        if desc:
            return str(desc).strip()
    if isinstance(warranty, str) and warranty.strip():
        return warranty.strip()
    return None


def _to_decimal(value: Any) -> Decimal | None:
    if value is None:
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def _to_int(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None
