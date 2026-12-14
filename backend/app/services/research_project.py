"""Research project service."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AuthorizationError, NotFoundError
from app.models.membership import OrganizationRole
from app.models.research_project import ProjectStatus
from app.models.user import User
from app.repositories.market import MarketRepository
from app.repositories.organization import OrganizationRepository
from app.repositories.research_project import ResearchProjectRepository
from app.schemas.research_project import (
    ResearchProjectCreate,
    ResearchProjectRead,
    ResearchProjectUpdate,
)
from app.services.common import generate_unique_slug, require_organization_membership

WRITE_ROLES = {OrganizationRole.OWNER, OrganizationRole.ADMIN, OrganizationRole.MEMBER}
ADMIN_ROLES = {OrganizationRole.OWNER, OrganizationRole.ADMIN}


class ResearchProjectService:
    """Coordinates creation, querying, and lifecycle updates for research projects."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.project_repo = ResearchProjectRepository(session)
        self.org_repo = OrganizationRepository(session)
        self.market_repo = MarketRepository(session)

    async def list_projects(
        self,
        user: User,
        *,
        organization_id: UUID | None = None,
        status: ProjectStatus | None = None,
    ) -> list[ResearchProjectRead]:
        if organization_id is not None:
            await require_organization_membership(
                self.session,
                organization_id=organization_id,
                user_id=user.id,
            )
            org_ids = [organization_id]
        else:
            org_rows = await self.org_repo.list_for_user(user.id)
            org_ids = [org.id for org, _ in org_rows]

        projects = await self.project_repo.list_for_organizations(org_ids, status=status)
        return [ResearchProjectRead.model_validate(project) for project in projects]

    async def create_project(
        self,
        user: User,
        payload: ResearchProjectCreate,
    ) -> ResearchProjectRead:
        await require_organization_membership(
            self.session,
            organization_id=payload.organization_id,
            user_id=user.id,
            allowed_roles=WRITE_ROLES,
        )

        if payload.market_id is not None:
            market = await self.market_repo.get_by_id(payload.market_id)
            if market is None:
                raise NotFoundError("Selected market not found")

        slug = await generate_unique_slug(
            payload.name,
            lambda candidate: self._project_slug_exists(payload.organization_id, candidate),
            fallback="project",
        )
        project = await self.project_repo.create(
            organization_id=payload.organization_id,
            market_id=payload.market_id,
            created_by_id=user.id,
            name=payload.name,
            slug=slug,
            description=payload.description,
            target_category=payload.target_category,
            status=payload.status.value,
        )
        await self.session.commit()
        return ResearchProjectRead.model_validate(project)

    async def get_project(self, user: User, project_id: UUID) -> ResearchProjectRead:
        project = await self.project_repo.get_by_id(project_id)
        if project is None:
            raise NotFoundError("Research project not found")

        await require_organization_membership(
            self.session,
            organization_id=project.organization_id,
            user_id=user.id,
        )
        return ResearchProjectRead.model_validate(project)

    async def update_project(
        self,
        user: User,
        project_id: UUID,
        payload: ResearchProjectUpdate,
    ) -> ResearchProjectRead:
        project = await self.project_repo.get_by_id(project_id)
        if project is None:
            raise NotFoundError("Research project not found")

        await require_organization_membership(
            self.session,
            organization_id=project.organization_id,
            user_id=user.id,
            allowed_roles=WRITE_ROLES,
        )

        updates = payload.model_dump(exclude_unset=True)
        if "market_id" in updates and updates["market_id"] is not None:
            market = await self.market_repo.get_by_id(updates["market_id"])
            if market is None:
                raise NotFoundError("Selected market not found")

        if "status" in updates and updates["status"] is not None:
            updates["status"] = updates["status"].value

        if updates:
            project = await self.project_repo.update(project, updates)
            await self.session.commit()

        return ResearchProjectRead.model_validate(project)

    async def delete_project(self, user: User, project_id: UUID) -> None:
        project = await self.project_repo.get_by_id(project_id)
        if project is None:
            raise NotFoundError("Research project not found")

        membership = await require_organization_membership(
            self.session,
            organization_id=project.organization_id,
            user_id=user.id,
        )
        is_admin = OrganizationRole(membership.role) in ADMIN_ROLES
        if not is_admin and project.created_by_id != user.id:
            raise AuthorizationError(
                "Only organization admins or the project creator can delete it"
            )

        await self.project_repo.delete(project)
        await self.session.commit()

    async def _project_slug_exists(self, organization_id: UUID, slug: str) -> bool:
        return (
            await self.project_repo.get_by_org_and_slug(
                organization_id=organization_id,
                slug=slug,
            )
        ) is not None
