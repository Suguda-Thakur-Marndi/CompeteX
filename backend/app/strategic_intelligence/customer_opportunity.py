"""Module E: Customer Needs & Opportunity Intelligence with honest insufficient-data handling."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.analytics.reviews import TOPIC_PATTERNS, ReviewAnalyticsService
from app.models.product import Product
from app.strategic_intelligence.confidence import compute_evidence_confidence
from app.strategic_intelligence.evidence import (
    dedup_evidence,
    parse_timestamp,
    redact_pii,
)
from app.strategic_intelligence.schemas import (
    CustomerNeedItem,
    CustomerNeedsReportOut,
    EvidenceItem,
)

CUSTOMER_NEEDS_METHODOLOGY = (
    "Aggregates collected authorized customer review text and ratings using deterministic "
    "keyword/topic rules across product quality, compatibility, shipping/fulfillment, packaging, "
    "battery, performance, support, pricing, and expectations vs reality. Strips potential author "
    "PII, enforces a minimum sample threshold, and returns explicit insufficient_data when lacking."
)

EXTENDED_NEED_KEYWORDS: dict[str, tuple[str, tuple[str, ...]]] = {
    "compatibility": (
        "Compatibility & Fit",
        (
            "compatible",
            "compatibility",
            "adapter",
            "connector",
            "fit",
            "fits",
            "works with",
            "doesn't fit",
            "incompatible",
        ),
    ),
    "shipping_fulfillment": (
        "Shipping & Fulfillment",
        (
            "shipping",
            "shipped",
            "delivery",
            "arrived late",
            "delayed",
            "courier",
            "damaged in transit",
        ),
    ),
    "expectations_vs_reality": (
        "Customer Expectations vs Listing",
        (
            "not as described",
            "smaller than",
            "larger than",
            "misleading",
            "expected",
            "looks cheap",
            "disappointed",
        ),
    ),
    **{k: v for k, v in TOPIC_PATTERNS.items() if k not in ("delivery",)},
}


class CustomerNeedsAnalyzer:
    """Deterministic review-need aggregator honoring PII boundaries and sample thresholds."""

    def __init__(
        self,
        *,
        min_reviews_threshold: int = 3,
        stale_days: int = 30,
    ) -> None:
        self.min_reviews_threshold = max(1, min_reviews_threshold)
        self.stale_days = stale_days
        self.review_service = ReviewAnalyticsService()

    async def analyze(
        self,
        session: AsyncSession,
        *,
        organization_id: UUID,
        products: list[Product],
        country_code: str | None = None,
        product_id: UUID | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        precomputed_reviews: dict[str, Any] | None = None,
    ) -> CustomerNeedsReportOut:
        """Analyze verified review observations and surface honest data-sufficiency state."""
        norm_country = country_code.strip().upper() if country_code else None
        review_data = precomputed_reviews or await self.review_service.compute_review_analytics(
            session,
            organization_id=organization_id,
            country_code=norm_country,
            product_id=product_id,
            date_from=date_from,
            date_to=date_to,
            limit=500,
        )

        observations = list(review_data.get("observations") or [])
        sources_checked = list(review_data.get("authorized_sources_checked") or [])
        total_reviews = int(review_data.get("total_reviews") or len(observations))
        text_observations = [o for o in observations if (o.get("review_text") or "").strip()]
        text_count = len(text_observations)

        sample_limitation = (
            f"Based on {total_reviews} collected review observation(s) ({text_count} written) "
            f"from {len(sources_checked)} source(s); samples do not represent all buyers."
        )
        base_limitations = list(review_data.get("limitations") or [])
        if sample_limitation not in base_limitations:
            base_limitations.append(sample_limitation)

        if total_reviews == 0:
            return CustomerNeedsReportOut(
                availability_status="unavailable",
                unavailable_reason=(
                    review_data.get("unavailable_reason")
                    or "No authorized customer review observations were collected."
                ),
                minimum_sample_threshold=self.min_reviews_threshold,
                total_verified_reviews=0,
                text_reviews_count=0,
                authorized_sources_checked=sources_checked,
                sample_size_limitation=sample_limitation,
                methodology=CUSTOMER_NEEDS_METHODOLOGY,
                limitations=base_limitations,
            )

        # Deterministic categorization over written review observations
        buckets: dict[str, dict[str, Any]] = {}
        prod_source_map = {str(p.id): (p.source.source_key if p.source else None) for p in products}

        for obs in text_observations:
            body = redact_pii(str(obs.get("review_text") or ""), max_length=240)
            lowered = body.lower()
            sentiment = obs.get("sentiment") or "neutral"
            obs_dt = parse_timestamp(obs.get("published_at"))
            matched_cats = [
                cat_key
                for cat_key, (_, keywords) in EXTENDED_NEED_KEYWORDS.items()
                if any(kw in lowered for kw in keywords)
            ]
            if not matched_cats:
                matched_cats = ["general_experience"]

            for cat_key in matched_cats:
                label = (
                    EXTENDED_NEED_KEYWORDS[cat_key][0]
                    if cat_key in EXTENDED_NEED_KEYWORDS
                    else "General Product Experience"
                )
                entry = buckets.setdefault(
                    cat_key,
                    {
                        "category": cat_key,
                        "label": label,
                        "mentions": 0,
                        "complaints": 0,
                        "positives": 0,
                        "feature_requests": 0,
                        "products": {},
                        "sources": set(),
                        "dates": [],
                        "excerpts": [],
                        "evidence": [],
                    },
                )
                entry["mentions"] += 1
                if sentiment == "negative":
                    entry["complaints"] += 1
                elif sentiment == "positive":
                    entry["positives"] += 1
                if any(
                    tok in lowered
                    for tok in ("wish", "should have", "needs a", "would love", "missing", "add ")
                ):
                    entry["feature_requests"] += 1
                pid = str(obs.get("product_id") or "")
                ptitle = str(obs.get("product_title") or pid)
                if pid:
                    entry["products"][pid] = ptitle
                src_key = obs.get("source_key") or prod_source_map.get(pid)
                if src_key:
                    entry["sources"].add(str(src_key))
                if obs_dt is not None:
                    entry["dates"].append(obs_dt)
                if len(entry["excerpts"]) < 4 and body:
                    entry["excerpts"].append(body)
                entry["evidence"].append(
                    EvidenceItem(
                        entity_type="review_observation",
                        entity_id=f"{pid}:{cat_key}",
                        label=f"{label} review snippet ({sentiment})",
                        source_url=obs.get("source_url"),
                        source_key=str(src_key) if src_key else None,
                        observed_at=obs_dt,
                    )
                )

        # Insufficient-data guard: classify honestly if below minimum threshold
        if text_count < self.min_reviews_threshold:
            reason = (
                f"Only {text_count} written review(s) observed across {total_reviews} total rating "
                f"observation(s); minimum threshold is {self.min_reviews_threshold} written "
                "reviews to avoid over-generalizing customer needs."
            )
            base_limitations.append(reason)
            return CustomerNeedsReportOut(
                availability_status="insufficient_data",
                unavailable_reason=reason,
                minimum_sample_threshold=self.min_reviews_threshold,
                total_verified_reviews=total_reviews,
                text_reviews_count=text_count,
                authorized_sources_checked=sources_checked,
                sample_size_limitation=sample_limitation,
                methodology=CUSTOMER_NEEDS_METHODOLOGY,
                limitations=list(dict.fromkeys(base_limitations)),
            )

        needs: list[CustomerNeedItem] = []
        complaints_out: list[CustomerNeedItem] = []
        positives_out: list[CustomerNeedItem] = []
        requests_out: list[CustomerNeedItem] = []
        unmet_out: list[CustomerNeedItem] = []

        for cat_key, entry in sorted(buckets.items(), key=lambda kv: (-kv[1]["mentions"], kv[0])):
            dates = sorted(entry["dates"])
            earliest = dates[0].isoformat() if dates else None
            latest = dates[-1].isoformat() if dates else None
            conf = compute_evidence_confidence(
                sample_count=entry["mentions"],
                target_sample_count=max(3, self.min_reviews_threshold),
                match_confidence=None,
                observed_timestamps=dates,
                source_count=max(1, len(entry["sources"])),
                stale_days=self.stale_days,
                extra_limitations=[sample_limitation],
            )
            if entry["complaints"] >= 2:
                need_type = "recurring_complaint"
            elif entry["feature_requests"] >= 1 and entry["complaints"] >= 1:
                need_type = "unmet_need"
            elif entry["feature_requests"] >= 1:
                need_type = "feature_request"
            elif entry["positives"] >= max(2, entry["complaints"] + 1):
                need_type = "positive_experience"
            elif entry["complaints"] >= 1:
                need_type = "unmet_need"
            else:
                need_type = "positive_experience"

            item = CustomerNeedItem(
                need_type=need_type,  # type: ignore[arg-type]
                category=cat_key,
                label=entry["label"],
                mention_count=entry["mentions"],
                complaint_count=entry["complaints"],
                positive_count=entry["positives"],
                feature_request_count=entry["feature_requests"],
                affected_products=[
                    {"product_id": pid, "title": title} for pid, title in entry["products"].items()
                ],
                sources=sorted(entry["sources"]),
                review_date_range={"earliest": earliest, "latest": latest},
                sanitized_excerpts=entry["excerpts"],
                evidence=dedup_evidence(entry["evidence"], limit=6),
                confidence=conf,
                sample_size_limitation=sample_limitation,
            )
            needs.append(item)
            if need_type == "recurring_complaint":
                complaints_out.append(item)
            elif need_type == "positive_experience":
                positives_out.append(item)
            elif need_type == "feature_request":
                requests_out.append(item)
            else:
                unmet_out.append(item)

        return CustomerNeedsReportOut(
            availability_status="available",
            unavailable_reason=None,
            minimum_sample_threshold=self.min_reviews_threshold,
            total_verified_reviews=total_reviews,
            text_reviews_count=text_count,
            summary_source="deterministic",
            needs=needs,
            recurring_complaints=complaints_out,
            positive_experiences=positives_out,
            feature_requests=requests_out,
            unmet_needs=unmet_out,
            authorized_sources_checked=sources_checked,
            sample_size_limitation=sample_limitation,
            methodology=CUSTOMER_NEEDS_METHODOLOGY,
            limitations=list(dict.fromkeys(base_limitations)),
        )
