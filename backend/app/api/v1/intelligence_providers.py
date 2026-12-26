"""API routes for the Five Core External Intelligence APIs & unified research workflow."""

from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Query, Response, status
from pydantic import BaseModel, Field

from app.api.deps import CurrentUser, DbSession
from app.core.config import get_settings
from app.database.session import get_session_factory
from app.models.external_intelligence import ExternalResearchJob, ExternalResearchSource
from app.providers.base import ProviderName
from app.providers.registry import get_external_provider_registry
from app.providers.workflow import CompetitorIntelligenceWorkflow

router = APIRouter(
    prefix="/intelligence",
    tags=["External Intelligence Providers"],
)


class ResearchJobOptions(BaseModel):
    use_tavily: bool = True
    use_serpapi: bool = True
    use_firecrawl: bool = True
    use_newsapi: bool = True
    use_gemini: bool = True
    max_search_results: int = Field(default=8, ge=1, le=20)
    max_news_items: int = Field(default=10, ge=1, le=25)
    news_lookback_days: int = Field(default=30, ge=1, le=30)


class ResearchJobCreateRequest(BaseModel):
    organization_id: UUID
    company_name: str = Field(min_length=1, max_length=200)
    industry: str = Field(min_length=1, max_length=160)
    objective: str = Field(min_length=5, max_length=2000)
    competitor_names: list[str] = Field(default_factory=list, max_length=10)
    competitor_urls: list[str] = Field(default_factory=list, max_length=10)
    idempotency_key: str | None = Field(default=None, max_length=128)
    options: ResearchJobOptions = Field(default_factory=ResearchJobOptions)


class ResearchSourceOut(BaseModel):
    id: UUID
    provider_name: str
    source_type: str
    url: str
    title: str
    source_domain: str | None
    source_publisher: str | None
    competitor_name: str | None
    search_query: str | None
    rank_position: int | None
    snippet: str | None
    verification_status: str
    content_sha256: str | None
    published_at: datetime | None
    collected_at: datetime
    metadata: dict[str, Any]


class ResearchJobSummaryOut(BaseModel):
    id: UUID
    organization_id: UUID
    company_name: str
    industry: str
    objective: str
    competitor_names: list[str]
    competitor_urls: list[str]
    status: str
    current_stage: str
    progress_pct: int
    attempt_count: int
    provider_status: dict[str, Any]
    missing_providers: list[str]
    warnings: list[str]
    error_summary: str | None
    started_at: datetime | None
    completed_at: datetime | None
    cancelled_at: datetime | None
    created_at: datetime
    updated_at: datetime


class ResearchJobDetailOut(ResearchJobSummaryOut):
    analysis: dict[str, Any]
    sources: list[ResearchSourceOut]


def _workflow() -> CompetitorIntelligenceWorkflow:
    return CompetitorIntelligenceWorkflow(
        settings=get_settings(),
        session_factory=get_session_factory(),
        registry=get_external_provider_registry(),
    )


def _to_summary(job: ExternalResearchJob) -> ResearchJobSummaryOut:
    return ResearchJobSummaryOut(
        id=job.id,
        organization_id=job.organization_id,
        company_name=job.company_name,
        industry=job.industry,
        objective=job.objective,
        competitor_names=list(job.competitor_names_json or []),
        competitor_urls=list(job.competitor_urls_json or []),
        status=job.status,
        current_stage=job.current_stage,
        progress_pct=job.progress_pct,
        attempt_count=job.attempt_count,
        provider_status=dict(job.provider_status_json or {}),
        missing_providers=list(job.missing_providers_json or []),
        warnings=list(job.warnings_json or []),
        error_summary=job.error_summary,
        started_at=job.started_at,
        completed_at=job.completed_at,
        cancelled_at=job.cancelled_at,
        created_at=job.created_at,
        updated_at=job.updated_at,
    )


def _to_source(src: ExternalResearchSource) -> ResearchSourceOut:
    return ResearchSourceOut(
        id=src.id,
        provider_name=src.provider_name,
        source_type=src.source_type,
        url=src.url,
        title=src.title,
        source_domain=src.source_domain,
        source_publisher=src.source_publisher,
        competitor_name=src.competitor_name,
        search_query=src.search_query,
        rank_position=src.rank_position,
        snippet=src.snippet,
        verification_status=src.verification_status,
        content_sha256=src.content_sha256,
        published_at=src.published_at,
        collected_at=src.collected_at,
        metadata=dict(src.metadata_json or {}),
    )


@router.get("/providers/status", summary="Non-secret status snapshot for all 5 external APIs")
async def get_providers_status(user: CurrentUser) -> dict[str, Any]:
    _ = user
    reg = get_external_provider_registry()
    return {"providers": reg.list_status_snapshots()}


