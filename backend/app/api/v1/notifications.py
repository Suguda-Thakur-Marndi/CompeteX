"""Versioned Phase 5 Notification Deliveries and Preferences API endpoints."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Query

from app.api.deps import CurrentUser, DbSession, MonitoringManagerDep
from app.core.config import get_settings
from app.schemas.monitoring import (
    NotificationDeliveryRead,
    NotificationListResponse,
    NotificationPreferenceRead,
    NotificationPreferenceUpdate,
    NotificationReadAllResponse,
)
from app.services.monitoring import MonitoringService

router = APIRouter(prefix="/notifications", tags=["Notifications"])


@router.get(
    "/preferences",
    response_model=NotificationPreferenceRead,
    summary="Get user notification preferences and email channel status",
)
async def get_notification_preferences(
    current_user: CurrentUser,
    session: DbSession,
    monitoring_manager: MonitoringManagerDep,
    organization_id: UUID | None = Query(default=None),
) -> NotificationPreferenceRead:
    return await MonitoringService(
        session, settings=get_settings(), monitoring_manager=monitoring_manager
    ).get_preferences(current_user, organization_id=organization_id)


@router.patch(
    "/preferences",
    response_model=NotificationPreferenceRead,
    summary="Update user notification preferences, quiet hours, timezone, and digest",
)
async def update_notification_preferences(
    payload: NotificationPreferenceUpdate,
    current_user: CurrentUser,
    session: DbSession,
    monitoring_manager: MonitoringManagerDep,
) -> NotificationPreferenceRead:
    return await MonitoringService(
        session, settings=get_settings(), monitoring_manager=monitoring_manager
    ).update_preferences(current_user, payload)


@router.post(
    "/read-all",
    response_model=NotificationReadAllResponse,
    summary="Mark all user notifications read within the organization",
)
async def mark_all_notifications_read(
    current_user: CurrentUser,
    session: DbSession,
    monitoring_manager: MonitoringManagerDep,
    organization_id: UUID | None = Query(default=None),
) -> NotificationReadAllResponse:
    return await MonitoringService(
        session, settings=get_settings(), monitoring_manager=monitoring_manager
    ).mark_all_notifications_read(current_user, organization_id=organization_id)


@router.get(
    "",
    response_model=NotificationListResponse,
    summary="List notifications and delivery ledger for current user",
)
async def list_notifications(
    current_user: CurrentUser,
    session: DbSession,
    monitoring_manager: MonitoringManagerDep,
    organization_id: UUID | None = Query(default=None),
    unread_only: bool = Query(default=False),
    channel: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> NotificationListResponse:
    return await MonitoringService(
        session, settings=get_settings(), monitoring_manager=monitoring_manager
    ).list_notifications(
        current_user,
        organization_id=organization_id,
        unread_only=unread_only,
        channel=channel,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/{notification_id}/read",
    response_model=NotificationDeliveryRead,
    summary="Mark a single notification as read",
)
async def mark_notification_read(
    notification_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    monitoring_manager: MonitoringManagerDep,
) -> NotificationDeliveryRead:
    return await MonitoringService(
        session, settings=get_settings(), monitoring_manager=monitoring_manager
    ).mark_notification_read(current_user, notification_id)
