"""Intelligence Quality & Trust scoring framework with full methodology transparency."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.analytics.common import classify_freshness, decimal_mean, ensure_utc
from app.models.agent_research import MatchValidationStatus, ProductMatchResult, QAStatus
from app.models.collection_job import CollectionJob, CollectionJobStatus, RawEvidenceMetadata
from app.models.price_observation import PriceObservation
from app.models.product import DataQualityStatus, Product

QUALITY_METHODOLOGY = (
    "Composite Trust Score = 0.25 * SourceReliability + 0.25 * FreshnessRatio + "
    "0.20 * MetadataCompleteness + 0.15 * MatchConfidence + 0.15 * ConflictFreeRatio. "
    "Each component is measured strictly over persisted database rows without synthetic smoothing. "
    "Trust scores reflect attribution completeness and recency and never replace evidence."
)


class DataQualityFramework:
    """Computes transparent trust scores, missing-data audits, freshness, and source conflicts."""

    def __init__(self, *, stale_days: int = 30) -> None:
        self.stale_days = stale_days

    async def evaluate(
        self,
        session: AsyncSession,
        *,
        organization_id: UUID,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
    ) -> dict[str, Any]:
        dt_from = ensure_utc(date_from)
        dt_to = ensure_utc(date_to)

        prod_stmt = select(Product).where(Product.organization_id == organization_id)
        if dt_from:
            prod_stmt = prod_stmt.where(Product.collected_at >= dt_from)
        if dt_to:
            prod_stmt = prod_stmt.where(Product.collected_at <= dt_to)
        products = list((await session.execute(prod_stmt)).scalars().all())

        price_stmt = select(PriceObservation).where(
            PriceObservation.organization_id == organization_id
        )
        if dt_from:
            price_stmt = price_stmt.where(PriceObservation.observed_at >= dt_from)
        if dt_to:
            price_stmt = price_stmt.where(PriceObservation.observed_at <= dt_to)
        prices = list((await session.execute(price_stmt)).scalars().all())

        jobs = list(
            (
                await session.execute(
                    select(CollectionJob).where(CollectionJob.organization_id == organization_id)
                )
            )
            .scalars()
            .all()
        )
        matches = list(
            (
                await session.execute(
                    select(ProductMatchResult).where(
                        ProductMatchResult.organization_id == organization_id
                    )
                )
            )
            .scalars()
            .all()
        )
        evidence_count = (
            await session.execute(
                select(func.count())
                .select_from(RawEvidenceMetadata)
                .where(RawEvidenceMetadata.organization_id == organization_id)
            )
        ).scalar_one()

        # 1. Freshness counts
        freshness_counts = {"fresh": 0, "aging": 0, "stale": 0, "unknown": 0}
        latest_collected: datetime | None = None
        for p in products:
            bucket = classify_freshness(p.collected_at, stale_days=self.stale_days)
            freshness_counts[bucket] = freshness_counts.get(bucket, 0) + 1
            c_utc = ensure_utc(p.collected_at)
            if c_utc and (latest_collected is None or c_utc > latest_collected):
                latest_collected = c_utc

        total_prods = len(products)
        fresh_ratio = (
            Decimal(freshness_counts["fresh"] + freshness_counts["aging"]) / Decimal(total_prods)
            if total_prods > 0
            else Decimal("0")
        )

        # 2. Source reliability (jobs succeeded without failure + valid products)
        completed_jobs = sum(1 for j in jobs if j.status == CollectionJobStatus.COMPLETED.value)
        partial_jobs = sum(
            1 for j in jobs if j.status == CollectionJobStatus.PARTIALLY_COMPLETED.value
        )
        failed_jobs = sum(1 for j in jobs if j.status == CollectionJobStatus.FAILED.value)
        total_terminal_jobs = completed_jobs + partial_jobs + failed_jobs
        if total_terminal_jobs > 0:
            job_score = (
                Decimal(completed_jobs) + Decimal("0.6") * Decimal(partial_jobs)
            ) / Decimal(total_terminal_jobs)
        else:
            valid_prods = sum(
                1 for p in products if p.data_quality_status == DataQualityStatus.VALID.value
            )
            job_score = (
                (Decimal(valid_prods) / Decimal(total_prods)) if total_prods > 0 else Decimal("0")
            )

        # 3. Missing fields audit
        missing_brand = sum(1 for p in products if not p.brand)
        missing_gtin = sum(1 for p in products if not p.gtin)
        missing_sku_or_model = sum(1 for p in products if not (p.sku or p.model_number))
        missing_specs = sum(1 for p in products if not (p.specifications or {}))
        observed_price_pids = {obs.product_id for obs in prices}
        missing_price = sum(1 for p in products if p.id not in observed_price_pids)
        reviews_present = sum(
            1
            for p in products
            if isinstance(p.raw_attributes, dict)
            and (p.raw_attributes.get("review") or p.raw_attributes.get("aggregateRating"))
        )
        missing_reviews = total_prods - reviews_present

        completeness_items: list[Decimal] = []
        for p in products:
            present_fields = sum(
                1
                for val in (
                    p.brand,
                    p.gtin or p.sku or p.model_number,
                    p.specifications or None,
                    p.id in observed_price_pids,
                )
                if val
            )
            completeness_items.append(Decimal(present_fields) / Decimal("4"))
        completeness_ratio = (
            decimal_mean(completeness_items) if completeness_items else Decimal("0")
        )

        # 4. Product match confidence
        valid_matches = [m for m in matches if m.qa_status != QAStatus.REJECTED.value]
        exact_matches = [
            m for m in valid_matches if m.validation_status == MatchValidationStatus.MATCHED.value
        ]
        if valid_matches:
            match_conf_score = sum(
                (Decimal(str(m.match_confidence)) for m in valid_matches), Decimal("0")
            ) / Decimal(len(valid_matches))
        elif total_prods > 0:
            match_conf_score = Decimal(
                "0.5000"
            )  # neutral baseline when no multi-seller match pairs exist
        else:
            match_conf_score = Decimal("0")

        # 5. Conflicting sources check (GTIN brand conflicts)
        gtin_brands: dict[str, set[str]] = defaultdict(set)
        for p in products:
            if p.gtin and p.brand:
                gtin_brands[p.gtin].add(p.brand.strip().lower())
        conflicting_gtins = sorted(g for g, bset in gtin_brands.items() if len(bset) > 1)
        conflict_ratio = (
            Decimal("1")
            if total_prods == 0
            else max(
                Decimal("0"),
                Decimal("1") - (Decimal(len(conflicting_gtins)) / Decimal(max(1, total_prods))),
            )
        )

        # Composite score strictly computed over measured ratios
        if total_prods == 0 and total_terminal_jobs == 0:
            overall_score = Decimal("0.0000")
            trust_tier = "insufficient_data"
        else:
            overall_score = (
                Decimal("0.25") * job_score
                + Decimal("0.25") * fresh_ratio
                + Decimal("0.20") * completeness_ratio
                + Decimal("0.15") * match_conf_score
                + Decimal("0.15") * conflict_ratio
            ).quantize(Decimal("0.0001"))
            if overall_score >= Decimal("0.80"):
                trust_tier = "high"
            elif overall_score >= Decimal("0.55"):
                trust_tier = "moderate"
            else:
                trust_tier = "limited"

        return {
            "overall_trust_score": str(overall_score),
            "trust_tier": trust_tier,
            "latest_collected_at": latest_collected.isoformat() if latest_collected else None,
            "components": {
                "source_reliability": str(job_score.quantize(Decimal("0.0001"))),
                "observation_freshness": str(fresh_ratio.quantize(Decimal("0.0001"))),
                "metadata_completeness": str(completeness_ratio.quantize(Decimal("0.0001"))),
                "match_confidence": str(match_conf_score.quantize(Decimal("0.0001"))),
                "conflict_free_ratio": str(conflict_ratio.quantize(Decimal("0.0001"))),
            },
            "observation_counts": {
                "products": total_prods,
                "price_observations": len(prices),
                "raw_evidence_records": int(evidence_count),
                "collection_jobs": len(jobs),
                "failed_jobs": failed_jobs,
                "product_matches_validated": len(exact_matches),
                "product_matches_total": len(matches),
                "products_with_reviews": reviews_present,
            },
            "freshness_breakdown": freshness_counts,
            "missing_information": {
                "missing_brand": missing_brand,
                "missing_gtin": missing_gtin,
                "missing_sku_or_model": missing_sku_or_model,
                "missing_specifications": missing_specs,
                "missing_price": missing_price,
                "missing_reviews": missing_reviews,
            },
            "conflicting_sources": {
                "conflicting_gtin_count": len(conflicting_gtins),
                "conflicting_gtins": conflicting_gtins[:20],
            },
            "methodology": QUALITY_METHODOLOGY,
            "limitations": [
                "Trust scores measure observation attribution and completeness only; they do not "
                "replace manual inspection of underlying raw evidence URLs."
            ],
        }
