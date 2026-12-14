"""Organization and membership endpoints."""

from uuid import UUID

from fastapi import APIRouter, status

from app.api.deps import CurrentUser, DbSession
from app.schemas.organization import (
    OrganizationCreate,
    OrganizationMemberCreate,
    OrganizationMemberRead,
    OrganizationRead,
    OrganizationSummary,
    OrganizationUpdate,
)
from app.services.organization import OrganizationService

router = APIRouter(prefix="/organizations", tags=["Organizations"])


@router.get(
    "",
    response_model=list[OrganizationSummary],
    summary="List user organizations",
)
async def list_organizations(
    current_user: CurrentUser,
    session: DbSession,
) -> list[OrganizationSummary]:
    """Return all organizations the authenticated user belongs to."""
    return await OrganizationService(session).list_for_user(current_user)


@router.post(
    "",
    response_model=OrganizationSummary,
    status_code=status.HTTP_201_CREATED,
    summary="Create organization",
)
async def create_organization(
    payload: OrganizationCreate,
    current_user: CurrentUser,
    session: DbSession,
) -> OrganizationSummary:
    """Create a new workspace organization owned by the current user."""
    return await OrganizationService(session).create_organization(current_user, payload)


@router.get(
    "/{organization_id}",
    response_model=OrganizationRead,
    summary="Get organization details",
)
async def get_organization(
    organization_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
) -> OrganizationRead:
    """Retrieve an organization's details if the user is a member."""
    return await OrganizationService(session).get_organization(current_user, organization_id)


@router.patch(
    "/{organization_id}",
    response_model=OrganizationRead,
    summary="Update organization",
)
async def update_organization(
    organization_id: UUID,
    payload: OrganizationUpdate,
    current_user: CurrentUser,
    session: DbSession,
) -> OrganizationRead:
    """Update organization details (requires owner or admin role)."""
    return await OrganizationService(session).update_organization(
        current_user,
        organization_id,
        payload,
    )


@router.get(
    "/{organization_id}/members",
    response_model=list[OrganizationMemberRead],
    summary="List organization members",
)
async def list_organization_members(
    organization_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
) -> list[OrganizationMemberRead]:
    """List all members and roles for an organization."""
    return await OrganizationService(session).list_members(current_user, organization_id)


@router.post(
    "/{organization_id}/members",
    response_model=OrganizationMemberRead,
    status_code=status.HTTP_201_CREATED,
    summary="Add organization member",
)
async def add_organization_member(
    organization_id: UUID,
    payload: OrganizationMemberCreate,
    current_user: CurrentUser,
    session: DbSession,
) -> OrganizationMemberRead:
    """Add an existing user to an organization with a specified role."""
    return await OrganizationService(session).add_member(
        current_user,
        organization_id,
        payload,
    )
