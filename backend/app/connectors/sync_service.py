"""Governed connector synchronization orchestrator reusing Phase 2 & Phase 5 infrastructure."""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.collectors.http.client import AsyncHttpCollectionClient, HttpCollectionError
from app.collectors.normalization.currency_normalizer import CurrencyNormalizer
from app.collectors.storage.evidence_storage import EvidenceStorage
from app.collectors.validation.price_validator import PriceValidator
from app.collectors.validation.product_validator import EvidenceValidator, ProductValidator
from app.connectors.contracts import ConnectorAdapter, ConnectorLifecycleState
from app.connectors.entity_resolution import CrossSourceEntityResolver
from app.connectors.governance import PermissionGovernanceError, SourceGovernanceEngine
from app.connectors.normalization import UnifiedNormalizationPipeline
from app.connectors.quality import GlobalDataQualityService
from app.connectors.security import SecretVault, extract_source_http_status, redact_secrets
from app.core.config import Settings
from app.jobs.tasks import CANCEL_KEY_PREFIX
from app.models.collection_job import CollectionJob, CollectionJobStatus
from app.models.connector import (
    ConnectorConfiguration,
    ConnectorSyncEvent,
    ConnectorSyncRun,
    MarketSourceCoverage,
    ProductMatchReview,
    ReviewObservation,
)
from app.models.market import Market
from app.models.product import Product
from app.models.research_source import ResearchSource
from app.proxy.exceptions import ProxyError
from app.proxy.manager import ProxyManager
from app.repositories.collection import (
    CollectionJobRepository,
    CompetitorRepository,
    ProductRepository,
    ResearchSourceRepository,
    resolve_market_by_country_code,
)

logger = logging.getLogger(__name__)


async def _add_sync_event(
    session: AsyncSession,
    *,
    organization_id: UUID,
    sync_run_id: UUID,
    stage: str,
    level: str,
    message: str,
    details: dict[str, Any] | None = None,
) -> None:
    session.add(
        ConnectorSyncEvent(
            organization_id=organization_id,
            sync_run_id=sync_run_id,
            stage=stage,
            level=level,
            message=message,
            details=details or {},
        )
    )
    await session.flush()


