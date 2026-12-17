"""Versioned Phase 6 Strategic Intelligence, Recommendations & Executive Reports endpoints."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Query, Response, status

from app.api.deps import CurrentUser, DbSession, RedisClient
from app.core.config import get_settings
from app.strategic_intelligence.schemas import (
    ExecutiveReportCreateRequest,
    ExecutiveReportOut,
    RecommendationTriageRequest,
    StrategicRecommendationOut,
    StrategicRefreshRequest,
)
from app.strategic_intelligence.service import StrategicIntelligenceService

router = APIRouter(prefix="/strategic-intelligence", tags=["Strategic Intelligence"])


@router.post(
    "/refresh",
    summary="Run strategic intelligence synthesis and persist snapshot + recommendations",
)
async def refresh_strategic_intelligence(
    payload: StrategicRefreshRequest,
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
) -> dict[str, Any]:
    return await StrategicIntelligenceService(
        session, settings=get_settings(), redis_client=redis_client
    ).refresh_and_persist(current_user, payload)


@router.get(
    "/overview",
    summary="Get strategic intelligence overview, summary narrative, and priority recommendations",
)
async def get_strategic_overview(
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
    country_code: str | None = Query(default=None),
    target_currency: str | None = Query(default=None),
    window_days: int = Query(default=30, ge=1, le=365),
    include_ai_interpretation: bool = Query(default=False),
) -> dict[str, Any]:
    return await StrategicIntelligenceService(
        session, settings=get_settings(), redis_client=redis_client
    ).get_overview(
        current_user,
        organization_id=organization_id,
        country_code=country_code,
        target_currency=target_currency,
        window_days=window_days,
        include_ai_interpretation=include_ai_interpretation,
    )


@router.get(
    "/competitors",
    summary="Get evidence-backed competitor strengths, weaknesses, and unobserved gaps",
)
async def get_competitor_strategies(
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
    country_code: str | None = Query(default=None),
    target_currency: str | None = Query(default=None),
    window_days: int = Query(default=30, ge=1, le=365),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    return await StrategicIntelligenceService(
        session, settings=get_settings(), redis_client=redis_client
    ).get_competitors(
        current_user,
        organization_id=organization_id,
        country_code=country_code,
        target_currency=target_currency,
        window_days=window_days,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/pricing-strategies",
    summary="Get non-autonomous pricing strategy postures with FX provenance",
)
async def get_pricing_strategies(
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
    country_code: str | None = Query(default=None),
    target_currency: str | None = Query(default=None),
    strategy_type: str | None = Query(default=None),
    window_days: int = Query(default=30, ge=1, le=365),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    return await StrategicIntelligenceService(
        session, settings=get_settings(), redis_client=redis_client
    ).get_pricing_strategies(
        current_user,
        organization_id=organization_id,
        country_code=country_code,
        target_currency=target_currency,
        strategy_type=strategy_type,
        window_days=window_days,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/product-positioning",
    summary="Get tri-state product positioning feature gap analyses",
)
async def get_product_positioning(
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
    country_code: str | None = Query(default=None),
    target_currency: str | None = Query(default=None),
    window_days: int = Query(default=30, ge=1, le=365),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    return await StrategicIntelligenceService(
        session, settings=get_settings(), redis_client=redis_client
    ).get_product_positioning(
        current_user,
        organization_id=organization_id,
        country_code=country_code,
        target_currency=target_currency,
        window_days=window_days,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/customer-needs",
    summary="Get customer complaint & unmet-need intelligence with sample-threshold disclosure",
)
async def get_customer_needs(
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
    country_code: str | None = Query(default=None),
    product_id: UUID | None = Query(default=None),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
) -> dict[str, Any]:
    return await StrategicIntelligenceService(
        session, settings=get_settings(), redis_client=redis_client
    ).get_customer_needs(
        current_user,
        organization_id=organization_id,
        country_code=country_code,
        product_id=product_id,
        date_from=date_from,
        date_to=date_to,
    )


@router.get(
    "/recommendations",
    summary="List prioritized strategic recommendations with evidence references",
)
async def list_recommendations(
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
    category: str | None = Query(default=None),
    priority: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    country_code: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    return await StrategicIntelligenceService(
        session, settings=get_settings(), redis_client=redis_client
    ).list_recommendations(
        current_user,
        organization_id=organization_id,
        category=category,
        priority=priority,
        status_filter=status_filter,
        country_code=country_code,
        limit=limit,
        offset=offset,
    )


@router.patch(
    "/recommendations/{recommendation_id}",
    response_model=StrategicRecommendationOut,
    summary="Update human review status and note on a strategic recommendation",
)
async def triage_recommendation(
    recommendation_id: UUID,
    payload: RecommendationTriageRequest,
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
) -> StrategicRecommendationOut:
    return await StrategicIntelligenceService(
        session, settings=get_settings(), redis_client=redis_client
    ).triage_recommendation(
        current_user,
        recommendation_id=recommendation_id,
        organization_id=organization_id,
        payload=payload,
    )


@router.get(
    "/reports",
    summary="List executive strategy reports",
)
async def list_executive_reports(
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    return await StrategicIntelligenceService(
        session, settings=get_settings(), redis_client=redis_client
    ).list_reports(
        current_user,
        organization_id=organization_id,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/reports",
    response_model=ExecutiveReportOut,
    status_code=status.HTTP_201_CREATED,
    summary="Generate and persist a versioned executive strategy report",
)
async def create_executive_report(
    payload: ExecutiveReportCreateRequest,
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
) -> ExecutiveReportOut:
    return await StrategicIntelligenceService(
        session, settings=get_settings(), redis_client=redis_client
    ).create_report(current_user, payload)


@router.get(
    "/reports/{report_id}",
    response_model=ExecutiveReportOut,
    summary="Get executive strategy report details",
)
async def get_executive_report(
    report_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
) -> ExecutiveReportOut:
    return await StrategicIntelligenceService(
        session, settings=get_settings(), redis_client=redis_client
    ).get_report(
        current_user,
        report_id=report_id,
        organization_id=organization_id,
    )


@router.get(
    "/reports/{report_id}/export",
    summary="Export an executive strategy report in markdown, html, json, or pdf format",
)
async def export_executive_report(
    report_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
    export_format: Literal["markdown", "html", "json", "pdf"] = Query(
        default="markdown", alias="format"
    ),
) -> Response:
    svc = StrategicIntelligenceService(session, settings=get_settings(), redis_client=redis_client)
    report = await svc.get_report(
        current_user,
        report_id=report_id,
        organization_id=organization_id,
    )
    filename_base = f"competex-executive-report-{str(report.id)[:8]}"
    if export_format == "pdf":
        pdf_bytes = svc.render_report_pdf(report)
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{filename_base}.pdf"'},
        )
    if export_format == "html":
        html_body = svc.render_report_html(report)
        return Response(
            content=html_body,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename_base}.html"'},
        )
    if export_format == "json":
        return Response(
            content=report.model_dump_json(indent=2),
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="{filename_base}.json"'},
        )
    return Response(
        content=report.markdown_content,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename_base}.md"'},
    )
