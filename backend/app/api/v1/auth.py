"""Authentication and user profile endpoints."""

from fastapi import APIRouter, status

from app.api.deps import CurrentUser, DbSession
from app.schemas.auth import CurrentUserResponse, LoginRequest, RegisterRequest, TokenResponse
from app.schemas.user import UserRead, UserUpdate
from app.services.auth import AuthService

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post(
    "/register",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new user account",
)
async def register(payload: RegisterRequest, session: DbSession) -> TokenResponse:
    """Create a user, default workspace organization, and return a JWT token."""
    return await AuthService(session).register(payload)


@router.post(
    "/login",
    response_model=TokenResponse,
    summary="Authenticate user credentials",
)
async def login(payload: LoginRequest, session: DbSession) -> TokenResponse:
    """Verify user credentials and issue a JWT access token."""
    return await AuthService(session).login(payload)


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
