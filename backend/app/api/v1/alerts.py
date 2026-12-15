"""Versioned Phase 5 Intelligent Alerts & Alert Rules API endpoints."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Body, Query, status

from app.api.deps import CurrentUser, DbSession, MonitoringManagerDep
from app.core.config import get_settings
from app.schemas.monitoring import (
    AlertEventRead,
    AlertListResponse,
    AlertResolveRequest,
    AlertRuleCreate,
    AlertRuleRead,
    AlertRuleUpdate,
)
from app.services.monitoring import MonitoringService

router = APIRouter(prefix="/alerts", tags=["Alerts"])


@router.get(
    "/rules",
    response_model=list[AlertRuleRead],
    summary="List organization alert rules",
)
async def list_alert_rules(
    current_user: CurrentUser,
    session: DbSession,
    monitoring_manager: MonitoringManagerDep,
    organization_id: UUID | None = Query(default=None),
) -> list[AlertRuleRead]:
    return await MonitoringService(
        session, settings=get_settings(), monitoring_manager=monitoring_manager
    ).list_alert_rules(current_user, organization_id=organization_id)


@router.post(
    "/rules",
    response_model=AlertRuleRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create configurable alert rule",
)
async def create_alert_rule(
    payload: AlertRuleCreate,
    current_user: CurrentUser,
    session: DbSession,
    monitoring_manager: MonitoringManagerDep,
) -> AlertRuleRead:
    return await MonitoringService(
        session, settings=get_settings(), monitoring_manager=monitoring_manager
    ).create_alert_rule(current_user, payload)


@router.patch(
    "/rules/{rule_id}",
    response_model=AlertRuleRead,
    summary="Update configurable alert rule",
)
async def update_alert_rule(
    rule_id: UUID,
    payload: AlertRuleUpdate,
    current_user: CurrentUser,
    session: DbSession,
    monitoring_manager: MonitoringManagerDep,
) -> AlertRuleRead:
    return await MonitoringService(
        session, settings=get_settings(), monitoring_manager=monitoring_manager
    ).update_alert_rule(current_user, rule_id, payload)


@router.delete(
    "/rules/{rule_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete alert rule",
)
async def delete_alert_rule(
    rule_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    monitoring_manager: MonitoringManagerDep,
) -> None:
    await MonitoringService(
        session, settings=get_settings(), monitoring_manager=monitoring_manager
    ).delete_alert_rule(current_user, rule_id)


@router.get(
    "",
    response_model=AlertListResponse,
    summary="List organization alert events",
)
async def list_alerts(
    current_user: CurrentUser,
    session: DbSession,
    monitoring_manager: MonitoringManagerDep,
    organization_id: UUID | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    severity: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> AlertListResponse:
    return await MonitoringService(
        session, settings=get_settings(), monitoring_manager=monitoring_manager
    ).list_alerts(
        current_user,
        organization_id=organization_id,
        status_filter=status_filter,
        severity=severity,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{alert_id}",
    response_model=AlertEventRead,
    summary="Get alert event detail",
)
async def get_alert(
    alert_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    monitoring_manager: MonitoringManagerDep,
) -> AlertEventRead:
    return await MonitoringService(
        session, settings=get_settings(), monitoring_manager=monitoring_manager
    ).get_alert(current_user, alert_id)


@router.post(
    "/{alert_id}/acknowledge",
    response_model=AlertEventRead,
    summary="Acknowledge alert event",
)
async def acknowledge_alert(
    alert_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    monitoring_manager: MonitoringManagerDep,
) -> AlertEventRead:
    return await MonitoringService(
        session, settings=get_settings(), monitoring_manager=monitoring_manager
    ).acknowledge_alert(current_user, alert_id)


@router.post(
    "/{alert_id}/resolve",
    response_model=AlertEventRead,
    summary="Resolve alert event",
)
async def resolve_alert(
    alert_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    monitoring_manager: MonitoringManagerDep,
    payload: AlertResolveRequest | None = Body(default=None),
) -> AlertEventRead:
    return await MonitoringService(
        session, settings=get_settings(), monitoring_manager=monitoring_manager
    ).resolve_alert(
        current_user,
        alert_id,
        resolution_note=payload.resolution_note if payload else None,
    )
