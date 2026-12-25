"""Authentication and user profile service."""

import contextlib
import logging
import time
from hashlib import sha256

from redis.exceptions import RedisError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.exceptions import AppError, AuthenticationError, ConflictError
from app.core.security import (
    create_access_token,
    hash_password,
    password_needs_rehash,
    verify_password,
)
from app.core.security_middleware import _emit_security_metric
from app.database.session import get_redis_client
from app.models.membership import OrganizationRole
from app.models.user import User
from app.repositories.membership import MembershipRepository
from app.repositories.organization import OrganizationRepository
from app.repositories.user import UserRepository
from app.schemas.auth import CurrentUserResponse, LoginRequest, RegisterRequest, TokenResponse
from app.schemas.user import UserRead, UserUpdate
from app.services.common import generate_unique_slug, get_user_organization_summaries

logger = logging.getLogger(__name__)
_LOCAL_LOGIN_FAILURES: dict[str, tuple[int, float]] = {}


class AuthService:
    """Coordinates registration, login, and authenticated user profile actions."""

    def __init__(self, session: AsyncSession, *, settings: Settings | None = None) -> None:
        self.session = session
        self.settings = settings or get_settings()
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
        """Authenticate user credentials, enforce lockout threshold, and issue JWT token."""
        settings = self.settings
        ident_hash = sha256(payload.email.strip().lower().encode("utf-8")).hexdigest()[:24]
        await self._assert_not_locked(
            ident_hash=ident_hash,
            max_attempts=settings.auth_lockout_max_attempts,
            window_seconds=settings.auth_lockout_window_seconds,
        )

        user = await self.user_repo.get_by_email(payload.email)
        if user is None or not verify_password(payload.password, user.password_hash):
            await self._record_failed_login(
                ident_hash=ident_hash,
                window_seconds=settings.auth_lockout_window_seconds,
            )
            raise AuthenticationError("Invalid email or password")

        if not user.is_active:
            raise AuthenticationError("User account is inactive")

        # Enforce organization-level SSO-only security policy when password fallback is disabled.
        from sqlalchemy import select

        from app.models.enterprise import OrganizationSecurityPolicy
        from app.models.membership import OrganizationMembership
        from app.services.sessions import record_audit_event

        enforced_org = (
            await self.session.execute(
                select(OrganizationSecurityPolicy.organization_id)
                .join(
                    OrganizationMembership,
                    OrganizationMembership.organization_id
                    == OrganizationSecurityPolicy.organization_id,
                )
                .where(
                    OrganizationMembership.user_id == user.id,
                    OrganizationSecurityPolicy.enforce_sso.is_(True),
                    OrganizationSecurityPolicy.allow_password_fallback.is_(False),
                )
                .limit(1)
            )
        ).scalar_one_or_none()
        if enforced_org is not None:
            await record_audit_event(
                self.session,
                organization_id=enforced_org,
                actor_user_id=user.id,
                event_type="password_login_blocked_by_sso_policy",
                outcome="denied",
            )
            await self.session.commit()
            raise AppError(
                "Password login is disabled for your organization. Please sign in with SSO.",
                code="SSO_REQUIRED",
                status_code=403,
            )

        await self._clear_failed_login(ident_hash=ident_hash)
        if password_needs_rehash(user.password_hash):
            user.password_hash = hash_password(payload.password)
            await self.session.commit()

        return await self._build_token_response(user)

    @staticmethod
    async def _assert_not_locked(
        *, ident_hash: str, max_attempts: int, window_seconds: int
    ) -> None:
        r_key = f"competex:auth_fail:{ident_hash}"
        attempts = 0
        try:
            raw = await get_redis_client().get(r_key)
            if raw is not None:
                attempts = int(raw)
        except (RedisError, OSError, ValueError):
            cnt, exp = _LOCAL_LOGIN_FAILURES.get(ident_hash, (0, 0.0))
            if exp > time.monotonic():
                attempts = cnt
        if attempts >= max_attempts:
            _emit_security_metric("auth_lockout", ident_hash)
            logger.warning(
                "Account login temporarily locked due to repeated failures ident=%s", ident_hash
            )
            raise AppError(
                "Too many failed login attempts. Please retry later.",
                code="AUTH_LOCKED",
                status_code=429,
                details={"retry_after_seconds": window_seconds},
            )

    @staticmethod
    async def _record_failed_login(*, ident_hash: str, window_seconds: int) -> None:
        _emit_security_metric("auth_failure", ident_hash)
        r_key = f"competex:auth_fail:{ident_hash}"
        try:
            rc = get_redis_client()
            cnt = await rc.incr(r_key)
            if cnt == 1:
                await rc.expire(r_key, window_seconds)
            return
        except (RedisError, OSError):
            pass
        now = time.monotonic()
        cnt, exp = _LOCAL_LOGIN_FAILURES.get(ident_hash, (0, 0.0))
        if exp <= now:
            cnt = 0
        _LOCAL_LOGIN_FAILURES[ident_hash] = (cnt + 1, now + window_seconds)

    @staticmethod
    async def _clear_failed_login(*, ident_hash: str) -> None:
        _LOCAL_LOGIN_FAILURES.pop(ident_hash, None)
        with contextlib.suppress(RedisError, OSError):
            await get_redis_client().delete(f"competex:auth_fail:{ident_hash}")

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
