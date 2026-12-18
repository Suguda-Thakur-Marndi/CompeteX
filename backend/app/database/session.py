"""Database engine, async session management, and Redis client lifecycle."""

from collections.abc import AsyncGenerator
from typing import Any

from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import get_settings

_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None
_redis_client: Redis | None = None


def get_engine() -> AsyncEngine:
    """Return the shared async SQLAlchemy engine."""
    global _engine
    if _engine is None:
        settings = get_settings()
        _engine = create_async_engine(
            settings.database_url,
            echo=settings.db_echo,
            pool_size=settings.db_pool_size,
            max_overflow=settings.db_max_overflow,
            pool_timeout=settings.db_pool_timeout,
            pool_recycle=settings.db_pool_recycle,
            pool_pre_ping=True,
            connect_args={"command_timeout": settings.db_command_timeout_seconds},
        )
    return _engine


def get_db_pool_metrics() -> dict[str, Any]:
    """Return real-time SQLAlchemy AsyncEngine connection pool utilization metrics."""
    if _engine is None:
        return {
            "initialized": False,
            "pool_size": 0,
            "checked_in": 0,
            "checked_out": 0,
            "overflow": 0,
        }
    pool = _engine.pool
    return {
        "initialized": True,
        "pool_size": int(pool.size()) if hasattr(pool, "size") else 0,
        "checked_in": int(pool.checkedin()) if hasattr(pool, "checkedin") else 0,
        "checked_out": int(pool.checkedout()) if hasattr(pool, "checkedout") else 0,
        "overflow": max(0, int(pool.overflow())) if hasattr(pool, "overflow") else 0,
    }


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    """Return the shared async session factory."""
    global _session_factory
    if _session_factory is None:
        _session_factory = async_sessionmaker(
            bind=get_engine(),
            class_=AsyncSession,
            expire_on_commit=False,
            autoflush=False,
        )
    return _session_factory


async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency yielding an async database session."""
    session_factory = get_session_factory()
    async with session_factory() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


def get_redis_client() -> Redis:
    """Return the shared async Redis client."""
    global _redis_client
    if _redis_client is None:
        settings = get_settings()
        _redis_client = Redis.from_url(
            settings.redis_url,
            decode_responses=True,
            socket_connect_timeout=3,
            socket_timeout=3,
            max_connections=settings.redis_max_connections,
        )
    return _redis_client


async def close_connections() -> None:
    """Dispose database engine and close Redis client on shutdown."""
    global _engine, _session_factory, _redis_client
    if _redis_client is not None:
        await _redis_client.aclose()
        _redis_client = None
    if _engine is not None:
        await _engine.dispose()
        _engine = None
    _session_factory = None
