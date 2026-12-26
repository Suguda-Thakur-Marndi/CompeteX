"""Pytest configuration and shared async fixtures."""

import os
from collections.abc import AsyncIterator
from pathlib import Path
from urllib.parse import urlparse, urlunparse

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
os.environ.setdefault("AGENT_WORKER_ENABLED", "false")
os.environ.setdefault("MONITORING_WORKER_ENABLED", "false")
os.environ.setdefault(
    "DATABASE_URL",
    "postgresql+asyncpg://competex_user:local-dev-password@127.0.0.1:5432/competex_test",
)
os.environ.setdefault("REDIS_URL", "redis://127.0.0.1:6379/0")
if "TEST_DATABASE_URL" in os.environ:
    os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]


def _normalize_local_redis_db(url: str) -> tuple[bool, int | None, int | None]:
    """Return (is_local, port, db_index) for a Redis URL."""
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    is_local = host in {"127.0.0.1", "localhost", "::1"}
    port = parsed.port or 6379
    raw_db = (parsed.path or "").lstrip("/")
    if not raw_db:
        return is_local, port, 0
    return is_local, port, int(raw_db) if raw_db.isdigit() else None


_dev_redis_url = os.environ.get("REDIS_URL", "")
if "TEST_REDIS_URL" in os.environ:
    _candidate_test_redis = os.environ["TEST_REDIS_URL"]
else:
    _candidate_test_redis = _dev_redis_url
# Isolate pytest Redis queues/leases onto DB /15 whenever TEST_REDIS_URL targets the same
# local Redis instance & DB index as REDIS_URL (including localhost vs 127.0.0.1 aliases),
# preventing a running Docker dev backend worker from stealing test research/collection jobs.
_cand_local, _cand_port, _cand_db = _normalize_local_redis_db(_candidate_test_redis)
_dev_local, _dev_port, _dev_db = _normalize_local_redis_db(_dev_redis_url)
if _cand_local and _dev_local and _cand_port == _dev_port and _cand_db == 0 and _dev_db == 0:
    _parsed_cand = urlparse(_candidate_test_redis)
    _candidate_test_redis = urlunparse(_parsed_cand._replace(path="/15"))
os.environ["REDIS_URL"] = _candidate_test_redis

import app.models  # noqa: E402, F401
from app.core.config import get_settings  # noqa: E402
from app.database.base import Base  # noqa: E402
from app.database.session import (  # noqa: E402
    close_connections,
    get_engine,
    get_session_factory,
)
from app.main import create_app  # noqa: E402


@pytest_asyncio.fixture(scope="session")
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
async def db_session(prepare_test_database: None) -> AsyncIterator[AsyncSession]:
    """Yield a clean database session and truncate tables between tests."""
    _ = prepare_test_database
    session_factory = get_session_factory()
    async with session_factory() as session:
        await session.execute(
            text(
                "TRUNCATE TABLE external_research_sources, external_research_jobs, "
                "enterprise_audit_events, organization_security_policies, "
                "auth_sessions, user_external_identities, organization_sso_configs, "
                "autonomous_research_reports, research_approvals, "
                "research_recommendations, research_evidence_links, research_findings, "
                "research_execution_plans, research_objectives, autonomous_research_projects, "
                "simulation_comparison_items, simulation_comparisons, "
                "simulation_results, simulation_runs, simulation_assumptions, "
                "simulation_scenarios, executive_reports, strategic_recommendations, "
                "product_positioning_analyses, pricing_strategy_recommendations, "
                "competitor_strategy_profiles, strategic_analysis_runs, "
                "notification_deliveries, notification_preferences, "
                "alert_events, alert_rules, detected_changes, monitoring_checkpoints, "
                "monitoring_executions, monitoring_configurations, "
                "intelligence_insights, market_opportunities, "
                "product_feature_comparisons, review_topics, competitor_benchmarks, "
                "pricing_analytics_snapshots, research_evidence_references, market_insights, "
                "product_match_results, discovered_competitors, agent_execution_events, "
                "agent_runs, research_plans, research_executions, "
                "price_observations, exchange_rate_observations, product_variants, products, "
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
