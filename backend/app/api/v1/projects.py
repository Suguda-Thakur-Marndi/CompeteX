"""Research project endpoints."""

from uuid import UUID

from fastapi import APIRouter, Query, Response, status

from app.api.deps import CurrentUser, DbSession
from app.models.research_project import ProjectStatus
from app.schemas.research_project import (
    ResearchProjectCreate,
    ResearchProjectRead,
    ResearchProjectUpdate,
)
from app.services.research_project import ResearchProjectService

router = APIRouter(prefix="/projects", tags=["Research Projects"])


@router.get("", response_model=list[ResearchProjectRead], summary="List research projects")
async def list_projects(
    current_user: CurrentUser,
    session: DbSession,
    organization_id: UUID | None = Query(default=None),
    project_status: ProjectStatus | None = Query(default=None, alias="status"),
) -> list[ResearchProjectRead]:
    """List research projects accessible to the authenticated user."""
    return await ResearchProjectService(session).list_projects(
        current_user,
        organization_id=organization_id,
        status=project_status,
    )


@router.post(
    "",
    response_model=ResearchProjectRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create research project",
)
async def create_project(
    payload: ResearchProjectCreate,
    current_user: CurrentUser,
    session: DbSession,
) -> ResearchProjectRead:
    """Create a new organization-scoped competitor research project."""
    return await ResearchProjectService(session).create_project(current_user, payload)


@router.get("/{project_id}", response_model=ResearchProjectRead, summary="Get research project")
async def get_project(
    project_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
) -> ResearchProjectRead:
    """Retrieve a single research project if the user belongs to its organization."""
    return await ResearchProjectService(session).get_project(current_user, project_id)


@router.patch(
    "/{project_id}",
    response_model=ResearchProjectRead,
    summary="Update research project",
)
async def update_project(
    project_id: UUID,
    payload: ResearchProjectUpdate,
    current_user: CurrentUser,
    session: DbSession,
) -> ResearchProjectRead:
    """Update a research project's metadata, target market, or status."""
    return await ResearchProjectService(session).update_project(current_user, project_id, payload)


@router.delete(
    "/{project_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete research project",
)
async def delete_project(
    project_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
) -> Response:
    """Delete a research project (requires admin/owner role or project creator)."""
    await ResearchProjectService(session).delete_project(current_user, project_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
