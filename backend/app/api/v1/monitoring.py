"""Versioned Phase 5 Continuous Monitoring API endpoints."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Query, status

from app.api.deps import CurrentUser, DbSession, MonitoringManagerDep
from app.core.config import get_settings
from app.schemas.monitoring import (
    MonitoringConfigCreate,
    MonitoringConfigRead,
    MonitoringConfigUpdate,
    MonitoringDetailRead,
    MonitoringExecutionRead,
    MonitoringHistoryRead,
)
from app.services.monitoring import MonitoringService

router = APIRouter(prefix="/monitoring", tags=["Monitoring"])


@router.post(
    "",
    response_model=MonitoringConfigRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create continuous monitoring configuration",
)
async def create_monitoring_config(
    payload: MonitoringConfigCreate,
    current_user: CurrentUser,
    session: DbSession,
    monitoring_manager: MonitoringManagerDep,
) -> MonitoringConfigRead:
    return await MonitoringService(
        session, settings=get_settings(), monitoring_manager=monitoring_manager
    ).create_configuration(current_user, payload)


@router.get(
    "",
    response_model=list[MonitoringConfigRead],
    summary="List organization monitoring configurations",
)
async def list_monitoring_configs(
    current_user: CurrentUser,
    session: DbSession,
    monitoring_manager: MonitoringManagerDep,
    organization_id: UUID | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
) -> list[MonitoringConfigRead]:
    return await MonitoringService(
        session, settings=get_settings(), monitoring_manager=monitoring_manager
    ).list_configurations(
        current_user,
        organization_id=organization_id,
        status_filter=status_filter,
    )


@router.get(
    "/{monitoring_id}",
    response_model=MonitoringDetailRead,
    summary="Get monitoring configuration detail, executions, checkpoints, and recent changes",
)
async def get_monitoring_detail(
    monitoring_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    monitoring_manager: MonitoringManagerDep,
) -> MonitoringDetailRead:
    return await MonitoringService(
        session, settings=get_settings(), monitoring_manager=monitoring_manager
    ).get_configuration_detail(current_user, monitoring_id)


@router.patch(
    "/{monitoring_id}",
    response_model=MonitoringConfigRead,
    summary="Update monitoring configuration",
)
async def update_monitoring_config(
    monitoring_id: UUID,
    payload: MonitoringConfigUpdate,
    current_user: CurrentUser,
    session: DbSession,
    monitoring_manager: MonitoringManagerDep,
) -> MonitoringConfigRead:
    return await MonitoringService(
        session, settings=get_settings(), monitoring_manager=monitoring_manager
    ).update_configuration(current_user, monitoring_id, payload)


@router.delete(
    "/{monitoring_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete monitoring configuration",
)
async def delete_monitoring_config(
    monitoring_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    monitoring_manager: MonitoringManagerDep,
) -> None:
    await MonitoringService(
        session, settings=get_settings(), monitoring_manager=monitoring_manager
    ).delete_configuration(current_user, monitoring_id)


@router.post(
    "/{monitoring_id}/run",
    response_model=MonitoringExecutionRead,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Trigger immediate monitoring run",
)
async def run_monitoring_now(
    monitoring_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    monitoring_manager: MonitoringManagerDep,
) -> MonitoringExecutionRead:
    return await MonitoringService(
        session, settings=get_settings(), monitoring_manager=monitoring_manager
    ).trigger_manual_run(current_user, monitoring_id)


@router.post(
    "/{monitoring_id}/pause",
    response_model=MonitoringConfigRead,
    summary="Pause monitoring schedule",
)
async def pause_monitoring(
    monitoring_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    monitoring_manager: MonitoringManagerDep,
) -> MonitoringConfigRead:
    return await MonitoringService(
        session, settings=get_settings(), monitoring_manager=monitoring_manager
    ).pause_configuration(current_user, monitoring_id)


@router.post(
    "/{monitoring_id}/resume",
    response_model=MonitoringConfigRead,
    summary="Resume monitoring schedule",
)
async def resume_monitoring(
    monitoring_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    monitoring_manager: MonitoringManagerDep,
) -> MonitoringConfigRead:
    return await MonitoringService(
        session, settings=get_settings(), monitoring_manager=monitoring_manager
    ).resume_configuration(current_user, monitoring_id)


@router.get(
    "/{monitoring_id}/history",
    response_model=MonitoringHistoryRead,
    summary="Get execution and detected-change history for a monitor",
)
async def get_monitoring_history(
    monitoring_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    monitoring_manager: MonitoringManagerDep,
    limit: int = Query(default=50, ge=1, le=200),
) -> MonitoringHistoryRead:
    return await MonitoringService(
        session, settings=get_settings(), monitoring_manager=monitoring_manager
    ).get_monitoring_history(current_user, monitoring_id, limit=limit)
