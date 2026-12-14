"""Shared service utilities for slug generation and membership checks."""

import re
from collections.abc import Awaitable, Callable
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AuthorizationError, NotFoundError
from app.models.membership import OrganizationMembership, OrganizationRole
from app.repositories.membership import MembershipRepository
from app.repositories.organization import OrganizationRepository
from app.schemas.organization import OrganizationSummary

_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")


def slugify(value: str, fallback: str = "workspace") -> str:
    """Convert an arbitrary string into a URL-safe lowercase slug."""
    normalized = _NON_ALNUM_RE.sub("-", value.strip().lower()).strip("-")
    return normalized[:100] or fallback


async def generate_unique_slug(
    name: str,
    exists_fn: Callable[[str], Awaitable[bool]],
    *,
    fallback: str = "workspace",
) -> str:
    """Generate a unique slug by appending an incrementing numeric suffix if needed."""
    base = slugify(name, fallback=fallback)
    candidate = base
    suffix = 2
    while await exists_fn(candidate):
        suffix_str = f"-{suffix}"
        candidate = f"{base[: 110 - len(suffix_str)]}{suffix_str}"
        suffix += 1
    return candidate


async def get_user_organization_summaries(
    session: AsyncSession,
    user_id: UUID,
) -> list[OrganizationSummary]:
    """Return all organizations a user belongs to alongside their role."""
    repo = OrganizationRepository(session)
    rows = await repo.list_for_user(user_id)
    return [
        OrganizationSummary(
            id=org.id,
            name=org.name,
            slug=org.slug,
            owner_id=org.owner_id,
            role=OrganizationRole(membership.role),
            created_at=org.created_at,
            updated_at=org.updated_at,
        )
        for org, membership in rows
    ]


async def require_organization_membership(
    session: AsyncSession,
    *,
    organization_id: UUID,
    user_id: UUID,
    allowed_roles: set[OrganizationRole] | None = None,
) -> OrganizationMembership:
    """Verify the organization exists and the user holds an authorized membership role."""
    org_repo = OrganizationRepository(session)
    organization = await org_repo.get_by_id(organization_id)
    if organization is None:
        raise NotFoundError("Organization not found")

    membership_repo = MembershipRepository(session)
    membership = await membership_repo.get_membership(
        organization_id=organization_id,
        user_id=user_id,
    )
    if membership is None:
        raise AuthorizationError("You do not have access to this organization")

    if allowed_roles is not None and OrganizationRole(membership.role) not in allowed_roles:
        raise AuthorizationError("Your organization role does not allow this action")

    return membership
