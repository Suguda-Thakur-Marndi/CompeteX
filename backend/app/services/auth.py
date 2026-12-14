"""Authentication and user profile service."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.exceptions import AuthenticationError, ConflictError
from app.core.security import (
    create_access_token,
    hash_password,
    password_needs_rehash,
    verify_password,
)
from app.models.membership import OrganizationRole
from app.models.user import User
from app.repositories.membership import MembershipRepository
from app.repositories.organization import OrganizationRepository
from app.repositories.user import UserRepository
from app.schemas.auth import CurrentUserResponse, LoginRequest, RegisterRequest, TokenResponse
from app.schemas.user import UserRead, UserUpdate
from app.services.common import generate_unique_slug, get_user_organization_summaries


class AuthService:
    """Coordinates registration, login, and authenticated user profile actions."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.user_repo = UserRepository(session)
        self.org_repo = OrganizationRepository(session)
        self.membership_repo = MembershipRepository(session)

    async def register(self, payload: RegisterRequest) -> TokenResponse:
        """Create a user, default organization, and owner membership atomically."""
        existing = await self.user_repo.get_by_email(payload.email)
        if existing is not None:
            raise ConflictError("An account with this email already exists")

        user = await self.user_repo.create(
            email=payload.email,
            full_name=payload.full_name,
            password_hash=hash_password(payload.password),
        )

        workspace_name = payload.organization_name or f"{payload.full_name}'s Workspace"
        slug = await generate_unique_slug(
            workspace_name,
            lambda candidate: self._org_slug_exists(candidate),
            fallback="workspace",
        )
        organization = await self.org_repo.create(
            name=workspace_name,
            slug=slug,
            owner_id=user.id,
        )
        await self.membership_repo.create(
            organization_id=organization.id,
            user_id=user.id,
            role=OrganizationRole.OWNER,
        )
        await self.session.commit()
        await self.session.refresh(user)

        return await self._build_token_response(user)

    async def login(self, payload: LoginRequest) -> TokenResponse:
        """Authenticate user credentials and issue a JWT access token."""
        user = await self.user_repo.get_by_email(payload.email)
        if user is None or not verify_password(payload.password, user.password_hash):
            raise AuthenticationError("Invalid email or password")

        if not user.is_active:
            raise AuthenticationError("User account is inactive")

        if password_needs_rehash(user.password_hash):
            user.password_hash = hash_password(payload.password)
            await self.session.commit()

        return await self._build_token_response(user)

    async def get_current_context(self, user: User) -> CurrentUserResponse:
        """Return the authenticated user and all organizations they belong to."""
        organizations = await get_user_organization_summaries(self.session, user.id)
        return CurrentUserResponse(
            user=UserRead.model_validate(user),
            organizations=organizations,
        )

    async def update_profile(self, user: User, payload: UserUpdate) -> UserRead:
        """Update mutable profile attributes for the authenticated user."""
        updated = await self.user_repo.update_full_name(user, payload.full_name)
        await self.session.commit()
        return UserRead.model_validate(updated)

    async def _org_slug_exists(self, slug: str) -> bool:
        return (await self.org_repo.get_by_slug(slug)) is not None

    async def _build_token_response(self, user: User) -> TokenResponse:
        settings = get_settings()
        organizations = await get_user_organization_summaries(self.session, user.id)
        token = create_access_token(
            user.id,
            extra_claims={"email": user.email},
        )
        return TokenResponse(
            access_token=token,
            token_type="bearer",
            expires_in=settings.access_token_expire_minutes * 60,
            user=UserRead.model_validate(user),
            organizations=organizations,
        )
