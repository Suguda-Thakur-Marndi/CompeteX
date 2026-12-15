"""Versioned Phase 5 Detected Changes API endpoints."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Query

from app.api.deps import CurrentUser, DbSession, MonitoringManagerDep
from app.core.config import get_settings
from app.schemas.monitoring import DetectedChangeListResponse, DetectedChangeRead
from app.services.monitoring import MonitoringService

router = APIRouter(prefix="/changes", tags=["Detected Changes"])


@router.get(
    "",
    response_model=DetectedChangeListResponse,
    summary="List detected competitive changes across monitored targets",
)
async def list_detected_changes(
    current_user: CurrentUser,
    session: DbSession,
    monitoring_manager: MonitoringManagerDep,
    organization_id: UUID | None = Query(default=None),
    monitoring_config_id: UUID | None = Query(default=None),
    competitor_id: UUID | None = Query(default=None),
    product_id: UUID | None = Query(default=None),
    market_id: UUID | None = Query(default=None),
    change_category: str | None = Query(default=None),
    change_type: str | None = Query(default=None),
    severity: str | None = Query(default=None),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> DetectedChangeListResponse:
    return await MonitoringService(
        session, settings=get_settings(), monitoring_manager=monitoring_manager
    ).list_changes(
        current_user,
        organization_id=organization_id,
        monitoring_config_id=monitoring_config_id,
        competitor_id=competitor_id,
        product_id=product_id,
        market_id=market_id,
        change_category=change_category,
        change_type=change_type,
        severity=severity,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{change_id}",
    response_model=DetectedChangeRead,
    summary="Get detected change record with evidence attribution",
)
async def get_detected_change(
    change_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    monitoring_manager: MonitoringManagerDep,
) -> DetectedChangeRead:
    return await MonitoringService(
        session, settings=get_settings(), monitoring_manager=monitoring_manager
    ).get_change(current_user, change_id)
