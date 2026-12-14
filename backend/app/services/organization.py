"""Organization and membership management service."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, NotFoundError
from app.models.membership import OrganizationRole
from app.models.user import User
from app.repositories.membership import MembershipRepository
from app.repositories.organization import OrganizationRepository
from app.repositories.user import UserRepository
from app.schemas.organization import (
    OrganizationCreate,
    OrganizationMemberCreate,
    OrganizationMemberRead,
    OrganizationRead,
    OrganizationSummary,
    OrganizationUpdate,
)
from app.services.common import (
    generate_unique_slug,
    get_user_organization_summaries,
    require_organization_membership,
)

ADMIN_ROLES = {OrganizationRole.OWNER, OrganizationRole.ADMIN}


class OrganizationService:
    """Manages organizations and user memberships."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.org_repo = OrganizationRepository(session)
        self.membership_repo = MembershipRepository(session)
        self.user_repo = UserRepository(session)

    async def list_for_user(self, user: User) -> list[OrganizationSummary]:
        return await get_user_organization_summaries(self.session, user.id)

    async def create_organization(
        self,
        user: User,
        payload: OrganizationCreate,
    ) -> OrganizationSummary:
        slug = await generate_unique_slug(
            payload.name,
            lambda candidate: self._slug_exists(candidate),
            fallback="organization",
        )
        organization = await self.org_repo.create(
            name=payload.name,
            slug=slug,
            owner_id=user.id,
        )
        membership = await self.membership_repo.create(
            organization_id=organization.id,
            user_id=user.id,
            role=OrganizationRole.OWNER,
        )
        await self.session.commit()
        await self.session.refresh(organization)
        return OrganizationSummary(
            id=organization.id,
            name=organization.name,
            slug=organization.slug,
            owner_id=organization.owner_id,
            role=OrganizationRole(membership.role),
            created_at=organization.created_at,
            updated_at=organization.updated_at,
        )

    async def get_organization(self, user: User, organization_id: UUID) -> OrganizationRead:
        await require_organization_membership(
            self.session,
            organization_id=organization_id,
            user_id=user.id,
        )
        organization = await self.org_repo.get_by_id(organization_id)
        if organization is None:
            raise NotFoundError("Organization not found")
        return OrganizationRead.model_validate(organization)

    async def update_organization(
        self,
        user: User,
        organization_id: UUID,
        payload: OrganizationUpdate,
    ) -> OrganizationRead:
        await require_organization_membership(
            self.session,
            organization_id=organization_id,
            user_id=user.id,
            allowed_roles=ADMIN_ROLES,
        )
        organization = await self.org_repo.get_by_id(organization_id)
        if organization is None:
            raise NotFoundError("Organization not found")
        updated = await self.org_repo.update(organization, name=payload.name)
        await self.session.commit()
        return OrganizationRead.model_validate(updated)

    async def list_members(
        self,
        user: User,
        organization_id: UUID,
    ) -> list[OrganizationMemberRead]:
        await require_organization_membership(
            self.session,
            organization_id=organization_id,
            user_id=user.id,
        )
        rows = await self.membership_repo.list_members_for_org(organization_id)
        return [
            OrganizationMemberRead(
                id=membership.id,
                organization_id=membership.organization_id,
                user_id=member_user.id,
                email=member_user.email,
                full_name=member_user.full_name,
                role=OrganizationRole(membership.role),
                created_at=membership.created_at,
            )
            for membership, member_user in rows
        ]

    async def add_member(
        self,
        user: User,
        organization_id: UUID,
        payload: OrganizationMemberCreate,
    ) -> OrganizationMemberRead:
        await require_organization_membership(
            self.session,
            organization_id=organization_id,
            user_id=user.id,
            allowed_roles=ADMIN_ROLES,
        )
        target_user = await self.user_repo.get_by_email(payload.email)
        if target_user is None:
            raise NotFoundError("No registered user found with that email")

        existing = await self.membership_repo.get_membership(
            organization_id=organization_id,
            user_id=target_user.id,
        )
        if existing is not None:
            raise ConflictError("User is already a member of this organization")

        membership = await self.membership_repo.create(
            organization_id=organization_id,
            user_id=target_user.id,
            role=payload.role,
        )
        await self.session.commit()
        await self.session.refresh(membership)
        return OrganizationMemberRead(
            id=membership.id,
            organization_id=membership.organization_id,
            user_id=target_user.id,
            email=target_user.email,
            full_name=target_user.full_name,
            role=OrganizationRole(membership.role),
            created_at=membership.created_at,
        )

    async def _slug_exists(self, slug: str) -> bool:
        return (await self.org_repo.get_by_slug(slug)) is not None
