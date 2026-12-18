"""Deterministic Review Sentiment, Topic Classification, and Trend Analytics service."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.analytics.common import ensure_utc
from app.models.connector import ReviewObservation
from app.models.product import Product

TOPIC_PATTERNS: dict[str, tuple[str, tuple[str, ...]]] = {
    "battery_life": ("Battery Life", ("battery", "charging", "charge", "runtime", "drain")),
    "build_quality": (
        "Build Quality",
        ("build quality", "material", "plastic", "metal", "sturdy", "flimsy", "finish", "glass"),
    ),
    "pricing": ("Pricing & Value", ("price", "expensive", "cheap", "overpriced", "worth", "value")),
    "performance": (
        "Performance & Effectiveness",
        (
            "performance",
            "fast",
            "slow",
            "lag",
            "powerful",
            "aroma",
            "taste",
            "freshness",
            "effective",
        ),
    ),
    "customer_support": (
        "Customer Support & Warranty",
        ("support", "customer service", "refund", "warranty", "return", "replacement"),
    ),
    "delivery": ("Delivery & Shipping", ("delivery", "shipping", "arrived", "late", "courier")),
    "packaging": (
        "Packaging & Seal",
        ("packaging", "box", "seal", "leaked", "damaged box", "wrapper"),
    ),
    "durability": (
        "Product Durability",
        ("durable", "durability", "broke", "broken", "crack", "worn", "lasted", "lifespan"),
    ),
}

_FEATURE_REQUEST_RE = re.compile(
    r"\b(wish|would be better|missing|should have|needs a|lack of|hope they add)\b",
    re.I,
)

REVIEW_METHODOLOGY = (
    "Review statistics analyze ONLY verified reviews and Schema.org aggregateRating blocks "
    "persisted from authorized sources. Topic classifications and feature requests use transparent "
    "keyword matching over review bodies. Synthetic reviews are never fabricated."
)


class ReviewAnalyticsService:
    """Deterministic review sentiment, topics, trend timeline, and competitor comparisons."""

    async def compute_review_analytics(
        self,
        session: AsyncSession,
        *,
        organization_id: UUID,
        country_code: str | None = None,
        competitor_id: UUID | None = None,
        product_id: UUID | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        norm_country = country_code.strip().upper() if country_code else None
        dt_from = ensure_utc(date_from)
        dt_to = ensure_utc(date_to)

        stmt = (
            select(Product)
            .options(
                selectinload(Product.competitor),
                selectinload(Product.market),
                selectinload(Product.source),
            )
            .where(Product.organization_id == organization_id)
        )
        if competitor_id is not None:
            stmt = stmt.where(Product.competitor_id == competitor_id)
        if product_id is not None:
            stmt = stmt.where(Product.id == product_id)
        products = list((await session.execute(stmt)).scalars().all())
        if norm_country:
            products = [
                p
                for p in products
                if p.market and p.market.country_code.strip().upper() == norm_country
            ]

        observations: list[dict[str, Any]] = []
        ratings: list[float] = []
        rating_hist = {"1": 0, "2": 0, "3": 0, "4": 0, "5": 0}
        sentiment_dist = {"positive": 0, "neutral": 0, "negative": 0, "unknown": 0}
        topic_stats: dict[str, dict[str, Any]] = {}
        trend_buckets: dict[str, dict[str, Any]] = {}
        competitor_stats: dict[str, dict[str, Any]] = {}
        feature_requests: list[dict[str, Any]] = []
        sources_checked = sorted(
            {p.source.source_key for p in products if p.source and p.source.source_key}
        )

        collected_pairs: list[tuple[str, str, dict[str, Any]]] = []
        for prod in products:
            raw = prod.raw_attributes if isinstance(prod.raw_attributes, dict) else {}
            source_key = prod.source.source_key if prod.source else "unknown"
            comp_name = prod.competitor.name if prod.competitor else (prod.brand or "Unattributed")
            comp_key = str(prod.competitor_id) if prod.competitor_id else f"name:{comp_name}"

            agg = raw.get("aggregateRating")
            agg_rating = _to_float(agg.get("ratingValue")) if isinstance(agg, dict) else None
            agg_count = (
                _to_int(agg.get("reviewCount") or agg.get("ratingCount"))
                if isinstance(agg, dict)
                else None
            )

            raw_reviews = raw.get("review")
            review_nodes = (
                raw_reviews
                if isinstance(raw_reviews, list)
                else ([raw_reviews] if isinstance(raw_reviews, dict) else [])
            )

            extracted_items: list[dict[str, Any]] = []
            for item in review_nodes:
                if not isinstance(item, dict):
                    continue
                body = _clean_text(item.get("reviewBody") or item.get("description"))
                r_obj = item.get("reviewRating")
                r_val = _to_float(r_obj.get("ratingValue")) if isinstance(r_obj, dict) else None
                pub_raw = _clean_text(item.get("datePublished"))
                obs_dt = _parse_review_date(pub_raw) or ensure_utc(prod.collected_at)
                if dt_from and obs_dt and obs_dt < dt_from:
                    continue
                if dt_to and obs_dt and obs_dt > dt_to:
                    continue
                if body or r_val is not None:
                    author_obj = item.get("author")
                    author = (
                        _clean_text(author_obj.get("name"))
                        if isinstance(author_obj, dict)
                        else _clean_text(author_obj)
                    )
                    extracted_items.append(
                        {
                            "product_id": str(prod.id),
                            "product_title": prod.title,
                            "competitor_id": str(prod.competitor_id)
                            if prod.competitor_id
                            else None,
                            "competitor_name": comp_name,
                            "country_code": prod.market.country_code if prod.market else None,
                            "source_key": source_key,
                            "source_url": prod.source_url,
                            "rating_value": r_val,
                            "review_text": body,
                            "author": author,
                            "published_at": pub_raw or (obs_dt.isoformat() if obs_dt else None),
                            "bucket_day": obs_dt.strftime("%Y-%m-%d") if obs_dt else "unknown",
                            "sentiment": _infer_sentiment(r_val, body),
                        }
                    )

            if not extracted_items and agg_rating is not None:
                obs_dt = ensure_utc(prod.collected_at)
                if not (
                    (dt_from and obs_dt and obs_dt < dt_from)
                    or (dt_to and obs_dt and obs_dt > dt_to)
                ):
                    extracted_items.append(
                        {
                            "product_id": str(prod.id),
                            "product_title": prod.title,
                            "competitor_id": str(prod.competitor_id)
                            if prod.competitor_id
                            else None,
                            "competitor_name": comp_name,
                            "country_code": prod.market.country_code if prod.market else None,
                            "source_key": source_key,
                            "source_url": prod.source_url,
                            "rating_value": agg_rating,
                            "rating_count": agg_count,
                            "review_text": None,
                            "author": None,
                            "published_at": obs_dt.isoformat() if obs_dt else None,
                            "bucket_day": obs_dt.strftime("%Y-%m-%d") if obs_dt else "unknown",
                            "sentiment": _infer_sentiment(agg_rating, None),
                        }
                    )

            for obs in extracted_items:
                collected_pairs.append((comp_key, comp_name, obs))

        # Include Phase 8 permitted review_observations cleanly while enforcing text permissions
        rev_stmt = select(ReviewObservation).where(
            ReviewObservation.organization_id == organization_id
        )
        if product_id is not None:
            rev_stmt = rev_stmt.where(ReviewObservation.product_id == product_id)
        prod_lookup = {p.id: p for p in products}
        for rev_row in (await session.execute(rev_stmt)).scalars().all():
            obs_dt = ensure_utc(rev_row.reviewed_at) or ensure_utc(rev_row.created_at)
            if dt_from and obs_dt and obs_dt < dt_from:
                continue
            if dt_to and obs_dt and obs_dt > dt_to:
                continue
            linked_prod = prod_lookup.get(rev_row.product_id) if rev_row.product_id else None
            c_name = (
                linked_prod.competitor.name
                if linked_prod and linked_prod.competitor
                else (
                    linked_prod.brand
                    if linked_prod and linked_prod.brand
                    else "Licensed Review Source"
                )
            )
            c_key = (
                str(linked_prod.competitor_id)
                if linked_prod and linked_prod.competitor_id
                else f"source:{rev_row.source_id}"
            )
            scale_max = float(rev_row.rating_scale_max or 5) or 5.0
            raw_rating = float(rev_row.rating) if rev_row.rating is not None else None
            norm_rating = (
                round((raw_rating / scale_max) * 5.0, 2)
                if raw_rating is not None and scale_max != 5.0
                else raw_rating
            )
            rev_text = rev_row.review_text if rev_row.text_access_permitted else None
            collected_pairs.append(
                (
                    c_key,
                    c_name,
                    {
                        "product_id": str(rev_row.product_id)
                        if rev_row.product_id
                        else str(rev_row.id),
                        "product_title": linked_prod.title
                        if linked_prod
                        else "Merchant Service Review",
                        "competitor_id": str(linked_prod.competitor_id)
                        if linked_prod and linked_prod.competitor_id
                        else None,
                        "competitor_name": c_name,
                        "country_code": linked_prod.market.country_code
                        if linked_prod and linked_prod.market
                        else None,
                        "source_key": linked_prod.source.source_key
                        if linked_prod and linked_prod.source
                        else "review_provider",
                        "source_url": rev_row.source_url,
                        "rating_value": norm_rating,
                        "rating_count": rev_row.aggregate_review_count,
                        "review_text": rev_text,
                        "author": None,
                        "published_at": obs_dt.isoformat() if obs_dt else None,
                        "bucket_day": obs_dt.strftime("%Y-%m-%d") if obs_dt else "unknown",
                        "sentiment": _infer_sentiment(norm_rating, rev_text),
                    },
                )
            )

        for comp_key, comp_name, obs in collected_pairs:
            observations.append(obs)
            sent = obs["sentiment"]
            sentiment_dist[sent] = sentiment_dist.get(sent, 0) + 1

            r_val = obs.get("rating_value")
            if r_val is not None:
                ratings.append(r_val)
                star_key = str(max(1, min(5, round(r_val))))
                rating_hist[star_key] += 1

            day = obs["bucket_day"]
            t_bucket = trend_buckets.setdefault(
                day,
                {"date": day, "positive": 0, "neutral": 0, "negative": 0, "total": 0},
            )
            t_bucket["total"] += 1
            if sent in ("positive", "neutral", "negative"):
                t_bucket[sent] += 1

            c_entry = competitor_stats.setdefault(
                comp_key,
                {
                    "competitor_id": obs["competitor_id"],
                    "competitor_name": comp_name,
                    "review_count": 0,
                    "ratings": [],
                    "positive": 0,
                    "neutral": 0,
                    "negative": 0,
                },
            )
            c_entry["review_count"] += 1
            if r_val is not None:
                c_entry["ratings"].append(r_val)
            if sent in ("positive", "neutral", "negative"):
                c_entry[sent] += 1

            text = obs.get("review_text") or ""
            if text:
                lowered = text.lower()
                is_req = bool(_FEATURE_REQUEST_RE.search(lowered))
                if is_req:
                    feature_requests.append(
                        {
                            "product_id": obs["product_id"],
                            "product_title": obs["product_title"],
                            "excerpt": text[:280],
                            "source_url": obs["source_url"],
                        }
                    )
                matched_keys = [
                    t_key
                    for t_key, (_, keywords) in TOPIC_PATTERNS.items()
                    if any(kw in lowered for kw in keywords)
                ]
                for t_key in matched_keys:
                    label, _ = TOPIC_PATTERNS[t_key]
                    ts = topic_stats.setdefault(
                        t_key,
                        {
                            "topic_key": t_key,
                            "topic_label": label,
                            "mention_count": 0,
                            "positive_count": 0,
                            "neutral_count": 0,
                            "negative_count": 0,
                            "feature_request_count": 0,
                            "ratings": [],
                            "sample_excerpts": [],
                            "source_urls": set(),
                            "product_ids": set(),
                            "competitor_ids": set(),
                        },
                    )
                    ts["mention_count"] += 1
                    if sent in ("positive", "neutral", "negative"):
                        ts[f"{sent}_count"] += 1
                    if is_req:
                        ts["feature_request_count"] += 1
                    if r_val is not None:
                        ts["ratings"].append(r_val)
                    if len(ts["sample_excerpts"]) < 5:
                        ts["sample_excerpts"].append(text[:240])
                    ts["source_urls"].add(obs["source_url"])
                    ts["product_ids"].add(obs["product_id"])
                    if obs["competitor_id"]:
                        ts["competitor_ids"].add(obs["competitor_id"])

        has_text = any(bool(o.get("review_text")) for o in observations)
        if not observations:
            availability_status = "unavailable"
            unavailable_reason = (
                "No authorized customer review observations or aggregate ratings were present in "
                "the collected dataset."
            )
        elif not has_text:
            availability_status = "partial"
            unavailable_reason = (
                "Only aggregate numeric ratings were provided by sources; "
                "customer review text was not present."
            )
        else:
            availability_status = "available"
            unavailable_reason = None

        topics_list: list[dict[str, Any]] = []
        repeated_complaints: list[dict[str, Any]] = []
        for ts in topic_stats.values():
            avg_t_rating = (
                round(sum(ts["ratings"]) / len(ts["ratings"]), 2) if ts["ratings"] else None
            )
            is_complaint = ts["negative_count"] >= 2
            item = {
                "topic_key": ts["topic_key"],
                "topic_label": ts["topic_label"],
                "mention_count": ts["mention_count"],
                "positive_count": ts["positive_count"],
                "neutral_count": ts["neutral_count"],
                "negative_count": ts["negative_count"],
                "is_feature_request": ts["feature_request_count"] > 0,
                "is_repeated_complaint": is_complaint,
                "avg_rating": avg_t_rating,
                "sample_excerpts": ts["sample_excerpts"],
                "source_urls": sorted(ts["source_urls"]),
                "product_ids": sorted(ts["product_ids"]),
                "competitor_ids": sorted(ts["competitor_ids"]),
            }
            topics_list.append(item)
            if is_complaint:
                repeated_complaints.append(item)
        topics_list.sort(key=lambda t: (-t["mention_count"], t["topic_key"]))

        competitor_comparisons = [
            {
                "competitor_id": c["competitor_id"],
                "competitor_name": c["competitor_name"],
                "review_count": c["review_count"],
                "average_rating": (
                    round(sum(c["ratings"]) / len(c["ratings"]), 2) if c["ratings"] else None
                ),
                "positive_count": c["positive"],
                "neutral_count": c["neutral"],
                "negative_count": c["negative"],
            }
            for c in sorted(competitor_stats.values(), key=lambda x: -x["review_count"])
        ]

        avg_rating = round(sum(ratings) / len(ratings), 2) if ratings else None
        sentiment_trends = sorted(trend_buckets.values(), key=lambda b: b["date"])

        return {
            "availability_status": availability_status,
            "unavailable_reason": unavailable_reason,
            "authorized_sources_checked": sources_checked,
            "total_reviews": len(observations),
            "average_rating": avg_rating,
            "rating_distribution": rating_hist,
            "sentiment_distribution": sentiment_dist,
            "topics": topics_list,
            "repeated_complaints": repeated_complaints,
            "feature_requests": feature_requests[:25],
            "sentiment_trends": sentiment_trends,
            "competitor_comparisons": competitor_comparisons,
            "observations": observations[offset : offset + limit],
            "limit": limit,
            "offset": offset,
            "methodology": REVIEW_METHODOLOGY,
            "limitations": [
                (
                    f"Analyzed {len(observations)} collected observation(s) from "
                    f"{len(sources_checked)} source(s); sample does not represent all buyers."
                )
            ],
        }


def _to_float(val: Any) -> float | None:
    try:
        return float(val) if val is not None else None
    except (TypeError, ValueError):
        return None


def _to_int(val: Any) -> int | None:
    try:
        return int(val) if val is not None else None
    except (TypeError, ValueError):
        return None


def _clean_text(val: Any) -> str | None:
    if val is None:
        return None
    cleaned = str(val).strip()
    return cleaned or None


def _parse_review_date(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        cleaned = raw.strip().replace("Z", "+00:00")
        parsed = datetime.fromisoformat(cleaned)
        return ensure_utc(parsed)
    except ValueError:
        return None


def _infer_sentiment(rating: float | None, body: str | None) -> str:
    if rating is not None:
        if rating >= 4.0:
            return "positive"
        if rating >= 3.0:
            return "neutral"
        return "negative"
    if body:
        lowered = body.lower()
        neg_hits = sum(w in lowered for w in ("broken", "poor", "bad", "defective", "disappoint"))
        pos_hits = sum(w in lowered for w in ("great", "excellent", "love", "vibrant", "sturdy"))
        if neg_hits > pos_hits:
            return "negative"
        if pos_hits > neg_hits:
            return "positive"
        return "neutral"
    return "unknown"
