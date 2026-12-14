"""Research project repository."""

from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.research_project import ProjectStatus, ResearchProject


class ResearchProjectRepository:
    """Queries and persistence operations for ResearchProject entities."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_id(self, project_id: UUID) -> ResearchProject | None:
        stmt = (
            select(ResearchProject)
            .options(selectinload(ResearchProject.market))
            .where(ResearchProject.id == project_id)
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_org_and_slug(
        self,
        *,
        organization_id: UUID,
        slug: str,
    ) -> ResearchProject | None:
        stmt = select(ResearchProject).where(
            ResearchProject.organization_id == organization_id,
            ResearchProject.slug == slug,
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_for_organizations(
        self,
        organization_ids: list[UUID],
        *,
        status: ProjectStatus | None = None,
    ) -> list[ResearchProject]:
        if not organization_ids:
            return []
        stmt = (
            select(ResearchProject)
            .options(selectinload(ResearchProject.market))
            .where(ResearchProject.organization_id.in_(organization_ids))
        )
        if status is not None:
            stmt = stmt.where(ResearchProject.status == status.value)
        stmt = stmt.order_by(ResearchProject.created_at.desc())
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def create(self, **fields: Any) -> ResearchProject:
        project = ResearchProject(**fields)
        self.session.add(project)
        await self.session.flush()
        loaded = await self.get_by_id(project.id)
        return loaded if loaded is not None else project

    async def update(self, project: ResearchProject, updates: dict[str, Any]) -> ResearchProject:
        for key, value in updates.items():
            setattr(project, key, value)
        await self.session.flush()
        loaded = await self.get_by_id(project.id)
        return loaded if loaded is not None else project

    async def delete(self, project: ResearchProject) -> None:
        await self.session.delete(project)
        await self.session.flush()
