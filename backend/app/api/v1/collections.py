"""Collection job endpoints."""

from uuid import UUID

from fastapi import APIRouter, Query, status

from app.api.deps import CurrentUser, DbSession, JobManagerDep
from app.models.collection_job import CollectionJobStatus
from app.schemas.collection import (
    CollectionJobCreate,
    CollectionJobDetailRead,
    CollectionJobRead,
)
from app.services.collection import CollectionService

router = APIRouter(prefix="/collections", tags=["Collections"])


@router.post(
    "",
    response_model=CollectionJobRead,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Create and enqueue a collection job",
)
async def create_collection_job(
    payload: CollectionJobCreate,
    current_user: CurrentUser,
    session: DbSession,
    job_manager: JobManagerDep,
) -> CollectionJobRead:
    """Create a persistent collection job and queue it for background execution."""
    return await CollectionService(session, job_manager=job_manager).create_job(
        current_user,
        payload,
    )


@router.get("", response_model=list[CollectionJobRead], summary="List collection jobs")
async def list_collection_jobs(
    current_user: CurrentUser,
    session: DbSession,
    job_manager: JobManagerDep,
    organization_id: UUID | None = Query(default=None),
    project_id: UUID | None = Query(default=None),
    job_status: CollectionJobStatus | None = Query(default=None, alias="status"),
) -> list[CollectionJobRead]:
    """List collection jobs scoped to organizations the user belongs to."""
    return await CollectionService(session, job_manager=job_manager).list_jobs(
        current_user,
        organization_id=organization_id,
        project_id=project_id,
        status=job_status,
    )


@router.get(
    "/{job_id}", response_model=CollectionJobDetailRead, summary="Get collection job detail"
)
async def get_collection_job(
    job_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    job_manager: JobManagerDep,
) -> CollectionJobDetailRead:
    """Get collection job progress, metrics, and any recorded stage errors."""
    return await CollectionService(session, job_manager=job_manager).get_job(current_user, job_id)


@router.post(
    "/{job_id}/cancel",
    response_model=CollectionJobRead,
    summary="Cancel a collection job",
)
async def cancel_collection_job(
    job_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    job_manager: JobManagerDep,
) -> CollectionJobRead:
    """Request cancellation for a pending, queued, or running collection job."""
    return await CollectionService(session, job_manager=job_manager).cancel_job(
        current_user,
        job_id,
    )
