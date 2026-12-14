"""Pytest configuration and shared async fixtures."""

import os
from collections.abc import AsyncIterator
from pathlib import Path

import pytest_asyncio
from dotenv import load_dotenv
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

_ROOT_ENV = Path(__file__).resolve().parents[2] / ".env"
_BACKEND_ENV = Path(__file__).resolve().parents[1] / ".env"
if _BACKEND_ENV.exists():
    load_dotenv(_BACKEND_ENV, override=False)
elif _ROOT_ENV.exists():
    load_dotenv(_ROOT_ENV, override=False)

os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("JWT_SECRET_KEY", "competex-pytest-jwt-secret-key-minimum-32-chars")
os.environ.setdefault("JOB_WORKER_ENABLED", "false")
if "TEST_DATABASE_URL" in os.environ:
    os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
if "TEST_REDIS_URL" in os.environ:
    os.environ["REDIS_URL"] = os.environ["TEST_REDIS_URL"]

import app.models  # noqa: E402, F401
from app.core.config import get_settings  # noqa: E402
from app.database.base import Base  # noqa: E402
from app.database.session import (  # noqa: E402
    close_connections,
    get_engine,
    get_session_factory,
)
from app.main import create_app  # noqa: E402


@pytest_asyncio.fixture(scope="session", autouse=True)
async def prepare_test_database() -> AsyncIterator[None]:
    """Recreate clean schema on the configured PostgreSQL test database."""
    get_settings.cache_clear()
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield
    await close_connections()


@pytest_asyncio.fixture
async def db_session() -> AsyncIterator[AsyncSession]:
    """Yield a clean database session and truncate tables between tests."""
    session_factory = get_session_factory()
    async with session_factory() as session:
        await session.execute(
            text(
                "TRUNCATE TABLE price_observations, product_variants, products, "
                "raw_evidence_metadata, collection_errors, collection_jobs, competitors, "
                "research_sources, research_projects, organization_memberships, "
                "organizations, markets, users RESTART IDENTITY CASCADE"
            )
        )
        await session.commit()
        yield session


@pytest_asyncio.fixture
async def client(db_session: AsyncSession) -> AsyncIterator[AsyncClient]:
    """Provide an HTTPX AsyncClient wired to the FastAPI app."""
    _ = db_session
    app = create_app(get_settings())
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as async_client:
        yield async_client
