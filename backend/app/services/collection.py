"""Business services for sources, collection jobs, products, prices, and proxies."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.collectors.registry import SourceRegistry, build_default_registry
from app.collectors.sources.base_source import SourceConfigurationError
from app.core.config import get_settings
from app.core.exceptions import NotFoundError
from app.jobs.manager import JobManager
from app.models.collection_job import CollectionJob, CollectionJobStatus
from app.models.membership import OrganizationRole
from app.models.product import Product
from app.models.user import User
from app.proxy.health import ProxyHealthService
from app.proxy.manager import ProxyManager
from app.repositories.collection import (
    CollectionJobRepository,
    ProductRepository,
    ResearchSourceRepository,
    resolve_market_by_country_code,
)
from app.repositories.market import MarketRepository
from app.repositories.organization import OrganizationRepository
from app.repositories.research_project import ResearchProjectRepository
from app.schemas.collection import (
    CollectionErrorRead,
    CollectionJobCreate,
    CollectionJobDetailRead,
    CollectionJobRead,
    PriceObservationRead,
    ProductDetailRead,
    ProductRead,
    ProductVariantRead,
    ProxyHealthResponse,
    ResearchSourceRead,
)
from app.services.common import require_organization_membership

WRITE_ROLES = {OrganizationRole.OWNER, OrganizationRole.ADMIN, OrganizationRole.MEMBER}


class SourceService:
    """Manages registered and database-backed data acquisition sources."""

    def __init__(
        self,
        session: AsyncSession,
        *,
        registry: SourceRegistry | None = None,
    ) -> None:
        self.session = session
        self.repo = ResearchSourceRepository(session)
        self.registry = registry or build_default_registry(get_settings())

    async def sync_and_list(self) -> list[ResearchSourceRead]:
        for connector in self.registry.list_sources():
            await self.repo.upsert_from_descriptor(connector.describe())
        await self.session.commit()
        sources = await self.repo.list_all()
        return [ResearchSourceRead.model_validate(item) for item in sources]

    async def get_source(self, source_id: UUID) -> ResearchSourceRead:
        source = await self.repo.get_by_id(source_id)
        if source is None:
            raise NotFoundError("Data source not found")
        return ResearchSourceRead.model_validate(source)


class CollectionService:
    """Authorizes and dispatches collection jobs and queries job outcomes."""

    def __init__(
        self,
        session: AsyncSession,
        *,
        job_manager: JobManager,
        registry: SourceRegistry | None = None,
    ) -> None:
        self.session = session
        self.job_manager = job_manager
        self.registry = registry or job_manager.registry
        self.job_repo = CollectionJobRepository(session)
        self.source_repo = ResearchSourceRepository(session)
        self.market_repo = MarketRepository(session)
        self.project_repo = ResearchProjectRepository(session)
        self.org_repo = OrganizationRepository(session)

    async def create_job(self, user: User, payload: CollectionJobCreate) -> CollectionJobRead:
        await require_organization_membership(
            self.session,
            organization_id=payload.organization_id,
            user_id=user.id,
            allowed_roles=WRITE_ROLES,
        )

        if payload.idempotency_key:
            existing = await self.job_repo.get_by_idempotency_key(
                organization_id=payload.organization_id,
                idempotency_key=payload.idempotency_key,
            )
            if existing is not None:
                return self._to_job_read(existing)

        # Ensure registered connectors exist in DB metadata
        for connector in self.registry.list_sources():
            await self.source_repo.upsert_from_descriptor(connector.describe())

        source = None
        if payload.source_id is not None:
            source = await self.source_repo.get_by_id(payload.source_id)
        elif payload.source_key:
            source = await self.source_repo.get_by_key(payload.source_key)
        else:
            raise SourceConfigurationError("Either source_id or source_key must be provided")

        if source is None or not source.is_active:
            raise NotFoundError("Active data source not found")

        if not self.registry.has(source.source_key):
            raise SourceConfigurationError(
                f"Connector '{source.source_key}' is not enabled on this worker"
            )

        if payload.collection_method.value not in source.supported_methods:
            raise SourceConfigurationError(
                f"Source '{source.source_key}' does not support method "
                f"'{payload.collection_method.value}'"
            )

        market = None
        if payload.market_id is not None:
            market = await self.market_repo.get_by_id(payload.market_id)
            if market is None:
                raise NotFoundError("Target market not found")
        elif payload.country_code is not None:
            market = await resolve_market_by_country_code(self.session, payload.country_code)
            if market is None:
                raise NotFoundError(f"Market for country '{payload.country_code}' not found")

        if payload.project_id is not None:
            project = await self.project_repo.get_by_id(payload.project_id)
            if project is None or project.organization_id != payload.organization_id:
                raise NotFoundError("Research project not found in organization")

        job = await self.job_repo.create(
            organization_id=payload.organization_id,
            project_id=payload.project_id,
            market_id=market.id if market else None,
            source_id=source.id,
            created_by_id=user.id,
            idempotency_key=payload.idempotency_key,
            query=payload.query,
            target_url=payload.target_url,
            collection_method=payload.collection_method.value,
            use_proxy=payload.use_proxy,
            max_items=payload.max_items,
            status=CollectionJobStatus.PENDING.value,
            max_attempts=self.job_manager.settings.job_default_max_attempts,
        )
        enqueued = await self.job_manager.enqueue_job(self.session, job)
        return self._to_job_read(enqueued)

    async def list_jobs(
        self,
        user: User,
        *,
        organization_id: UUID | None = None,
        project_id: UUID | None = None,
        status: CollectionJobStatus | None = None,
    ) -> list[CollectionJobRead]:
        org_ids = await self._resolve_org_scope(user, organization_id)
        jobs = await self.job_repo.list_for_organizations(
            org_ids,
            project_id=project_id,
            status=status,
        )
        return [self._to_job_read(job) for job in jobs]

    async def get_job(self, user: User, job_id: UUID) -> CollectionJobDetailRead:
        job = await self.job_repo.get_by_id(job_id, include_errors=True)
        if job is None:
            raise NotFoundError("Collection job not found")
        await require_organization_membership(
            self.session,
            organization_id=job.organization_id,
            user_id=user.id,
        )
        base = self._to_job_read(job)
        return CollectionJobDetailRead(
            **base.model_dump(),
            errors=[CollectionErrorRead.model_validate(err) for err in job.errors],
        )

    async def cancel_job(self, user: User, job_id: UUID) -> CollectionJobRead:
        job = await self.job_repo.get_by_id(job_id)
        if job is None:
            raise NotFoundError("Collection job not found")
        await require_organization_membership(
            self.session,
            organization_id=job.organization_id,
            user_id=user.id,
            allowed_roles=WRITE_ROLES,
        )
        cancelled = await self.job_manager.cancel_job(self.session, job)
        return self._to_job_read(cancelled)

    async def _resolve_org_scope(self, user: User, organization_id: UUID | None) -> list[UUID]:
        if organization_id is not None:
            await require_organization_membership(
                self.session,
                organization_id=organization_id,
                user_id=user.id,
            )
            return [organization_id]
        rows = await self.org_repo.list_for_user(user.id)
        return [org.id for org, _ in rows]

    @staticmethod
    def _to_job_read(job: CollectionJob) -> CollectionJobRead:
        return CollectionJobRead(
            id=job.id,
            organization_id=job.organization_id,
            project_id=job.project_id,
            market_id=job.market_id,
            source_id=job.source_id,
            source_key=job.source.source_key if job.source else None,
            market_code=job.market.code if job.market else None,
            idempotency_key=job.idempotency_key,
            query=job.query,
            target_url=job.target_url,
            collection_method=job.collection_method,
            use_proxy=job.use_proxy,
            max_items=job.max_items,
            status=CollectionJobStatus(job.status),
            attempts=job.attempts,
            max_attempts=job.max_attempts,
            items_discovered=job.items_discovered,
            items_extracted=job.items_extracted,
            prices_recorded=job.prices_recorded,
            errors_count=job.errors_count,
            started_at=job.started_at,
            completed_at=job.completed_at,
            cancelled_at=job.cancelled_at,
            error_summary=job.error_summary,
            created_at=job.created_at,
            updated_at=job.updated_at,
        )


class ProductQueryService:
    """Queries normalized products, variants, and historical price observations."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.product_repo = ProductRepository(session)
        self.org_repo = OrganizationRepository(session)

    async def list_products(
        self,
        user: User,
        *,
        organization_id: UUID | None = None,
        project_id: UUID | None = None,
        market_id: UUID | None = None,
        source_id: UUID | None = None,
        search: str | None = None,
    ) -> list[ProductRead]:
        if organization_id is not None:
            await require_organization_membership(
                self.session,
                organization_id=organization_id,
                user_id=user.id,
            )
            org_ids = [organization_id]
        else:
            rows = await self.org_repo.list_for_user(user.id)
            org_ids = [org.id for org, _ in rows]

        products = await self.product_repo.list_for_organizations(
            org_ids,
            project_id=project_id,
            market_id=market_id,
            source_id=source_id,
            search=search,
        )
        results: list[ProductRead] = []
        for product in products:
            latest_price = await self.product_repo.get_latest_price(product.id)
            results.append(self._to_product_read(product, latest_price))
        return results

    async def get_product(self, user: User, product_id: UUID) -> ProductDetailRead:
        product = await self.product_repo.get_by_id(product_id, include_details=True)
        if product is None:
            raise NotFoundError("Product not found")
        await require_organization_membership(
            self.session,
            organization_id=product.organization_id,
            user_id=user.id,
        )
        latest_price = await self.product_repo.get_latest_price(product.id)
        base = self._to_product_read(product, latest_price)
        return ProductDetailRead(
            **base.model_dump(),
            variants=[ProductVariantRead.model_validate(v) for v in product.variants],
            raw_attributes=product.raw_attributes,
        )

    async def list_product_prices(
        self,
        user: User,
        product_id: UUID,
        *,
        market_id: UUID | None = None,
    ) -> list[PriceObservationRead]:
        product = await self.product_repo.get_by_id(product_id)
        if product is None:
            raise NotFoundError("Product not found")
        await require_organization_membership(
            self.session,
            organization_id=product.organization_id,
            user_id=user.id,
        )
        observations = await self.product_repo.list_prices_for_product(
            product.id,
            market_id=market_id,
        )
        return [self._to_price_read(obs) for obs in observations]

    @staticmethod
    def _to_price_read(obs) -> PriceObservationRead:
        return PriceObservationRead(
            id=obs.id,
            product_id=obs.product_id,
            variant_id=obs.variant_id,
            market_id=obs.market_id,
            market_code=obs.market.code if obs.market else None,
            source_id=obs.source_id,
            job_id=obs.job_id,
            price_amount=obs.price_amount,
            original_price_amount=obs.original_price_amount,
            currency_code=obs.currency_code,
            normalized_currency_code=obs.normalized_currency_code,
            normalized_price_amount=obs.normalized_price_amount,
            exchange_rate_used=obs.exchange_rate_used,
            exchange_rate_timestamp=obs.exchange_rate_timestamp,
            conversion_status=obs.conversion_status,
            is_discounted=obs.is_discounted,
            tax_included=obs.tax_included,
            shipping_info=obs.shipping_info,
            availability=obs.availability,
            data_quality_status=obs.data_quality_status,
            source_url=obs.source_url,
            observed_at=obs.observed_at,
            created_at=obs.created_at,
        )

    def _to_product_read(self, product: Product, latest_price) -> ProductRead:
        return ProductRead(
            id=product.id,
            organization_id=product.organization_id,
            project_id=product.project_id,
            competitor_id=product.competitor_id,
            competitor_name=product.competitor.name if product.competitor else None,
            market_id=product.market_id,
            market_code=product.market.code if product.market else None,
            source_id=product.source_id,
            source_key=product.source.source_key if product.source else None,
            external_id=product.external_id,
            title=product.title,
            brand=product.brand,
            description=product.description,
            product_url=product.product_url,
            image_urls=product.image_urls,
            category=product.category,
            model_number=product.model_number,
            sku=product.sku,
            gtin=product.gtin,
            specifications=product.specifications,
            availability=product.availability,
            data_quality_status=product.data_quality_status,
            source_url=product.source_url,
            collected_at=product.collected_at,
            created_at=product.created_at,
            latest_price=self._to_price_read(latest_price) if latest_price is not None else None,
        )


class ProxyStatusService:
    """Provides sanitized proxy configuration and health checks."""

    def __init__(self, proxy_manager: ProxyManager) -> None:
        self.health_service = ProxyHealthService(proxy_manager)

    async def get_health(
        self,
        *,
        country_code: str | None = None,
        run_live_probe: bool = False,
    ) -> ProxyHealthResponse:
        payload = await self.health_service.check_health(
            country_code=country_code,
            run_live_probe=run_live_probe,
        )
        return ProxyHealthResponse.model_validate(payload)
