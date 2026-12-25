"""Authentication, HttpOnly rotating sessions, logout-all, and user profile endpoints."""

from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response, status
from fastapi.security import HTTPAuthorizationCredentials

from app.api.deps import CurrentUser, DbSession, _bearer_scheme
from app.core.config import get_settings
from app.core.exceptions import AuthenticationError, NotFoundError
from app.core.security import decode_access_token, revoke_access_token
from app.core.security_middleware import _resolve_client_ip
from app.database.session import get_redis_client
from app.repositories.user import UserRepository
from app.schemas.auth import CurrentUserResponse, LoginRequest, RegisterRequest, TokenResponse
from app.schemas.enterprise import AuthSessionRead, RefreshRequest
from app.schemas.user import UserRead, UserUpdate
from app.services.auth import AuthService
from app.services.sessions import (
    ACCESS_COOKIE_NAME,
    REFRESH_COOKIE_NAME,
    SessionService,
    clear_auth_cookies,
    set_auth_cookies,
)

router = APIRouter(prefix="/auth", tags=["Authentication"])


def _runtime_settings(request: Request):
    return getattr(request.app.state, "settings", None) or get_settings()


@router.post(
    "/register",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new user account",
)
async def register(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    session: DbSession,
) -> TokenResponse:
    """Create a user, default workspace org, HttpOnly cookies, and return JWT response."""
    settings = _runtime_settings(request)
    token_resp = await AuthService(session, settings=settings).register(payload)
    sess_svc = SessionService(session, settings=settings, redis_client=get_redis_client())
    _, refresh_tok, csrf_tok = await sess_svc.create_session(
        user_id=token_resp.user.id,
        access_token=token_resp.access_token,
        auth_method="password",
        ip_address=_resolve_client_ip(
            request.scope, trusted_proxy_hops=settings.trusted_proxy_hops
        ),
        user_agent=request.headers.get("user-agent"),
    )
    set_auth_cookies(
        response,
        settings=settings,
        access_token=token_resp.access_token,
        refresh_token=refresh_tok,
        csrf_token=csrf_tok,
    )
    return token_resp


@router.post(
    "/login",
    response_model=TokenResponse,
    summary="Authenticate user credentials",
)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    session: DbSession,
) -> TokenResponse:
    """Verify user credentials, issue HttpOnly rotating session cookies & JWT access token."""
    settings = _runtime_settings(request)
    token_resp = await AuthService(session, settings=settings).login(payload)
    sess_svc = SessionService(session, settings=settings, redis_client=get_redis_client())
    _, refresh_tok, csrf_tok = await sess_svc.create_session(
        user_id=token_resp.user.id,
        access_token=token_resp.access_token,
        auth_method="password",
        ip_address=_resolve_client_ip(
            request.scope, trusted_proxy_hops=settings.trusted_proxy_hops
        ),
        user_agent=request.headers.get("user-agent"),
    )
    set_auth_cookies(
        response,
        settings=settings,
        access_token=token_resp.access_token,
        refresh_token=refresh_tok,
        csrf_token=csrf_tok,
    )
    return token_resp


@router.post(
    "/refresh",
    response_model=TokenResponse,
    summary="Rotate refresh token and issue fresh HttpOnly session cookies",
)
async def refresh_session(
    request: Request,
    response: Response,
    session: DbSession,
    payload: RefreshRequest | None = None,
) -> TokenResponse:
    """Atomically rotate refresh token; replay of a revoked token revokes the entire family."""
    settings = _runtime_settings(request)
    raw_refresh = request.cookies.get(REFRESH_COOKIE_NAME) or (
        payload.refresh_token if payload else None
    )
    if not raw_refresh:
        raise AuthenticationError("Missing refresh token")
    sess_svc = SessionService(session, settings=settings, redis_client=get_redis_client())
    _, new_access, new_refresh, new_csrf, user_id = await sess_svc.rotate_session(
        raw_refresh_token=raw_refresh,
        ip_address=_resolve_client_ip(
            request.scope, trusted_proxy_hops=settings.trusted_proxy_hops
        ),
        user_agent=request.headers.get("user-agent"),
    )
    user = await UserRepository(session).get_by_id(user_id)
    if user is None or not user.is_active:
        clear_auth_cookies(response, settings=settings)
        raise AuthenticationError("User account is inactive or missing")
    ctx = await AuthService(session, settings=settings).get_current_context(user)
    set_auth_cookies(
        response,
        settings=settings,
        access_token=new_access,
        refresh_token=new_refresh,
        csrf_token=new_csrf,
    )
    return TokenResponse(
        access_token=new_access,
        token_type="bearer",
        expires_in=settings.access_token_expire_minutes * 60,
        user=ctx.user,
        organizations=ctx.organizations,
    )


