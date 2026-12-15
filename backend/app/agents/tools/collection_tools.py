"""Controlled tools for creating and inspecting Phase 2 collection jobs."""

from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.agents.tools.context import AgentToolContext
from app.collectors.base import CollectionMethod, CollectionRequest
from app.collectors.sources.base_source import SourceConfigurationError
from app.core.exceptions import AuthorizationError, NotFoundError
from app.models.collection_job import CollectionJob, CollectionJobStatus, RawEvidenceMetadata
from app.models.product import Product
from app.repositories.collection import (
    CollectionJobRepository,
    ResearchSourceRepository,
    resolve_market_by_country_code,
)

logger = logging.getLogger(__name__)


async def create_and_run_collection_job(
    ctx: AgentToolContext,
    *,
    source_key: str,
    country_code: str,
    collection_method: str,
    query: str | None = None,
    target_url: str | None = None,
    max_items: int = 8,
    use_proxy: bool = False,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    """Create a Phase 2 CollectionJob and execute it via CollectionManager/JobManager."""
    if ctx.cancel_event is not None and ctx.cancel_event.is_set():
        return {
            "job_id": None,
            "status": CollectionJobStatus.CANCELLED.value,
            "items_discovered": 0,
            "items_extracted": 0,
            "prices_recorded": 0,
            "errors_count": 0,
            "error_summary": "Research execution cancelled",
            "evidence_records": [],
            "product_ids": [],
            "errors": [],
        }

    normalized_key = source_key.strip().lower()
    normalized_country = country_code.strip().upper()

    async with ctx.session_factory() as session:
        source_repo = ResearchSourceRepository(session)
        job_repo = CollectionJobRepository(session)

        for connector in ctx.job_manager.registry.list_sources():
            await source_repo.upsert_from_descriptor(connector.describe())

        source = await source_repo.get_by_key(normalized_key)
        if (
            source is None
            or not source.is_active
            or not ctx.job_manager.registry.has(normalized_key)
        ):
            raise NotFoundError(f"Active source '{source_key}' is not registered")

        if collection_method not in source.supported_methods:
            raise SourceConfigurationError(
                f"Source '{normalized_key}' does not support method '{collection_method}'"
            )

        market = await resolve_market_by_country_code(session, normalized_country)
        if market is None:
            raise NotFoundError(f"Market for country '{normalized_country}' is not configured")

        connector = ctx.job_manager.registry.get(normalized_key)
        probe_request = CollectionRequest(
            organization_id=ctx.organization_id,
            job_id=ctx.execution_id,
            country_code=market.country_code,
            currency_code=market.currency_code,
            collection_method=CollectionMethod(collection_method),
            query=query,
            target_url=target_url,
            max_items=max_items,
            use_proxy=use_proxy,
        )
        connector.validate_configuration(probe_request)

        if idempotency_key:
            existing = await job_repo.get_by_idempotency_key(
                organization_id=ctx.organization_id,
                idempotency_key=idempotency_key,
            )
            if existing is not None:
                return await _serialize_job_results(session, existing.id, ctx.organization_id)

        job = await job_repo.create(
            organization_id=ctx.organization_id,
            project_id=ctx.project_id,
            market_id=market.id,
            source_id=source.id,
            created_by_id=ctx.user_id,
            idempotency_key=idempotency_key,
            query=query,
            target_url=target_url,
            collection_method=collection_method,
            use_proxy=use_proxy,
            max_items=max(1, min(50, max_items)),
            status=CollectionJobStatus.QUEUED.value,
            max_attempts=ctx.settings.job_default_max_attempts,
        )
        job_id = job.id
        await session.commit()

    await ctx.job_manager.run_job_now(job_id)

    async with ctx.session_factory() as session:
        return await _serialize_job_results(session, job_id, ctx.organization_id)


async def get_collection_job_results(ctx: AgentToolContext, job_id: UUID) -> dict[str, Any]:
    """Retrieve tenant-scoped CollectionJob metrics, evidence references, and errors."""
    async with ctx.session_factory() as session:
        return await _serialize_job_results(session, job_id, ctx.organization_id)


async def _serialize_job_results(
    session,
    job_id: UUID,
    organization_id: UUID,
) -> dict[str, Any]:
    stmt = (
        select(CollectionJob)
        .options(
            selectinload(CollectionJob.source),
            selectinload(CollectionJob.market),
            selectinload(CollectionJob.errors),
            selectinload(CollectionJob.evidence_records),
        )
        .where(CollectionJob.id == job_id)
    )
    job = (await session.execute(stmt)).scalar_one_or_none()
    if job is None:
        raise NotFoundError("Collection job not found")
    if job.organization_id != organization_id:
        raise AuthorizationError("Cross-organization collection job access denied")

    product_stmt = select(Product.id).where(
        Product.organization_id == organization_id,
        Product.source_id == job.source_id,
    )
    if job.market_id is not None:
        product_stmt = product_stmt.where(Product.market_id == job.market_id)
    product_ids = [str(pid) for pid in (await session.execute(product_stmt)).scalars().all()]

    evidence_records = [
        {
            "raw_evidence_id": str(ev.id),
            "source_url": ev.source_url,
            "sha256_checksum": ev.sha256_checksum,
            "content_type": ev.content_type,
            "http_status": ev.http_status,
            "captured_at": ev.captured_at.isoformat(),
        }
        for ev in job.evidence_records
        if isinstance(ev, RawEvidenceMetadata)
    ]

    return {
        "job_id": str(job.id),
        "source_key": job.source.source_key if job.source else None,
        "country_code": job.market.country_code if job.market else None,
        "collection_method": job.collection_method,
        "query": job.query,
        "target_url": job.target_url,
        "status": job.status,
        "items_discovered": job.items_discovered,
        "items_extracted": job.items_extracted,
        "prices_recorded": job.prices_recorded,
        "errors_count": job.errors_count,
        "error_summary": job.error_summary,
        "evidence_records": evidence_records,
        "product_ids": product_ids,
        "errors": [
            {
                "stage": err.stage,
                "error_code": err.error_code,
                "message": err.message,
                "target_url": err.target_url,
                "retryable": err.retryable,
            }
            for err in job.errors
        ],
    }