@router.post(
    "/providers/{provider_name}/health",
    summary="Probe a configured external intelligence provider",
)
async def probe_provider_health(
    provider_name: ProviderName,
    user: CurrentUser,
    session: DbSession,
    live: bool = Query(default=False, description="When true, executes a minimal live API probe"),
    organization_id: UUID | None = Query(default=None),
) -> dict[str, Any]:
    if live:
        wf = _workflow()
        if organization_id is not None:
            await wf.require_membership(session, user, organization_id, require_writer=True)
        else:
            from sqlalchemy import select

            from app.core.exceptions import AuthorizationError
            from app.models.membership import OrganizationMembership, OrganizationRole

            mem = (
                (
                    await session.execute(
                        select(OrganizationMembership).where(
                            OrganizationMembership.user_id == user.id,
                            OrganizationMembership.role != OrganizationRole.VIEWER.value,
                        )
                    )
                )
                .scalars()
                .first()
            )
            if mem is None:
                raise AuthorizationError("Writer membership required to run live provider probes")
    reg = get_external_provider_registry()
    snap = await reg.probe_provider(provider_name, live_probe=live)
    return snap.to_dict()


@router.post(
    "/research",
    response_model=ResearchJobSummaryOut,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Launch a unified 5-API competitor intelligence research job",
)
async def create_research_job(
    payload: ResearchJobCreateRequest,
    background_tasks: BackgroundTasks,
    user: CurrentUser,
    session: DbSession,
) -> ResearchJobSummaryOut:
    wf = _workflow()
    job, created = await wf.create_job(
        session,
        user,
        organization_id=payload.organization_id,
        company_name=payload.company_name,
        industry=payload.industry,
        objective=payload.objective,
        competitor_names=payload.competitor_names,
        competitor_urls=payload.competitor_urls,
        idempotency_key=payload.idempotency_key,
        options=payload.options.model_dump(),
    )
    if created:
        background_tasks.add_task(wf.run_job, job.id)
    return _to_summary(job)


@router.get(
    "/research",
    response_model=list[ResearchJobSummaryOut],
    summary="List organization-scoped external intelligence research jobs",
)
async def list_research_jobs(
    organization_id: UUID,
    user: CurrentUser,
    session: DbSession,
    limit: int = Query(default=25, ge=1, le=100),
) -> list[ResearchJobSummaryOut]:
    wf = _workflow()
    jobs = await wf.list_jobs(session, user, organization_id=organization_id, limit=limit)
    return [_to_summary(j) for j in jobs]


@router.get(
    "/research/{job_id}",
    response_model=ResearchJobDetailOut,
    summary="Fetch research job analysis, provider status, and attributed sources",
)
async def get_research_job(
    job_id: UUID,
    user: CurrentUser,
    session: DbSession,
) -> ResearchJobDetailOut:
    wf = _workflow()
    job, sources = await wf.get_job_detail(session, user, job_id)
    base = _to_summary(job).model_dump()
    return ResearchJobDetailOut(
        **base,
        analysis=dict(job.analysis_json or {}),
        sources=[_to_source(s) for s in sources],
    )


@router.post(
    "/research/{job_id}/cancel",
    response_model=ResearchJobSummaryOut,
    summary="Cooperatively cancel an active external intelligence research job",
)
async def cancel_research_job(
    job_id: UUID,
    user: CurrentUser,
    session: DbSession,
) -> ResearchJobSummaryOut:
    wf = _workflow()
    job = await wf.cancel_job(session, user, job_id)
    return _to_summary(job)


@router.post(
    "/research/{job_id}/retry",
    response_model=ResearchJobSummaryOut,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Retry a failed, partial, or cancelled external intelligence research job",
)
async def retry_research_job(
    job_id: UUID,
    background_tasks: BackgroundTasks,
    user: CurrentUser,
    session: DbSession,
) -> ResearchJobSummaryOut:
    wf = _workflow()
    job = await wf.prepare_retry(session, user, job_id)
    background_tasks.add_task(wf.run_job, job.id)
    await asyncio.sleep(0)
    return _to_summary(job)


@router.get(
    "/research/{job_id}/export",
    summary="Export research job brief as JSON, Markdown, or PDF",
)
async def export_research_job(
    job_id: UUID,
    user: CurrentUser,
    session: DbSession,
    format: Literal["json", "markdown", "pdf"] = Query(default="json"),
) -> Response:
    wf = _workflow()
    job, sources = await wf.get_job_detail(session, user, job_id)
    content, media_type, filename = wf.export_job(job, sources, fmt=format)
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get(
    "/search-history",
    summary="Genuine collected SERP ranking snapshots (never synthesizes history from 1 point)",
)
async def get_search_history(
    organization_id: UUID,
    user: CurrentUser,
    session: DbSession,
    query: str | None = Query(default=None, max_length=300),
    limit: int = Query(default=100, ge=1, le=200),
) -> dict[str, Any]:
    wf = _workflow()
    return await wf.get_search_history(
        session, user, organization_id=organization_id, query=query, limit=limit
    )