@router.post(
    "/logout",
    status_code=status.HTTP_200_OK,
    summary="Revoke current session and clear auth cookies",
)
async def logout(
    request: Request,
    response: Response,
    session: DbSession,
    _: CurrentUser,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
) -> dict[str, bool]:
    """Invalidate caller's Bearer JWT and/or HttpOnly cookie session cleanly."""
    settings = _runtime_settings(request)
    rc = get_redis_client()
    raw_access = credentials.credentials if credentials else request.cookies.get(ACCESS_COOKIE_NAME)
    if raw_access:
        tok_payload = decode_access_token(raw_access)
        await revoke_access_token(
            jti=tok_payload.get("jti"),
            exp_timestamp=tok_payload.get("exp"),
            redis_client=rc,
        )
    raw_refresh = request.cookies.get(REFRESH_COOKIE_NAME)
    if raw_refresh:
        await SessionService(session, settings=settings, redis_client=rc).revoke_by_refresh_token(
            raw_refresh, reason="logout"
        )
    clear_auth_cookies(response, settings=settings)
    return {"revoked": True}


@router.post(
    "/logout-all",
    status_code=status.HTTP_200_OK,
    summary="Revoke all active sessions across all devices",
)
async def logout_all(
    request: Request,
    response: Response,
    current_user: CurrentUser,
    session: DbSession,
) -> dict[str, int]:
    """Invalidate every active session family for the current user."""
    settings = _runtime_settings(request)
    count = await SessionService(
        session, settings=settings, redis_client=get_redis_client()
    ).revoke_all_for_user(
        current_user.id,
        reason="logout_all",
        ip_address=_resolve_client_ip(
            request.scope, trusted_proxy_hops=settings.trusted_proxy_hops
        ),
    )
    clear_auth_cookies(response, settings=settings)
    return {"revoked_sessions": count}


@router.get(
    "/sessions",
    response_model=list[AuthSessionRead],
    summary="List caller's active authenticated sessions",
)
async def list_sessions(
    request: Request,
    current_user: CurrentUser,
    session: DbSession,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
) -> list[AuthSessionRead]:
    settings = _runtime_settings(request)
    current_jti = None
    raw_access = credentials.credentials if credentials else request.cookies.get(ACCESS_COOKIE_NAME)
    if raw_access:
        current_jti = decode_access_token(raw_access).get("jti")
    rows = await SessionService(
        session, settings=settings, redis_client=get_redis_client()
    ).list_active_sessions(current_user.id)
    return [
        AuthSessionRead(
            id=r.id,
            token_family_id=r.token_family_id,
            auth_method=r.auth_method,
            user_agent=r.user_agent,
            created_at=r.created_at,
            last_rotated_at=r.last_rotated_at,
            expires_at=r.expires_at,
            is_current=bool(current_jti and r.access_jti == current_jti),
        )
        for r in rows
    ]


@router.delete(
    "/sessions/{session_id}",
    status_code=status.HTTP_200_OK,
    summary="Revoke a specific active session",
)
async def revoke_session(
    session_id: UUID,
    request: Request,
    current_user: CurrentUser,
    session: DbSession,
) -> dict[str, bool]:
    settings = _runtime_settings(request)
    ok = await SessionService(
        session, settings=settings, redis_client=get_redis_client()
    ).revoke_session_by_id(user_id=current_user.id, session_id=session_id)
    if not ok:
        raise NotFoundError("Session not found")
    return {"revoked": True}


@router.get(
    "/me",
    response_model=CurrentUserResponse,
    summary="Get authenticated user context",
)
async def read_current_user(current_user: CurrentUser, session: DbSession) -> CurrentUserResponse:
    """Return the authenticated user's profile and organization memberships."""
    return await AuthService(session).get_current_context(current_user)


@router.patch(
    "/me",
    response_model=UserRead,
    summary="Update authenticated user profile",
)
async def update_current_user(
    payload: UserUpdate,
    current_user: CurrentUser,
    session: DbSession,
) -> UserRead:
    """Update profile metadata for the current authenticated user."""
    return await AuthService(session).update_profile(current_user, payload)
