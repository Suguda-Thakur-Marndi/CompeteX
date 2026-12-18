"""Stage 3 tests: Alembic performance index migration, DB pooling, SQL agg & load harness."""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
from app.autonomous_research.workspace import AutonomousWorkspaceService
from app.core.config import get_settings
from app.core.security import create_access_token, hash_password
from app.database.session import get_db_pool_metrics, get_session_factory
from app.main import create_app
from app.models.agent_research import ResearchDepth, ResearchExecution, ResearchExecutionStatus
from app.models.autonomous_research import EvidenceClassification, FindingCategory, ResearchFinding
from app.models.membership import OrganizationMembership, OrganizationRole
from app.models.organization import Organization
from app.models.user import User
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

BACKEND_DIR = Path(__file__).resolve().parents[1]


@pytest.mark.asyncio
async def test_alembic_0013_upgrade_downgrade_upgrade_cycle() -> None:
    """Verify reversible 0012 -> 0013 -> 0012 -> 0013 migration on an isolated temporary DB."""
    base_url = make_url(get_settings().database_url)
    temp_db = f"competex_p11_mig_{uuid4().hex[:8]}"
    admin_url = base_url.set(database="postgres").render_as_string(hide_password=False)
    mig_url = base_url.set(database=temp_db).render_as_string(hide_password=False)

    def _run_alembic(*args: str) -> None:
        env = {**os.environ, "DATABASE_URL": mig_url}
        proc = subprocess.run(
            [sys.executable, "-m", "alembic", *args],
            cwd=str(BACKEND_DIR),
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, f"alembic {' '.join(args)} failed: {proc.stderr}"

    admin_engine = create_async_engine(admin_url, isolation_level="AUTOCOMMIT")
    mig_engine = create_async_engine(mig_url)
    try:
        async with admin_engine.connect() as conn:
            await conn.execute(text(f'DROP DATABASE IF EXISTS "{temp_db}" WITH (FORCE)'))
            await conn.execute(text(f'CREATE DATABASE "{temp_db}"'))

        await asyncio.to_thread(_run_alembic, "upgrade", "20261217_0012")
        await asyncio.to_thread(_run_alembic, "upgrade", "20261219_0013")

        async with mig_engine.connect() as conn:
            idx_names = {
                row[0]
                for row in (
                    await conn.execute(
                        text("SELECT indexname FROM pg_indexes WHERE schemaname='public'")
                    )
                ).fetchall()
            }
        assert "ix_research_exec_org_ver_created" in idx_names
        assert "ix_research_approvals_pending_exp" in idx_names
        assert "ix_products_org_collected" in idx_names

        await asyncio.to_thread(_run_alembic, "downgrade", "20261217_0012")
        async with mig_engine.connect() as conn:
            after_down = {
                row[0]
                for row in (
                    await conn.execute(
                        text("SELECT indexname FROM pg_indexes WHERE schemaname='public'")
                    )
                ).fetchall()
            }
        assert "ix_research_exec_org_ver_created" not in after_down

        await asyncio.to_thread(_run_alembic, "upgrade", "20261219_0013")
    finally:
        await mig_engine.dispose()
        async with admin_engine.connect() as conn:
            await conn.execute(text(f'DROP DATABASE IF EXISTS "{temp_db}" WITH (FORCE)'))
        await admin_engine.dispose()


@pytest.mark.asyncio
async def test_sql_confidence_aggregates_pool_metrics_and_concurrent_requests(
    db_session: AsyncSession,
) -> None:
    """Verify SQL confidence aggregation precision, DB pool telemetry & 25-worker ASGI fanout."""
    tag = uuid4().hex[:8]
    owner = User(
        email=f"s3_owner_{tag}@example.com",
        full_name="Stage3 Owner",
        password_hash=hash_password(f"PerfPass!{tag}"),
    )
    db_session.add(owner)
    await db_session.flush()
    org = Organization(name=f"Stage3 Org {tag}", slug=f"s3-org-{tag}", owner_id=owner.id)
    db_session.add(org)
    await db_session.flush()
    db_session.add(
        OrganizationMembership(
            organization_id=org.id, user_id=owner.id, role=OrganizationRole.OWNER
        )
    )
    ex = ResearchExecution(
        organization_id=org.id,
        created_by_id=owner.id,
        objective="Performance verification run",
        research_depth=ResearchDepth.QUICK.value,
        target_countries=["US"],
        langgraph_thread_id=f"s3-thread-{tag}",
        workflow_version="phase10_v1",
        status=ResearchExecutionStatus.COMPLETED.value,
        progress_percent=100,
    )
    db_session.add(ex)
    await db_session.flush()

    for idx, score in enumerate((Decimal("0.900"), Decimal("0.650"), Decimal("0.400"))):
        db_session.add(
            ResearchFinding(
                organization_id=org.id,
                execution_id=ex.id,
                agent_name="Pricing Intelligence Agent",
                finding_category=FindingCategory.PRICING.value,
                classification=EvidenceClassification.CALCULATED_RESULT.value,
                title=f"Finding {idx}",
                claim_text=f"Deterministic check {idx}",
                confidence_score=score,
                qa_status="verified",
                dedup_fingerprint=f"s3-{tag}-{idx}",
            )
        )
    await db_session.commit()

    ws = AutonomousWorkspaceService(settings=get_settings(), session_factory=get_session_factory())
    summary = await ws.get_dashboard_summary(db_session, owner, organization_id=org.id)
    assert summary.confidence_distribution.high_count == 1
    assert summary.confidence_distribution.medium_count == 1
    assert summary.confidence_distribution.low_count == 1
    assert summary.confidence_distribution.average_confidence == Decimal("0.650")

    pool_stats = get_db_pool_metrics()
    assert pool_stats["initialized"] is True and pool_stats["pool_size"] >= 1

    # Controlled 25-concurrent in-process read fanout check
    tok = create_access_token(owner.id)
    app = create_app(get_settings().model_copy(update={"rate_limit_enabled": False}))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as c:
        resps = await asyncio.gather(
            *[
                c.get(
                    f"/api/v1/autonomous-research/dashboard?organization_id={org.id}",
                    headers={"Authorization": f"Bearer {tok}"},
                )
                for _ in range(25)
            ]
        )
    assert all(r.status_code == 200 for r in resps)
