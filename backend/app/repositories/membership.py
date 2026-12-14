"""Organization membership repository."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.membership import OrganizationMembership, OrganizationRole
from app.models.user import User


class MembershipRepository:
    """Queries and persistence operations for OrganizationMembership entities."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_membership(
        self,
        *,
        organization_id: UUID,
        user_id: UUID,
    ) -> OrganizationMembership | None:
        stmt = select(OrganizationMembership).where(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.user_id == user_id,
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_members_for_org(
        self,
        organization_id: UUID,
    ) -> list[tuple[OrganizationMembership, User]]:
        stmt = (
            select(OrganizationMembership, User)
            .join(User, User.id == OrganizationMembership.user_id)
            .where(OrganizationMembership.organization_id == organization_id)
            .order_by(OrganizationMembership.created_at.asc())
        )
        result = await self.session.execute(stmt)
        return list(result.all())

    async def create(
        self,
        *,
        organization_id: UUID,
        user_id: UUID,
        role: OrganizationRole,
    ) -> OrganizationMembership:
        membership = OrganizationMembership(
            organization_id=organization_id,
            user_id=user_id,
            role=role.value,
        )
        self.session.add(membership)
        await self.session.flush()
        return membership
