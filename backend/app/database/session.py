"""Database engine, async session management, TLS config, and Redis client lifecycle."""

import ssl
from collections.abc import AsyncGenerator
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from redis.asyncio import Redis
from redis.credentials import CredentialProvider
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import Settings, get_settings

_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None
_redis_client: Redis | None = None


def generate_elasticache_iam_auth_token(
    *,
    replication_group_id: str,
    username: str,
    region: str,
) -> str:
    """Generate a short-lived SigV4 ElastiCache IAM auth token (never logged or persisted)."""
    from urllib.parse import urlencode

    import botocore.auth  # type: ignore[import-not-found]
    import botocore.awsrequest  # type: ignore[import-not-found]
    import botocore.session  # type: ignore[import-not-found]

    bc_session = botocore.session.get_session()
    credentials = bc_session.get_credentials()
    if credentials is None:
        raise RuntimeError("No AWS IAM credentials available for ElastiCache IAM token signing")
    frozen = credentials.get_frozen_credentials()
    query = urlencode(
        {
            "Action": "connect",
            "User": username,
        }
    )
    url = f"http://{replication_group_id}/?{query}"
    aws_req = botocore.awsrequest.AWSRequest(method="GET", url=url)
    signer = botocore.auth.SigV4QueryAuth(frozen, "elasticache", region, expires=900)
    signer.add_auth(aws_req)
    return aws_req.url.removeprefix("http://")


class ElastiCacheIamCredentialProvider(CredentialProvider):
    """Dynamic redis-py CredentialProvider minting fresh SigV4 IAM auth tokens on connect."""

    def __init__(self, *, replication_group_id: str, username: str, region: str) -> None:
        self.replication_group_id = replication_group_id
        self.username = username
        self.region = region

    def get_credentials(self) -> tuple[str, str]:
        token = generate_elasticache_iam_auth_token(
            replication_group_id=self.replication_group_id,
            username=self.username,
            region=self.region,
        )
        return self.username, token


def normalize_asyncpg_url(database_url: str) -> tuple[str, str | None]:
    """Strip libpq-only `sslmode` query param so asyncpg does not reject it."""
    parts = urlsplit(database_url)
    if not parts.query:
        return database_url, None
    query_items = parse_qsl(parts.query, keep_blank_values=True)
    sslmode: str | None = None
    kept: list[tuple[str, str]] = []
    for k, v in query_items:
        if k.lower() == "sslmode":
            sslmode = v.strip().lower()
        else:
            kept.append((k, v))
    clean_url = urlunsplit(
        (parts.scheme, parts.netloc, parts.path, urlencode(kept), parts.fragment)
    )
    return clean_url, sslmode


def build_asyncpg_connect_args(
    settings: Settings,
    *,
    url_sslmode: str | None = None,
) -> dict[str, Any]:
    """Build asyncpg connect_args including TLS SSLContext for AWS RDS / managed Postgres."""
    connect_args: dict[str, Any] = {"command_timeout": settings.db_command_timeout_seconds}
    mode = (url_sslmode or settings.db_ssl_mode or "prefer").lower()
    if mode == "disable":
        connect_args["ssl"] = False
    elif mode in ("require", "verify-ca", "verify-full"):
        ctx = ssl.create_default_context(cafile=settings.db_ssl_ca_file or None)
        if mode == "require":
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
        elif mode == "verify-ca":
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_REQUIRED
        else:
            ctx.check_hostname = True
            ctx.verify_mode = ssl.CERT_REQUIRED
        connect_args["ssl"] = ctx
    return connect_args


def build_redis_connection_kwargs(settings: Settings) -> dict[str, Any]:
    """Build redis-py connection kwargs supporting TLS (`rediss://`) for ElastiCache."""
    kwargs: dict[str, Any] = {
        "decode_responses": True,
        "socket_connect_timeout": 3,
        "socket_timeout": 3,
        "max_connections": settings.redis_max_connections,
        "retry_on_timeout": True,
    }
    if settings.redis_url.lower().startswith("rediss://"):
        kwargs["ssl_cert_reqs"] = "required"
        if settings.redis_ssl_ca_file:
            kwargs["ssl_ca_certs"] = settings.redis_ssl_ca_file
    if (
        settings.redis_auth_mode == "aws_iam"
        and settings.redis_username
        and settings.redis_iam_replication_group_id
    ):
        kwargs["credential_provider"] = ElastiCacheIamCredentialProvider(
            replication_group_id=settings.redis_iam_replication_group_id,
            username=settings.redis_username,
            region=settings.backup_offsite_region,
        )
    return kwargs


def get_engine() -> AsyncEngine:
    """Return the shared async SQLAlchemy engine."""
    global _engine
    if _engine is None:
        settings = get_settings()
        clean_url, url_sslmode = normalize_asyncpg_url(settings.database_url)
        _engine = create_async_engine(
            clean_url,
            echo=settings.db_echo,
            pool_size=settings.db_pool_size,
            max_overflow=settings.db_max_overflow,
            pool_timeout=settings.db_pool_timeout,
            pool_recycle=settings.db_pool_recycle,
            pool_pre_ping=True,
            connect_args=build_asyncpg_connect_args(settings, url_sslmode=url_sslmode),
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
            **build_redis_connection_kwargs(settings),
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