class ConnectorSyncOrchestrator:
    """Executes governed connector syncs using Phase 2 storage, jobs, Redis, and immutable DB."""

    def __init__(
        self,
        *,
        settings: Settings,
        vault: SecretVault,
        governance: SourceGovernanceEngine,
        proxy_manager: ProxyManager,
        evidence_storage: EvidenceStorage,
    ) -> None:
        self._settings = settings
        self._vault = vault
        self._governance = governance
        self._proxy_manager = proxy_manager
        self._evidence_storage = evidence_storage
        self._normalizer = UnifiedNormalizationPipeline()
        self._validator = ProductValidator()
        self._resolver = CrossSourceEntityResolver()
        self._quality = GlobalDataQualityService(stale_days=settings.analytics_stale_days)

    async def execute_sync(
        self,
        session: AsyncSession,
        *,
        adapter: ConnectorAdapter,
        config: ConnectorConfiguration,
        sync_run: ConnectorSyncRun,
        http_client: AsyncHttpCollectionClient,
        redis_client: Any = None,
        market: Market | None = None,
        country_code: str,
        currency_code: str,
        query: str | None,
        target_url: str | None,
        max_items: int,
        force_refresh: bool,
        use_proxy: bool,
    ) -> ConnectorSyncRun:
        """Run full governed collection, normalization, persistence, matching, and coverage."""
        now = datetime.now(UTC)
        credentials = self._vault.decrypt_credentials(config.encrypted_credentials)
        secret_values = list(credentials.values())
        policy = config.policy

        # 1. Governance & permission gate check
        allowed_domains = list(
            (policy.allowed_domains if policy and policy.allowed_domains else None)
            or config.allowed_domains
            or []
        )
        allowed_countries = list(policy.allowed_countries) if policy else []
        allowed_categories = list(policy.allowed_categories) if policy else []
        decision = await self._governance.evaluate(
            descriptor=adapter.descriptor,
            enabled=config.enabled,
            permission_granted=bool(policy and policy.permission_granted),
            credentials=credentials,
            allowed_domains=allowed_domains,
            allowed_countries=allowed_countries,
            allowed_categories=allowed_categories,
            target_country=country_code,
            target_url=target_url,
            settings_payload=config.config_settings,
            validate_dns=True,
        )
        if not decision.allowed:
            config.lifecycle_state = decision.lifecycle_state.value
            config.last_error = decision.reason
            sync_run.status = "failed"
            sync_run.errors_count = 1
            sync_run.error_summary = decision.reason
            sync_run.completed_at = datetime.now(UTC)
            await _add_sync_event(
                session,
                organization_id=config.organization_id,
                sync_run_id=sync_run.id,
                stage="governance",
                level="error",
                message=decision.reason or "Source governance policy denied execution.",
            )
            await session.commit()
            raise PermissionGovernanceError(
                decision.reason or "Connector sync blocked by Source Policy.",
                lifecycle_state=decision.lifecycle_state,
            )

        # 2. Freshness cooldown guard avoiding unnecessary repeated provider polling
        if not force_refresh and config.last_synced_at is not None:
            fresh_cutoff = now - timedelta(hours=max(1, config.freshness_window_hours))
            last_sync = (
                config.last_synced_at
                if config.last_synced_at.tzinfo
                else config.last_synced_at.replace(tzinfo=UTC)
            )
            if last_sync >= fresh_cutoff:
                # Only skip when persisted observations exist cleanly for this org/source
                src_repo = ResearchSourceRepository(session)
                src_row = await src_repo.get_by_key(adapter.descriptor.connector_key)
                existing_count = 0
                if src_row is not None:
                    existing_count = (
                        await session.execute(
                            select(func.count())
                            .select_from(Product)
                            .where(
                                Product.organization_id == config.organization_id,
                                Product.source_id == src_row.id,
                            )
                        )
                    ).scalar_one()
                if existing_count > 0:
                    sync_run.status = "completed"
                    sync_run.freshness_skipped = True
                    sync_run.started_at = now
                    sync_run.completed_at = now
                    sync_run.provenance_summary = {
                        "reason": "Freshness window active; preserved existing observations.",
                        "freshness_window_hours": config.freshness_window_hours,
                        "policy": decision.policy_snapshot,
                    }
                    await _add_sync_event(
                        session,
                        organization_id=config.organization_id,
                        sync_run_id=sync_run.id,
                        stage="freshness",
                        level="info",
                        message=(
                            f"Skipped redundant collection within {config.freshness_window_hours}h "
                            "freshness window."
                        ),
                    )
                    await session.commit()
                    return sync_run

        # 3. Ensure underlying ResearchSource row & create traceable CollectionJob row
        src_repo = ResearchSourceRepository(session)
        src_row: ResearchSource | None = None
        if config.research_source_id is not None:
            src_row = await src_repo.get_by_id(config.research_source_id)
        if src_row is None:
            src_row = await src_repo.get_by_key(adapter.descriptor.connector_key)
        if src_row is None:
            src_row = ResearchSource(
                source_key=adapter.descriptor.connector_key,
                name=adapter.descriptor.name,
                source_type=adapter.descriptor.category.value,
                base_url=adapter.descriptor.base_url,
                supported_countries=list(adapter.descriptor.supported_countries),
                supported_methods=["api", "http"],
                requires_proxy=False,
                permissions_notes=adapter.descriptor.permission_requirements,
                config_metadata={
                    "category": adapter.descriptor.category.value,
                    "supports_reviews": adapter.descriptor.supports_reviews,
                },
            )
            session.add(src_row)
            await session.flush()
        config.research_source_id = src_row.id

        job_repo = CollectionJobRepository(session)
        collection_job = CollectionJob(
            organization_id=config.organization_id,
            source_id=src_row.id,
            market_id=market.id if market else config.market_id,
            created_by_id=sync_run.triggered_by_id,
            collection_method="api",
            query=query,
            target_url=target_url,
            max_items=max_items,
            use_proxy=use_proxy and bool(policy and policy.proxy_allowed),
            status=CollectionJobStatus.RUNNING.value,
            attempts=1,
            started_at=now,
        )
        session.add(collection_job)
        await session.flush()
        sync_run.collection_job_id = collection_job.id
        sync_run.status = "running"
        sync_run.started_at = now
        await _add_sync_event(
            session,
            organization_id=config.organization_id,
            sync_run_id=sync_run.id,
            stage="dispatch",
            level="info",
            message=f"Starting governed sync for '{adapter.descriptor.connector_key}'.",
        )
        await session.flush()

        # Check Redis cancellation flag
        cancel_event = asyncio.Event()
        if redis_client is not None:
            try:
                is_cancelled = await redis_client.get(f"{CANCEL_KEY_PREFIX}{sync_run.id}")
                if is_cancelled:
                    cancel_event.set()
            except Exception as exc:
                logger.warning("Redis cancel check skipped cleanly (%s)", exc)

        proxy = None
        if use_proxy:
            if not (policy and policy.proxy_allowed):
                await _add_sync_event(
                    session,
                    organization_id=config.organization_id,
                    sync_run_id=sync_run.id,
                    stage="proxy",
                    level="warning",
                    message=(
                        "Proxy use requested but blocked by Source Policy; using direct network."
                    ),
                )
            else:
                try:
                    proxy = await self._proxy_manager.get_proxy(
                        country_code=country_code,
                        session_id=str(sync_run.id),
                    )
                except ProxyError as exc:
                    await _add_sync_event(
                        session,
                        organization_id=config.organization_id,
                        sync_run_id=sync_run.id,
                        stage="proxy",
                        level="warning",
                        message=f"Proxy unavailable ({exc.message}); failing closed.",
                    )

        # 4. Bounded provider adapter collection
        try:
            collected = await asyncio.wait_for(
                adapter.collect(
                    organization_id=str(config.organization_id),
                    country_code=country_code,
                    currency_code=currency_code,
                    query=query,
                    target_url=target_url,
                    max_items=max_items,
                    settings_payload=config.config_settings,
                    credentials=credentials,
                    http_client=http_client,
                    proxy=proxy,
                    cancel_event=cancel_event,
                ),
                timeout=max(10.0, self._settings.connector_default_timeout_seconds * 2),
            )
            if proxy is not None:
                self._proxy_manager.record_success()
        except Exception as exc:
            if proxy is not None:
                self._proxy_manager.record_failure(str(exc))
            safe_err = redact_secrets(str(exc), secret_values)
            upstream = (
                extract_source_http_status(exc) if isinstance(exc, HttpCollectionError) else None
            )
            if upstream == 429:
                config.lifecycle_state = ConnectorLifecycleState.RATE_LIMITED.value
            elif upstream in (401, 403):
                config.lifecycle_state = ConnectorLifecycleState.AUTHENTICATION_REQUIRED.value
            else:
                config.lifecycle_state = ConnectorLifecycleState.ERROR.value
            config.last_error = safe_err[:1000]
            collection_job.status = CollectionJobStatus.FAILED.value
            collection_job.error_summary = safe_err[:500]
            collection_job.completed_at = datetime.now(UTC)
            sync_run.status = "failed"
            sync_run.errors_count = 1
            sync_run.error_summary = safe_err[:1000]
            sync_run.completed_at = datetime.now(UTC)
            await _add_sync_event(
                session,
                organization_id=config.organization_id,
                sync_run_id=sync_run.id,
                stage="collect",
                level="error",
                message=safe_err[:500],
            )
            await session.commit()
            return sync_run

        # 5. Store raw evidence, normalized products, immutable prices, and permitted reviews
        primary_evidence_id: UUID | None = None
        for ev in collected.evidence:
            ev_check = EvidenceValidator.validate(ev, source_key=src_row.source_key)
            if not ev_check.is_valid:
                continue
            stored_ref = await self._evidence_storage.store(
                organization_id=config.organization_id,
                job_id=collection_job.id,
                payload=ev,
            )
            ev_model = await job_repo.add_evidence(
                organization_id=config.organization_id,
                job_id=collection_job.id,
                source_id=src_row.id,
                source_url=ev.source_url,
                storage_backend=stored_ref.storage_backend,
                storage_uri=stored_ref.storage_uri,
                content_type=stored_ref.content_type,
                byte_size=stored_ref.byte_size,
                sha256_checksum=stored_ref.sha256_checksum,
                http_status=ev.http_status,
                extraction_status=ev.extraction_status,
                captured_at=ev.captured_at,
            )
            if primary_evidence_id is None:
                primary_evidence_id = ev_model.id

        comp_repo = CompetitorRepository(session)
        prod_repo = ProductRepository(session)
        curr_norm = CurrencyNormalizer(target_currency=currency_code)
        price_validator = PriceValidator(currency_normalizer=curr_norm)

        items_normalized = 0
        prices_recorded = 0
        reviews_recorded = 0
        errors_count = len(collected.warnings)
        touched_products: list[Product] = []

        for raw_cand in collected.products:
            cand = self._normalizer.normalize_product(
                raw_cand, provenance_origin=collected.provenance_origin
            )
            val_report = self._validator.validate(cand)
            if not val_report.is_valid:
                errors_count += 1
                continue

            competitor_id = None
            if cand.competitor_name:
                comp = await comp_repo.get_or_create(
                    organization_id=config.organization_id,
                    market_id=market.id if market else config.market_id,
                    name=cand.competitor_name,
                    domain=cand.competitor_domain,
                    source_key=src_row.source_key,
                )
                competitor_id = comp.id

            eff_market = await resolve_market_by_country_code(session, cand.country_code) or market
            prod = await prod_repo.upsert_product(
                organization_id=config.organization_id,
                project_id=None,
                competitor_id=competitor_id,
                market_id=eff_market.id if eff_market else config.market_id,
                source_id=src_row.id,
                external_id=cand.external_id,
                fields={
                    "title": cand.title,
                    "brand": cand.brand,
                    "description": cand.description,
                    "product_url": cand.product_url,
                    "image_urls": cand.image_urls,
                    "category": cand.category,
                    "model_number": cand.model_number,
                    "sku": cand.sku,
                    "gtin": cand.gtin,
                    "specifications": cand.specifications,
                    "availability": cand.availability,
                    "data_quality_status": val_report.status.value,
                    "source_url": cand.source_url,
                    "collected_at": cand.collected_at,
                    "raw_attributes": cand.raw_attributes,
                },
                variants=[
                    {
                        "sku": v.sku,
                        "gtin": v.gtin,
                        "title": v.title,
                        "attributes": v.attributes,
                        "availability": v.availability,
                        "variant_url": v.variant_url,
                    }
                    for v in cand.variants
                ],
            )
            touched_products.append(prod)
            items_normalized += 1

            for p_cand in cand.prices:
                p_report, norm_price = price_validator.validate_and_normalize(p_cand)
                if not p_report.is_valid or norm_price is None:
                    errors_count += 1
                    continue
                _, inserted = await prod_repo.record_price_observation(
                    organization_id=config.organization_id,
                    product_id=prod.id,
                    variant_id=None,
                    market_id=eff_market.id if eff_market else config.market_id,
                    source_id=src_row.id,
                    job_id=collection_job.id,
                    evidence_id=primary_evidence_id,
                    price_amount=norm_price.price_amount,
                    original_price_amount=norm_price.original_price_amount,
                    currency_code=norm_price.currency_code,
                    normalized_currency_code=None,
                    normalized_price_amount=None,
                    exchange_rate_used=None,
                    exchange_rate_timestamp=None,
                    conversion_status="native",
                    is_discounted=p_cand.is_discounted,
                    tax_included=p_cand.tax_included,
                    shipping_info=p_cand.shipping_info,
                    availability=p_cand.availability,
                    data_quality_status=p_report.status.value,
                    source_url=p_cand.source_url,
                    observed_at=p_cand.observed_at,
                )
                if inserted:
                    prices_recorded += 1

        # Permitted review normalization & persistence
        for raw_rev in collected.reviews:
            rev = self._normalizer.normalize_review(raw_rev)
            if not rev.external_review_id:
                continue
            dup = (
                await session.execute(
                    select(ReviewObservation).where(
                        ReviewObservation.organization_id == config.organization_id,
                        ReviewObservation.source_id == src_row.id,
                        ReviewObservation.external_review_id == rev.external_review_id,
                    )
                )
            ).scalar_one_or_none()
            if dup is None:
                session.add(
                    ReviewObservation(
                        organization_id=config.organization_id,
                        product_id=touched_products[0].id if touched_products else None,
                        source_id=src_row.id,
                        configuration_id=config.id,
                        sync_run_id=sync_run.id,
                        evidence_id=primary_evidence_id,
                        external_review_id=rev.external_review_id,
                        rating=rev.rating,
                        rating_scale_max=rev.rating_scale_max,
                        review_title=rev.review_title,
                        review_text=rev.review_text,
                        reviewed_at=rev.reviewed_at,
                        verified_purchase=rev.verified_purchase,
                        language=rev.language,
                        text_access_permitted=rev.text_access_permitted,
                        is_aggregate_only=rev.is_aggregate_only,
                        aggregate_review_count=rev.aggregate_review_count,
                        source_url=rev.source_url or adapter.descriptor.base_url,
                        provenance_origin=rev.provenance_origin.value,
                        consent_metadata=rev.consent_metadata,
                        raw_payload=rev.raw_payload,
                    )
                )
                reviews_recorded += 1

        # Cross-source candidate entity matching over recently updated catalog
        org_prods = list(
            (
                await session.execute(
                    select(Product)
                    .where(Product.organization_id == config.organization_id)
                    .order_by(desc(Product.collected_at))
                    .limit(60)
                )
            )
            .scalars()
            .all()
        )
        matches_created = 0
        if touched_products and len(org_prods) >= 2:
            for cand_match in self._resolver.discover_candidates(org_prods, limit=25):
                a_id, b_id = sorted(
                    [cand_match.primary_product_id, cand_match.candidate_product_id],
                    key=str,
                )
                exists = (
                    await session.execute(
                        select(ProductMatchReview).where(
                            ProductMatchReview.organization_id == config.organization_id,
                            ProductMatchReview.primary_product_id == a_id,
                            ProductMatchReview.candidate_product_id == b_id,
                        )
                    )
                ).scalar_one_or_none()
                if exists is None:
                    session.add(
                        ProductMatchReview(
                            organization_id=config.organization_id,
                            primary_product_id=a_id,
                            candidate_product_id=b_id,
                            classification=cand_match.classification.value,
                            review_status="pending_review",
                            confidence_score=cand_match.confidence_score,
                            matched_identifiers=cand_match.matched_identifiers,
                            conflicts=cand_match.conflicts,
                            evidence_summary=cand_match.evidence_summary,
                            methodology=cand_match.methodology,
                        )
                    )
                    matches_created += 1

        completed_ts = datetime.now(UTC)
        src_row.last_collected_at = completed_ts
        config.last_synced_at = completed_ts
        config.last_tested_at = completed_ts
        config.lifecycle_state = (
            ConnectorLifecycleState.DEGRADED.value
            if collected.rate_limited
            else ConnectorLifecycleState.ACTIVE.value
        )
        config.last_error = None

        collection_job.items_discovered = len(collected.products)
        collection_job.items_extracted = items_normalized
        collection_job.prices_recorded = prices_recorded
        collection_job.errors_count = errors_count
        collection_job.status = (
            CollectionJobStatus.PARTIALLY_COMPLETED.value
            if errors_count > 0 and items_normalized > 0
            else CollectionJobStatus.COMPLETED.value
        )
        collection_job.completed_at = completed_ts

        sync_run.items_discovered = len(collected.products)
        sync_run.items_normalized = items_normalized
        sync_run.prices_recorded = prices_recorded
        sync_run.reviews_recorded = reviews_recorded
        sync_run.matches_created = matches_created
        sync_run.errors_count = errors_count
        sync_run.status = (
            "partially_completed" if errors_count > 0 and items_normalized > 0 else "completed"
        )
        sync_run.completed_at = completed_ts
        sync_run.provenance_summary = {
            "provenance_origin": collected.provenance_origin.value,
            "transformation_version": UnifiedNormalizationPipeline.TRANSFORMATION_VERSION,
            "license_notes": adapter.descriptor.license_notes,
            "warnings": collected.warnings,
            "policy": decision.policy_snapshot,
            "provider_metadata": collected.provider_metadata,
        }

        await _add_sync_event(
            session,
            organization_id=config.organization_id,
            sync_run_id=sync_run.id,
            stage="complete",
            level="info",
            message=(
                f"Sync completed: {items_normalized} products, {prices_recorded} prices, "
                f"{reviews_recorded} reviews, {matches_created} candidate matches."
            ),
        )

        # Refresh materialized MarketSourceCoverage row when market resolved
        eff_mkt_id = market.id if market else config.market_id
        if eff_mkt_id is not None:
            cov_data = await self._quality.evaluate_coverage(
                session, organization_id=config.organization_id
            )
            mkt_match = next(
                (m for m in cov_data["markets"] if m["market_id"] == str(eff_mkt_id)), None
            )
            if mkt_match is not None:
                cov_row = (
                    await session.execute(
                        select(MarketSourceCoverage).where(
                            MarketSourceCoverage.organization_id == config.organization_id,
                            MarketSourceCoverage.market_id == eff_mkt_id,
                            MarketSourceCoverage.connector_key == adapter.descriptor.connector_key,
                        )
                    )
                ).scalar_one_or_none()
                if cov_row is None:
                    cov_row = MarketSourceCoverage(
                        organization_id=config.organization_id,
                        market_id=eff_mkt_id,
                        connector_key=adapter.descriptor.connector_key,
                        availability_state=mkt_match["availability_state"],
                    )
                    session.add(cov_row)
                cov_row.availability_state = mkt_match["availability_state"]
                cov_row.product_count = mkt_match["product_count"]
                cov_row.price_count = mkt_match["price_count"]
                cov_row.review_count = mkt_match["review_count"]
                cov_row.last_synced_at = completed_ts
                cov_row.component_metrics = cov_data["summary"]["trust_components"]
                cov_row.coverage_notes = mkt_match["explanations"]

        await session.commit()
        await session.refresh(sync_run)
        return sync_run
