"""Shared FastAPI dependencies for authentication, backing clients, and job manager."""

from typing import Annotated
from uuid import UUID

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AuthenticationError
from app.core.security import decode_access_token, is_token_revoked
from app.database.session import get_db_session, get_redis_client
from app.jobs.manager import JobManager, get_job_manager
from app.jobs.research_manager import ResearchExecutionManager, get_research_manager
from app.models.user import User
from app.monitoring.manager import MonitoringManager, get_monitoring_manager
from app.repositories.user import UserRepository

_bearer_scheme = HTTPBearer(auto_error=False)


async def get_current_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> User:
    """Resolve authenticated user from Authorization Bearer JWT or HttpOnly access cookie."""
    token: str | None = None
    if credentials is not None and credentials.scheme.lower() == "bearer":
        token = credentials.credentials
    else:
        cookie_tok = request.cookies.get("competex_access_token")
        if cookie_tok:
            token = cookie_tok

    if not token:
        raise AuthenticationError("Missing authorization token")

    payload = decode_access_token(token)
    if await is_token_revoked(payload.get("jti"), get_redis_client()):
        raise AuthenticationError("Session token has been revoked")
    try:
        user_id = UUID(str(payload["sub"]))
    except ValueError as exc:
        raise AuthenticationError("Invalid token subject") from exc

    user_repo = UserRepository(session)
    user = await user_repo.get_by_id(user_id)
    if user is None:
        raise AuthenticationError("Authenticated user no longer exists")
    if not user.is_active:
        raise AuthenticationError("User account is inactive")

    return user


def get_redis() -> Redis:
    """Dependency providing the async Redis client."""
    return get_redis_client()


CurrentUser = Annotated[User, Depends(get_current_user)]
DbSession = Annotated[AsyncSession, Depends(get_db_session)]
RedisClient = Annotated[Redis, Depends(get_redis)]
JobManagerDep = Annotated[JobManager, Depends(get_job_manager)]
ResearchManagerDep = Annotated[ResearchExecutionManager, Depends(get_research_manager)]
MonitoringManagerDep = Annotated[MonitoringManager, Depends(get_monitoring_manager)]
