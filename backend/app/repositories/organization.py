"""Organization repository."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.membership import OrganizationMembership
from app.models.organization import Organization


class OrganizationRepository:
    """Queries and persistence operations for Organization entities."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_id(self, organization_id: UUID) -> Organization | None:
        result = await self.session.execute(
            select(Organization).where(Organization.id == organization_id)
        )
        return result.scalar_one_or_none()

    async def get_by_slug(self, slug: str) -> Organization | None:
        result = await self.session.execute(select(Organization).where(Organization.slug == slug))
        return result.scalar_one_or_none()

    async def list_for_user(
        self, user_id: UUID
    ) -> list[tuple[Organization, OrganizationMembership]]:
        stmt = (
            select(Organization, OrganizationMembership)
            .join(
                OrganizationMembership,
                OrganizationMembership.organization_id == Organization.id,
            )
            .where(OrganizationMembership.user_id == user_id)
            .order_by(Organization.created_at.asc())
        )
        result = await self.session.execute(stmt)
        return list(result.all())

    async def create(self, *, name: str, slug: str, owner_id: UUID) -> Organization:
        organization = Organization(name=name.strip(), slug=slug, owner_id=owner_id)
        self.session.add(organization)
        await self.session.flush()
        return organization

    async def update(self, organization: Organization, *, name: str) -> Organization:
        organization.name = name.strip()
        await self.session.flush()
        await self.session.refresh(organization)
        return organization
