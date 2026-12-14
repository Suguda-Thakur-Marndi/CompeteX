"""Collection pipeline orchestrator connecting sources, proxies, validation, and storage."""

import asyncio
import logging
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.collectors.base import CollectionMethod, CollectionRequest
from app.collectors.browser.playwright_client import (
    BrowserCollectionError,
    PlaywrightCollectionClient,
)
from app.collectors.http.client import AsyncHttpCollectionClient, HttpCollectionError
from app.collectors.normalization.currency_normalizer import CurrencyNormalizer
from app.collectors.normalization.product_normalizer import ProductNormalizer
from app.collectors.registry import SourceRegistry
from app.collectors.sources.base_source import SourceConfigurationError
from app.collectors.storage.evidence_storage import EvidenceStorage
from app.collectors.validation.price_validator import PriceValidator
from app.collectors.validation.product_validator import EvidenceValidator, ProductValidator
from app.models.collection_job import CollectionJob, CollectionJobStatus
from app.proxy.config import ProxyEndpoint
from app.proxy.exceptions import ProxyError
from app.proxy.manager import ProxyManager
from app.repositories.collection import (
    CollectionJobRepository,
    CompetitorRepository,
    ProductRepository,
    resolve_market_by_country_code,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class CollectionExecutionSummary:
    """Outcome counters and final status produced by a CollectionManager run."""

    status: CollectionJobStatus
    items_discovered: int
    items_extracted: int
    prices_recorded: int
    errors_count: int
    error_summary: str | None = None


class CollectionManager:
    """Executes source collection jobs end-to-end without source-specific coupling."""

    def __init__(
        self,
        *,
        registry: SourceRegistry,
        proxy_manager: ProxyManager,
        http_client: AsyncHttpCollectionClient,
        evidence_storage: EvidenceStorage,
        browser_client: PlaywrightCollectionClient | None = None,
    ) -> None:
        self.registry = registry
        self.proxy_manager = proxy_manager
        self.http_client = http_client
        self.browser_client = browser_client
        self.evidence_storage = evidence_storage
        self.product_normalizer = ProductNormalizer()
        self.product_validator = ProductValidator()

    async def execute_job(
        self,
        session: AsyncSession,
        job: CollectionJob,
        *,
        cancel_event: asyncio.Event | None = None,
    ) -> CollectionExecutionSummary:
        """Run a persisted CollectionJob and store evidence, products, prices, and errors."""
        job_repo = CollectionJobRepository(session)
        competitor_repo = CompetitorRepository(session)
        product_repo = ProductRepository(session)

        source_model = job.source
        market_model = job.market
        country_code = market_model.country_code if market_model else "US"
        currency_code = market_model.currency_code if market_model else "USD"

        connector = self.registry.get(source_model.source_key)
        request = CollectionRequest(
            organization_id=job.organization_id,
            job_id=job.id,
            country_code=country_code,
            currency_code=currency_code,
            collection_method=CollectionMethod(job.collection_method),
            query=job.query,
            target_url=job.target_url,
            max_items=job.max_items,
            use_proxy=job.use_proxy or source_model.requires_proxy,
            session_id=str(job.id),
        )

        proxy: ProxyEndpoint | None = None
        if request.use_proxy:
            try:
                proxy = await self.proxy_manager.get_proxy(
                    country_code=request.country_code,
                    session_id=str(job.id),
                )
            except ProxyError as exc:
                await job_repo.add_error(
                    organization_id=job.organization_id,
                    job_id=job.id,
                    source_id=source_model.id,
                    stage="proxy",
                    error_code=exc.code,
                    message=exc.message,
                    retryable=False,
                )
                return CollectionExecutionSummary(
                    status=CollectionJobStatus.FAILED,
                    items_discovered=0,
                    items_extracted=0,
                    prices_recorded=0,
                    errors_count=1,
                    error_summary=exc.message,
                )

        try:
            connector.validate_configuration(request)
            result = await connector.collect(
                request,
                http_client=self.http_client,
                browser_client=self.browser_client,
                proxy=proxy,
                cancel_event=cancel_event,
            )
            if proxy is not None:
                self.proxy_manager.record_success()
        except (SourceConfigurationError, HttpCollectionError, BrowserCollectionError) as exc:
            if proxy is not None:
                self.proxy_manager.record_failure(exc.message)
            await job_repo.add_error(
                organization_id=job.organization_id,
                job_id=job.id,
                source_id=source_model.id,
                stage="fetch",
                error_code=exc.code,
                message=exc.message,
                target_url=getattr(exc, "target_url", job.target_url),
                retryable=getattr(exc, "retryable", False),
            )
            return CollectionExecutionSummary(
                status=CollectionJobStatus.FAILED,
                items_discovered=0,
                items_extracted=0,
                prices_recorded=0,
                errors_count=1,
                error_summary=exc.message,
            )

        primary_evidence_id = None
        errors_count = 0

        for stage_error in result.errors:
            errors_count += 1
            await job_repo.add_error(
                organization_id=job.organization_id,
                job_id=job.id,
                source_id=source_model.id,
                stage=stage_error.stage,
                error_code=stage_error.error_code,
                message=stage_error.message,
                target_url=stage_error.target_url,
                retryable=stage_error.retryable,
                details=stage_error.details,
            )

        for evidence in result.evidence:
            ev_report = EvidenceValidator.validate(evidence, source_key=source_model.source_key)
            if not ev_report.is_valid:
                errors_count += 1
                await job_repo.add_error(
                    organization_id=job.organization_id,
                    job_id=job.id,
                    source_id=source_model.id,
                    stage="evidence",
                    error_code="INVALID_EVIDENCE",
                    message="; ".join(ev_report.issues),
                    target_url=evidence.source_url,
                    retryable=False,
                )
                continue

            stored_ref = await self.evidence_storage.store(
                organization_id=job.organization_id,
                job_id=job.id,
                payload=evidence,
            )
            ev_model = await job_repo.add_evidence(
                organization_id=job.organization_id,
                job_id=job.id,
                source_id=source_model.id,
                source_url=evidence.source_url,
                storage_backend=stored_ref.storage_backend,
                storage_uri=stored_ref.storage_uri,
                content_type=stored_ref.content_type,
                byte_size=stored_ref.byte_size,
                sha256_checksum=stored_ref.sha256_checksum,
                http_status=evidence.http_status,
                extraction_status=evidence.extraction_status,
                captured_at=evidence.captured_at,
            )
            if primary_evidence_id is None:
                primary_evidence_id = ev_model.id

        currency_normalizer = CurrencyNormalizer(target_currency=currency_code)
        price_validator = PriceValidator(currency_normalizer=currency_normalizer)

        items_extracted = 0
        prices_recorded = 0
        market_cache: dict[str, object] = {}

        for candidate in result.products:
            normalized_candidate = self.product_normalizer.normalize(candidate)
            report = self.product_validator.validate(normalized_candidate)
            if not report.is_valid:
                errors_count += 1
                await job_repo.add_error(
                    organization_id=job.organization_id,
                    job_id=job.id,
                    source_id=source_model.id,
                    stage="validate",
                    error_code="INVALID_PRODUCT",
                    message="; ".join(report.issues),
                    target_url=normalized_candidate.product_url,
                    retryable=False,
                )
                continue

            competitor_id = None
            if normalized_candidate.competitor_name:
                competitor = await competitor_repo.get_or_create(
                    organization_id=job.organization_id,
                    market_id=job.market_id,
                    name=normalized_candidate.competitor_name,
                    domain=normalized_candidate.competitor_domain,
                    source_key=source_model.source_key,
                )
                competitor_id = competitor.id

            product_market_id = job.market_id
            if product_market_id is None and normalized_candidate.country_code:
                resolved_market = await self._resolve_cached_market(
                    session,
                    market_cache,
                    normalized_candidate.country_code,
                )
                product_market_id = resolved_market.id if resolved_market else None

            product = await product_repo.upsert_product(
                organization_id=job.organization_id,
                project_id=job.project_id,
                competitor_id=competitor_id,
                market_id=product_market_id,
                source_id=source_model.id,
                external_id=normalized_candidate.external_id,
                fields={
                    "title": normalized_candidate.title[:500],
                    "brand": (
                        normalized_candidate.brand[:200] if normalized_candidate.brand else None
                    ),
                    "description": normalized_candidate.description,
                    "product_url": normalized_candidate.product_url[:1000],
                    "image_urls": normalized_candidate.image_urls,
                    "category": (
                        normalized_candidate.category[:255]
                        if normalized_candidate.category
                        else None
                    ),
                    "model_number": (
                        normalized_candidate.model_number[:120]
                        if normalized_candidate.model_number
                        else None
                    ),
                    "sku": normalized_candidate.sku[:120] if normalized_candidate.sku else None,
                    "gtin": normalized_candidate.gtin[:64] if normalized_candidate.gtin else None,
                    "specifications": normalized_candidate.specifications,
                    "availability": normalized_candidate.availability,
                    "data_quality_status": report.status.value,
                    "source_url": normalized_candidate.source_url[:1000],
                    "collected_at": normalized_candidate.collected_at,
                    "raw_attributes": normalized_candidate.raw_attributes,
                },
                variants=[
                    {
                        "sku": variant.sku,
                        "gtin": variant.gtin,
                        "title": variant.title[:300],
                        "attributes": variant.attributes,
                        "availability": variant.availability,
                        "variant_url": variant.variant_url,
                    }
                    for variant in normalized_candidate.variants
                ],
            )
            items_extracted += 1

            for price_candidate in normalized_candidate.prices:
                price_report, normalized_price = price_validator.validate_and_normalize(
                    price_candidate,
                    expected_country=normalized_candidate.country_code,
                )
                if not price_report.is_valid or normalized_price is None:
                    errors_count += 1
                    await job_repo.add_error(
                        organization_id=job.organization_id,
                        job_id=job.id,
                        source_id=source_model.id,
                        stage="validate_price",
                        error_code="INVALID_PRICE",
                        message="; ".join(price_report.issues),
                        target_url=price_candidate.source_url,
                        retryable=False,
                    )
                    continue

                price_market_id = product_market_id
                if price_candidate.country_code:
                    price_market = await self._resolve_cached_market(
                        session,
                        market_cache,
                        price_candidate.country_code,
                    )
                    if price_market is not None:
                        price_market_id = price_market.id

                _, created = await product_repo.record_price_observation(
                    organization_id=job.organization_id,
                    product_id=product.id,
                    variant_id=None,
                    market_id=price_market_id,
                    source_id=source_model.id,
                    job_id=job.id,
                    evidence_id=primary_evidence_id,
                    price_amount=normalized_price.price_amount,
                    original_price_amount=normalized_price.original_price_amount,
                    currency_code=normalized_price.currency_code,
                    normalized_currency_code=normalized_price.normalized_currency_code,
                    normalized_price_amount=normalized_price.normalized_price_amount,
                    exchange_rate_used=normalized_price.exchange_rate_used,
                    exchange_rate_timestamp=normalized_price.exchange_rate_timestamp,
                    conversion_status=normalized_price.conversion_status,
                    is_discounted=price_candidate.is_discounted,
                    tax_included=price_candidate.tax_included,
                    shipping_info=price_candidate.shipping_info,
                    availability=price_candidate.availability,
                    data_quality_status=price_report.status.value,
                    source_url=price_candidate.source_url[:1000],
                    observed_at=price_candidate.observed_at,
                )
                if created:
                    prices_recorded += 1

        if items_extracted > 0:
            source_model.last_collected_at = datetime.now(UTC)

        if errors_count > 0 and items_extracted > 0:
            final_status = CollectionJobStatus.PARTIALLY_COMPLETED
            summary = (
                f"Collected {items_extracted} products with {errors_count} stage/validation errors"
            )
        elif errors_count > 0 and items_extracted == 0:
            final_status = CollectionJobStatus.FAILED
            summary = f"Collection failed with {errors_count} errors"
        else:
            final_status = CollectionJobStatus.COMPLETED
            summary = None

        return CollectionExecutionSummary(
            status=final_status,
            items_discovered=result.items_discovered,
            items_extracted=items_extracted,
            prices_recorded=prices_recorded,
            errors_count=errors_count,
            error_summary=summary,
        )

    @staticmethod
    async def _resolve_cached_market(
        session: AsyncSession,
        cache: dict[str, object],
        country_code: str,
    ):
        key = country_code.strip().upper()
        if key not in cache:
            cache[key] = await resolve_market_by_country_code(session, key)
        return cache[key]
