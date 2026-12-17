"""Repositories for Phase 2 data acquisition entities."""

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.collection_job import (
    CollectionError,
    CollectionJob,
    CollectionJobStatus,
    RawEvidenceMetadata,
)
from app.models.competitor import Competitor
from app.models.market import Market
from app.models.price_observation import PriceObservation
from app.models.product import Product, ProductVariant
from app.models.research_source import ResearchSource
from app.services.common import generate_unique_slug


class ResearchSourceRepository:
    """Queries and updates for ResearchSource definitions."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def list_all(self) -> list[ResearchSource]:
        result = await self.session.execute(
            select(ResearchSource).order_by(ResearchSource.name.asc())
        )
        return list(result.scalars().all())

    async def get_by_id(self, source_id: UUID) -> ResearchSource | None:
        result = await self.session.execute(
            select(ResearchSource).where(ResearchSource.id == source_id)
        )
        return result.scalar_one_or_none()

    async def get_by_key(self, source_key: str) -> ResearchSource | None:
        result = await self.session.execute(
            select(ResearchSource).where(ResearchSource.source_key == source_key.strip().lower())
        )
        return result.scalar_one_or_none()

    async def upsert_from_descriptor(self, descriptor: dict[str, Any]) -> ResearchSource:
        existing = await self.get_by_key(descriptor["source_key"])
        if existing is not None:
            if descriptor.get("permissions_notes"):
                existing.permissions_notes = descriptor["permissions_notes"]
            if descriptor.get("config_metadata"):
                existing.config_metadata = dict(descriptor["config_metadata"])
            return existing
        source = ResearchSource(
            source_key=descriptor["source_key"],
            name=descriptor["name"],
            source_type=descriptor["source_type"],
            base_url=descriptor["base_url"],
            supported_countries=descriptor["supported_countries"],
            supported_methods=descriptor["supported_methods"],
            requires_proxy=descriptor["requires_proxy"],
            permissions_notes=descriptor.get("permissions_notes"),
            config_metadata=dict(descriptor.get("config_metadata") or {}),
        )
        self.session.add(source)
        await self.session.flush()
        return source


class CollectionJobRepository:
    """Queries and persistence for CollectionJob, evidence metadata, and errors."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_id(
        self,
        job_id: UUID,
        *,
        include_errors: bool = False,
    ) -> CollectionJob | None:
        stmt = select(CollectionJob).options(
            selectinload(CollectionJob.source),
            selectinload(CollectionJob.market),
        )
        if include_errors:
            stmt = stmt.options(selectinload(CollectionJob.errors))
        stmt = stmt.where(CollectionJob.id == job_id)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_idempotency_key(
        self,
        *,
        organization_id: UUID,
        idempotency_key: str,
    ) -> CollectionJob | None:
        stmt = (
            select(CollectionJob)
            .options(selectinload(CollectionJob.source), selectinload(CollectionJob.market))
            .where(
                CollectionJob.organization_id == organization_id,
                CollectionJob.idempotency_key == idempotency_key,
            )
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_for_organizations(
        self,
        organization_ids: list[UUID],
        *,
        project_id: UUID | None = None,
        status: CollectionJobStatus | None = None,
        limit: int = 50,
    ) -> list[CollectionJob]:
        if not organization_ids:
            return []
        stmt = (
            select(CollectionJob)
            .options(selectinload(CollectionJob.source), selectinload(CollectionJob.market))
            .where(CollectionJob.organization_id.in_(organization_ids))
        )
        if project_id is not None:
            stmt = stmt.where(CollectionJob.project_id == project_id)
        if status is not None:
            stmt = stmt.where(CollectionJob.status == status.value)
        stmt = stmt.order_by(desc(CollectionJob.created_at)).limit(limit)
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def list_recoverable_jobs(self) -> list[CollectionJob]:
        stmt = select(CollectionJob).where(
            CollectionJob.status.in_(
                [
                    CollectionJobStatus.PENDING.value,
                    CollectionJobStatus.QUEUED.value,
                    CollectionJobStatus.RUNNING.value,
                ]
            )
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def create(self, **fields: Any) -> CollectionJob:
        job = CollectionJob(**fields)
        self.session.add(job)
        await self.session.flush()
        loaded = await self.get_by_id(job.id)
        return loaded if loaded is not None else job

    async def add_evidence(self, **fields: Any) -> RawEvidenceMetadata:
        evidence = RawEvidenceMetadata(**fields)
        self.session.add(evidence)
        await self.session.flush()
        return evidence

    async def add_error(self, **fields: Any) -> CollectionError:
        err = CollectionError(**fields)
        self.session.add(err)
        await self.session.flush()
        return err


class CompetitorRepository:
    """Queries and upsert operations for Competitor records."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_org_and_slug(
        self,
        *,
        organization_id: UUID,
        slug: str,
    ) -> Competitor | None:
        stmt = select(Competitor).where(
            Competitor.organization_id == organization_id,
            Competitor.slug == slug,
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_or_create(
        self,
        *,
        organization_id: UUID,
        market_id: UUID | None,
        name: str,
        domain: str | None,
        source_key: str,
    ) -> Competitor:
        cleaned_name = name.strip()[:200]
        slug = await generate_unique_slug(
            cleaned_name,
            lambda _: self._false(),
            fallback="competitor",
        )
        existing = await self.get_by_org_and_slug(organization_id=organization_id, slug=slug)
        if existing is not None:
            if domain and not existing.domain:
                existing.domain = domain[:255]
                await self.session.flush()
            return existing

        competitor = Competitor(
            organization_id=organization_id,
            market_id=market_id,
            name=cleaned_name,
            slug=slug,
            domain=domain[:255] if domain else None,
            source_key=source_key,
        )
        self.session.add(competitor)
        await self.session.flush()
        return competitor

    @staticmethod
    async def _false() -> bool:
        return False


class ProductRepository:
    """Queries and persistence operations for Product, Variant, and PriceObservation entities."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_id(
        self,
        product_id: UUID,
        *,
        include_details: bool = False,
    ) -> Product | None:
        stmt = select(Product).options(
            selectinload(Product.market),
            selectinload(Product.source),
            selectinload(Product.competitor),
        )
        if include_details:
            stmt = stmt.options(selectinload(Product.variants))
        stmt = stmt.where(Product.id == product_id)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_org_source_external_id(
        self,
        *,
        organization_id: UUID,
        source_id: UUID,
        external_id: str,
    ) -> Product | None:
        stmt = (
            select(Product)
            .options(selectinload(Product.variants))
            .where(
                Product.organization_id == organization_id,
                Product.source_id == source_id,
                Product.external_id == external_id,
            )
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_for_organizations(
        self,
        organization_ids: list[UUID],
        *,
        project_id: UUID | None = None,
        market_id: UUID | None = None,
        source_id: UUID | None = None,
        search: str | None = None,
        limit: int = 50,
    ) -> list[Product]:
        if not organization_ids:
            return []
        stmt = (
            select(Product)
            .options(
                selectinload(Product.market),
                selectinload(Product.source),
                selectinload(Product.competitor),
            )
            .where(Product.organization_id.in_(organization_ids))
        )
        if project_id is not None:
            stmt = stmt.where(Product.project_id == project_id)
        if market_id is not None:
            stmt = stmt.where(Product.market_id == market_id)
        if source_id is not None:
            stmt = stmt.where(Product.source_id == source_id)
        if search:
            pattern = f"%{search.strip()}%"
            stmt = stmt.where(Product.title.ilike(pattern) | Product.brand.ilike(pattern))

        stmt = stmt.order_by(desc(Product.collected_at)).limit(limit)
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def upsert_product(
        self,
        *,
        organization_id: UUID,
        project_id: UUID | None,
        competitor_id: UUID | None,
        market_id: UUID | None,
        source_id: UUID,
        external_id: str,
        fields: dict[str, Any],
        variants: list[dict[str, Any]],
    ) -> Product:
        existing = await self.get_by_org_source_external_id(
            organization_id=organization_id,
            source_id=source_id,
            external_id=external_id,
        )
        if existing is None:
            product = Product(
                organization_id=organization_id,
                project_id=project_id,
                competitor_id=competitor_id,
                market_id=market_id,
                source_id=source_id,
                external_id=external_id,
                **fields,
            )
            self.session.add(product)
            await self.session.flush()
            for variant_fields in variants:
                self.session.add(ProductVariant(product_id=product.id, **variant_fields))
            await self.session.flush()
            return product

        for key, value in fields.items():
            if value is not None or key in ("collected_at", "data_quality_status"):
                setattr(existing, key, value)
        if project_id is not None:
            existing.project_id = project_id
        if competitor_id is not None:
            existing.competitor_id = competitor_id
        if market_id is not None:
            existing.market_id = market_id
        await self.session.flush()
        return existing

    async def get_latest_price(self, product_id: UUID) -> PriceObservation | None:
        stmt = (
            select(PriceObservation)
            .options(selectinload(PriceObservation.market))
            .where(PriceObservation.product_id == product_id)
            .order_by(desc(PriceObservation.observed_at), desc(PriceObservation.created_at))
            .limit(1)
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_prices_for_product(
        self,
        product_id: UUID,
        *,
        market_id: UUID | None = None,
        limit: int = 100,
    ) -> list[PriceObservation]:
        stmt = (
            select(PriceObservation)
            .options(selectinload(PriceObservation.market))
            .where(PriceObservation.product_id == product_id)
        )
        if market_id is not None:
            stmt = stmt.where(PriceObservation.market_id == market_id)
        stmt = stmt.order_by(
            desc(PriceObservation.observed_at), desc(PriceObservation.created_at)
        ).limit(limit)
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def record_price_observation(
        self,
        *,
        organization_id: UUID,
        product_id: UUID,
        variant_id: UUID | None,
        market_id: UUID | None,
        source_id: UUID,
        job_id: UUID | None,
        evidence_id: UUID | None,
        price_amount: Decimal,
        original_price_amount: Decimal | None,
        currency_code: str,
        normalized_currency_code: str | None,
        normalized_price_amount: Decimal | None,
        exchange_rate_used: Decimal | None,
        exchange_rate_timestamp: datetime | None,
        conversion_status: str,
        is_discounted: bool,
        tax_included: bool | None,
        shipping_info: str | None,
        availability: str | None,
        data_quality_status: str,
        source_url: str,
        observed_at: datetime,
    ) -> tuple[PriceObservation, bool]:
        """Append a new PriceObservation row without overwriting historical rows."""
        dup_stmt = select(PriceObservation).where(
            PriceObservation.product_id == product_id,
            PriceObservation.source_url == source_url,
            PriceObservation.observed_at == observed_at,
            PriceObservation.price_amount == price_amount,
            PriceObservation.currency_code == currency_code,
        )
        existing = (await self.session.execute(dup_stmt)).scalar_one_or_none()
        if existing is not None:
            return existing, False

        observation = PriceObservation(
            organization_id=organization_id,
            product_id=product_id,
            variant_id=variant_id,
            market_id=market_id,
            source_id=source_id,
            job_id=job_id,
            evidence_id=evidence_id,
            price_amount=price_amount,
            original_price_amount=original_price_amount,
            currency_code=currency_code,
            normalized_currency_code=normalized_currency_code,
            normalized_price_amount=normalized_price_amount,
            exchange_rate_used=exchange_rate_used,
            exchange_rate_timestamp=exchange_rate_timestamp,
            conversion_status=conversion_status,
            is_discounted=is_discounted,
            tax_included=tax_included,
            shipping_info=shipping_info,
            availability=availability,
            data_quality_status=data_quality_status,
            source_url=source_url,
            observed_at=observed_at,
            created_at=datetime.now(UTC),
        )
        self.session.add(observation)
        await self.session.flush()
        return observation, True


async def resolve_market_by_country_code(
    session: AsyncSession,
    country_code: str | None,
) -> Market | None:
    """Resolve a Market row by country_code or market code."""
    if not country_code:
        return None
    normalized = country_code.strip().upper()
    stmt = select(Market).where((Market.country_code == normalized) | (Market.code == normalized))
    result = await session.execute(stmt)
    return result.scalars().first()
