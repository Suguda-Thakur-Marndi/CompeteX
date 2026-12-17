"""Orchestrated deterministic change detection and baseline checkpoint updates."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.analytics.fx_provider import BaseExchangeRateProvider
from app.models.agent_research import MatchValidationStatus, ProductMatchResult, QAStatus
from app.models.analytics import CompetitorBenchmark
from app.models.monitoring import (
    DetectedChange,
    MonitoringCheckpoint,
    MonitoringConfiguration,
)
from app.models.price_observation import PriceObservation
from app.models.product import Product, ProductVariant
from app.monitoring.change_detection.availability import detect_availability_changes
from app.monitoring.change_detection.catalog import (
    detect_catalog_changes,
    detect_data_quality_changes,
    detect_product_metadata_changes,
    hash_json,
    hash_text,
    serialize_variants_signature,
)
from app.monitoring.change_detection.pricing import (
    DetectedChangeCandidate,
    detect_pricing_changes,
)


class ChangeDetectionEngine:
    """Runs deterministic diffing of current observations against persistent checkpoints."""

    def __init__(
        self,
        *,
        fx_provider: BaseExchangeRateProvider,
        stale_days: int = 30,
        significant_price_pct: Decimal = Decimal("10.0"),
    ) -> None:
        self.fx_provider = fx_provider
        self.stale_days = stale_days
        self.significant_price_pct = significant_price_pct

    async def detect_and_persist(
        self,
        session: AsyncSession,
        *,
        config: MonitoringConfiguration,
        execution_id: UUID | None,
        products: list[Product],
        source_succeeded: bool,
        source_failures: dict[str, str],
        source_url: str | None = None,
        detected_at: datetime | None = None,
    ) -> list[DetectedChange]:
        """Compare scoped products & catalog against checkpoints, persisting unique changes."""
        now = detected_at or datetime.now(UTC)
        org_id = config.organization_id

        ckpt_stmt = select(MonitoringCheckpoint).where(
            MonitoringCheckpoint.monitoring_config_id == config.id
        )
        existing_ckpts = list((await session.execute(ckpt_stmt)).scalars().all())
        ckpts_by_key = {c.target_key: c for c in existing_ckpts}

        prod_ids = [p.id for p in products]
        latest_prices: dict[UUID, PriceObservation | None] = {}
        variants_by_product: dict[UUID, list[ProductVariant]] = defaultdict(list)
        if prod_ids:
            price_stmt = (
                select(PriceObservation)
                .where(
                    PriceObservation.organization_id == org_id,
                    PriceObservation.product_id.in_(prod_ids),
                )
                .order_by(desc(PriceObservation.observed_at), desc(PriceObservation.created_at))
            )
            for obs in (await session.execute(price_stmt)).scalars().all():
                if obs.product_id not in latest_prices:
                    latest_prices[obs.product_id] = obs

            var_stmt = select(ProductVariant).where(ProductVariant.product_id.in_(prod_ids))
            for var in (await session.execute(var_stmt)).scalars().all():
                variants_by_product[var.product_id].append(var)

        # Latest persisted competitor price ranks & validated product match confidences
        bench_stmt = select(CompetitorBenchmark).where(
            CompetitorBenchmark.organization_id == org_id
        )
        ranks_by_comp: dict[UUID, int] = {
            row.competitor_id: row.price_position_rank
            for row in (await session.execute(bench_stmt)).scalars().all()
            if row.competitor_id is not None and row.price_position_rank is not None
        }

        match_confidences: dict[UUID, Decimal] = {}
        if prod_ids:
            match_stmt = select(ProductMatchResult).where(
                ProductMatchResult.organization_id == org_id,
                ProductMatchResult.validation_status == MatchValidationStatus.MATCHED.value,
                ProductMatchResult.qa_status != QAStatus.REJECTED.value,
            )
            for m in (await session.execute(match_stmt)).scalars().all():
                conf = Decimal(str(m.match_confidence))
                for pid in (m.primary_product_id, m.matched_product_id):
                    if pid not in match_confidences or conf < match_confidences[pid]:
                        match_confidences[pid] = conf

        # Conflicting GTIN check within scoped catalog
        gtin_brands: dict[str, set[str]] = defaultdict(set)
        for p in products:
            if p.gtin and p.brand:
                gtin_brands[p.gtin].add(p.brand.strip().lower())
        conflicting_gtins = sorted(g for g, brands in gtin_brands.items() if len(brands) > 1)

        candidates: list[DetectedChangeCandidate] = []

        # Catalog-level additions / removals against existing scope checkpoint
        scope_key = f"scope:{config.target_type}"
        scope_ckpt = ckpts_by_key.get(scope_key)
        if scope_ckpt is not None:
            candidates.extend(
                detect_catalog_changes(
                    organization_id=org_id,
                    config_id=config.id,
                    execution_id=execution_id,
                    target_id=str(config.id),
                    target_type=config.target_type,
                    checkpoint=scope_ckpt,
                    current_products=products,
                    source_succeeded=source_succeeded,
                    source_url=source_url,
                    detected_at=now,
                )
            )

        # Per-product change detection against existing checkpoints (read-only phase)
        for prod in products:
            pkey = f"product:{prod.id}"
            ckpt = ckpts_by_key.get(pkey)
            if ckpt is None:
                continue
            obs = latest_prices.get(prod.id)
            prod_variants = variants_by_product.get(prod.id, [])
            rank = ranks_by_comp.get(prod.competitor_id) if prod.competitor_id else None

            candidates.extend(
                await detect_pricing_changes(
                    organization_id=org_id,
                    config_id=config.id,
                    execution_id=execution_id,
                    target_type="product",
                    product=prod,
                    checkpoint=ckpt,
                    latest_obs=obs,
                    current_rank=rank,
                    fx_provider=self.fx_provider,
                    significant_pct=self.significant_price_pct,
                    detected_at=now,
                )
            )
            candidates.extend(
                detect_availability_changes(
                    organization_id=org_id,
                    config_id=config.id,
                    execution_id=execution_id,
                    target_type="product",
                    product=prod,
                    checkpoint=ckpt,
                    source_succeeded=source_succeeded,
                    current_availability=prod.availability,
                    detected_at=now,
                )
            )
            candidates.extend(
                detect_product_metadata_changes(
                    organization_id=org_id,
                    config_id=config.id,
                    execution_id=execution_id,
                    target_type="product",
                    product=prod,
                    checkpoint=ckpt,
                    variants=prod_variants,
                    detected_at=now,
                )
            )

        # Data quality & source failures check before mutating baseline checkpoints
        candidates.extend(
            detect_data_quality_changes(
                organization_id=org_id,
                config_id=config.id,
                execution_id=execution_id,
                target_id=str(config.id),
                target_type=config.target_type,
                source_failures=source_failures,
                products=products,
                latest_prices=latest_prices,
                match_confidences=match_confidences,
                conflicting_gtins=conflicting_gtins,
                checkpoints_by_key=ckpts_by_key,
                stale_days=self.stale_days,
                detected_at=now,
            )
        )

        # Update or initialize scope and per-product baseline checkpoints
        if scope_ckpt is None:
            scope_ckpt = MonitoringCheckpoint(
                organization_id=org_id,
                monitoring_config_id=config.id,
                target_key=scope_key,
            )
            session.add(scope_ckpt)
            ckpts_by_key[scope_key] = scope_ckpt
        if source_succeeded:
            curr_ext_ids = sorted({p.external_id for p in products if p.external_id})
            scope_ckpt.last_catalog_ids = curr_ext_ids
            scope_ckpt.last_source_status = "ok"
            scope_ckpt.last_observed_at = now
        elif source_failures:
            scope_ckpt.last_source_status = "error"

        for prod in products:
            pkey = f"product:{prod.id}"
            ckpt = ckpts_by_key.get(pkey)
            obs = latest_prices.get(prod.id)
            prod_variants = variants_by_product.get(prod.id, [])
            rank = ranks_by_comp.get(prod.competitor_id) if prod.competitor_id else None

            if ckpt is None:
                ckpt = MonitoringCheckpoint(
                    organization_id=org_id,
                    monitoring_config_id=config.id,
                    target_key=pkey,
                    product_id=prod.id,
                )
                session.add(ckpt)
                ckpts_by_key[pkey] = ckpt

            if obs is not None:
                ckpt.last_price_amount = obs.price_amount
                ckpt.last_original_price = obs.original_price_amount
                ckpt.last_currency_code = obs.currency_code
                ckpt.last_is_discounted = obs.is_discounted
                ckpt.last_observation_id = obs.id
                ckpt.last_observed_at = obs.observed_at
            if source_succeeded:
                ckpt.last_availability = prod.availability
                ckpt.last_source_status = "ok"
            elif source_failures:
                ckpt.last_source_status = "error"
            ckpt.last_title = prod.title
            ckpt.last_description_hash = hash_text(prod.description)
            specs_dict = dict(prod.specifications or {})
            ckpt.last_specs_hash = hash_json(specs_dict)
            ckpt.last_specs_snapshot = specs_dict
            ckpt.last_variants_hash = hash_json(
                serialize_variants_signature(prod, variants=prod_variants)
            )
            ckpt.last_match_confidence = match_confidences.get(prod.id)
            ckpt.last_price_position_rank = rank
            ckpt.source_url = prod.source_url
            ckpt.evidence_ref = prod.source_url

        # Deduplicate strictly via unique change_fingerprint before inserting
        fps = [c.change_fingerprint for c in candidates]
        existing_fps: set[str] = set()
        if fps:
            fp_stmt = select(DetectedChange.change_fingerprint).where(
                DetectedChange.organization_id == org_id,
                DetectedChange.change_fingerprint.in_(fps),
            )
            existing_fps = set((await session.execute(fp_stmt)).scalars().all())

        created: list[DetectedChange] = []
        seen_batch: set[str] = set()
        for c in candidates:
            if c.change_fingerprint in existing_fps or c.change_fingerprint in seen_batch:
                continue
            seen_batch.add(c.change_fingerprint)
            row = DetectedChange(
                organization_id=c.organization_id,
                monitoring_config_id=c.monitoring_config_id,
                monitoring_execution_id=c.monitoring_execution_id,
                target_id=c.target_id,
                target_type=c.target_type,
                product_id=c.product_id,
                competitor_id=c.competitor_id,
                market_id=c.market_id,
                change_category=c.change_category,
                change_type=c.change_type,
                severity=c.severity,
                previous_value=c.previous_value,
                new_value=c.new_value,
                absolute_diff=c.absolute_diff,
                percentage_diff=c.percentage_diff,
                currency_code=c.currency_code,
                fx_source=c.fx_source,
                exchange_rate_used=c.exchange_rate_used,
                exchange_rate_timestamp=c.exchange_rate_timestamp,
                exchange_rate_date=c.exchange_rate_date,
                fx_rate_type=c.fx_rate_type,
                fx_provider_key=c.fx_provider_key,
                source_url=c.source_url,
                evidence_ref=c.evidence_ref,
                observation_timestamp=c.observation_timestamp,
                detected_at=c.detected_at,
                confidence=c.confidence,
                verification_status=c.verification_status,
                summary=c.summary,
                change_fingerprint=c.change_fingerprint,
            )
            session.add(row)
            created.append(row)

        await session.flush()
        return created

    @staticmethod
    async def load_scoped_products(
        session: AsyncSession,
        *,
        config: MonitoringConfiguration,
    ) -> list[Product]:
        """Load products scoped cleanly to a MonitoringConfiguration target."""
        stmt = (
            select(Product)
            .options(
                selectinload(Product.variants),
                selectinload(Product.competitor),
                selectinload(Product.market),
                selectinload(Product.source),
            )
            .where(Product.organization_id == config.organization_id)
        )
        if config.market_id is not None:
            stmt = stmt.where(Product.market_id == config.market_id)

        targets = [str(t).strip() for t in (config.target_identifiers or []) if str(t).strip()]
        prod_uuids = _safe_uuids(targets)
        non_uuid_targets = [t for t in targets if t not in {str(u) for u in prod_uuids}]

        if config.target_type == "product" and targets:
            if prod_uuids and non_uuid_targets:
                stmt = stmt.where(
                    Product.id.in_(prod_uuids)
                    | Product.gtin.in_(non_uuid_targets)
                    | Product.external_id.in_(non_uuid_targets)
                    | Product.source_url.in_(non_uuid_targets)
                    | Product.product_url.in_(non_uuid_targets)
                )
            elif prod_uuids:
                stmt = stmt.where(Product.id.in_(prod_uuids))
            elif non_uuid_targets:
                stmt = stmt.where(
                    Product.gtin.in_(non_uuid_targets)
                    | Product.external_id.in_(non_uuid_targets)
                    | Product.source_url.in_(non_uuid_targets)
                    | Product.product_url.in_(non_uuid_targets)
                )
        elif config.target_type == "competitor" and prod_uuids:
            stmt = stmt.where(Product.competitor_id.in_(prod_uuids))
        elif config.target_type == "product_match" and prod_uuids:
            stmt = stmt.where(Product.id.in_(prod_uuids))
        elif config.target_type == "source_catalog" and targets and non_uuid_targets:
            stmt = stmt.where(
                Product.source_url.in_(non_uuid_targets)
                | Product.product_url.in_(non_uuid_targets)
                | Product.external_id.in_(non_uuid_targets)
            )

        return list((await session.execute(stmt)).scalars().all())


def _safe_uuids(raw_values: list[str]) -> list[UUID]:
    out: list[UUID] = []
    for raw in raw_values:
        try:
            out.append(UUID(raw))
        except ValueError:
            continue
    return out
