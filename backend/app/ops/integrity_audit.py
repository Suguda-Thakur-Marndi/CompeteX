"""Read-only PostgreSQL integrity and historical preservation audit."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import get_settings

PHASE10_HISTORICAL_BASELINE: dict[str, int] = {
    "users": 26,
    "organizations": 26,
    "products": 260,
    "price_observations": 370,
    "simulation_runs": 36,
    "forecast_runs": 6,
    "executive_reports": 1,
}

AUDIT_TABLES: tuple[str, ...] = (
    "users",
    "organizations",
    "organization_memberships",
    "products",
    "price_observations",
    "collection_jobs",
    "simulation_runs",
    "forecast_runs",
    "executive_reports",
    "autonomous_research_projects",
    "research_executions",
    "agent_runs",
    "research_findings",
    "research_evidence_links",
    "research_approvals",
    "organization_sso_configs",
    "user_external_identities",
    "auth_sessions",
    "organization_security_policies",
    "enterprise_audit_events",
)


async def run_integrity_audit(
    database_url: str,
    *,
    baseline: dict[str, int] | None = None,
) -> dict[str, Any]:
    """Execute read-only row count, FK orphan, cross-tenant, and token integrity checks."""
    engine = create_async_engine(database_url)
    try:
        async with engine.connect() as conn:
            existing_tables = {
                row[0]
                for row in (
                    await conn.execute(
                        text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
                    )
                ).fetchall()
            }

            alembic_rev = None
            if "alembic_version" in existing_tables:
                alembic_rev = (
                    await conn.execute(text("SELECT version_num FROM alembic_version LIMIT 1"))
                ).scalar_one_or_none()

            row_counts: dict[str, int] = {}
            for table in AUDIT_TABLES:
                if table in existing_tables:
                    cnt = (await conn.execute(text(f'SELECT COUNT(*) FROM "{table}"'))).scalar_one()
                    row_counts[table] = int(cnt)

            checks: dict[str, int] = {}
            if {"research_findings", "research_executions"}.issubset(existing_tables):
                checks["orphan_findings"] = int(
                    (
                        await conn.execute(
                            text(
                                "SELECT COUNT(*) FROM research_findings f "
                                "LEFT JOIN research_executions e ON f.execution_id = e.id "
                                "WHERE e.id IS NULL"
                            )
                        )
                    ).scalar_one()
                )
            if {"research_evidence_links", "research_findings"}.issubset(existing_tables):
                checks["orphan_evidence_links"] = int(
                    (
                        await conn.execute(
                            text(
                                "SELECT COUNT(*) FROM research_evidence_links l "
                                "LEFT JOIN research_findings f ON l.finding_id = f.id "
                                "WHERE l.finding_id IS NOT NULL AND f.id IS NULL"
                            )
                        )
                    ).scalar_one()
                )
                checks["cross_tenant_evidence_links"] = int(
                    (
                        await conn.execute(
                            text(
                                "SELECT COUNT(*) FROM research_evidence_links l "
                                "JOIN research_findings f ON l.finding_id = f.id "
                                "WHERE l.organization_id <> f.organization_id"
                            )
                        )
                    ).scalar_one()
                )
            if {"agent_runs", "research_executions"}.issubset(existing_tables):
                checks["orphan_agent_runs"] = int(
                    (
                        await conn.execute(
                            text(
                                "SELECT COUNT(*) FROM agent_runs r "
                                "LEFT JOIN research_executions e ON r.execution_id = e.id "
                                "WHERE e.id IS NULL"
                            )
                        )
                    ).scalar_one()
                )
                checks["negative_token_runs"] = int(
                    (
                        await conn.execute(
                            text(
                                "SELECT COUNT(*) FROM agent_runs "
                                "WHERE prompt_tokens < 0 OR completion_tokens < 0 "
                                "OR total_tokens < 0"
                            )
                        )
                    ).scalar_one()
                )
            if {"research_approvals", "research_executions"}.issubset(existing_tables):
                checks["orphan_approvals"] = int(
                    (
                        await conn.execute(
                            text(
                                "SELECT COUNT(*) FROM research_approvals a "
                                "LEFT JOIN research_executions e ON a.execution_id = e.id "
                                "WHERE e.id IS NULL"
                            )
                        )
                    ).scalar_one()
                )
                checks["cross_tenant_approvals"] = int(
                    (
                        await conn.execute(
                            text(
                                "SELECT COUNT(*) FROM research_approvals a "
                                "JOIN research_executions e ON a.execution_id = e.id "
                                "WHERE a.organization_id <> e.organization_id"
                            )
                        )
                    ).scalar_one()
                )
                checks["dup_pending_approvals"] = int(
                    (
                        await conn.execute(
                            text(
                                "SELECT COUNT(*) FROM ("
                                "  SELECT execution_id, approval_type FROM research_approvals "
                                "  WHERE status = 'pending' "
                                "  GROUP BY execution_id, approval_type "
                                "  HAVING COUNT(*) > 1"
                                ") d"
                            )
                        )
                    ).scalar_one()
                )
    finally:
        await engine.dispose()

    baseline_failures: dict[str, dict[str, int]] = {}
    if baseline:
        for table, expected_min in baseline.items():
            actual = row_counts.get(table, 0)
            if actual < expected_min:
                baseline_failures[table] = {"expected_min": expected_min, "actual": actual}

    integrity_ok = all(v == 0 for v in checks.values()) and not baseline_failures
    return {
        "status": "ok" if integrity_ok else "failed",
        "alembic_revision": alembic_rev,
        "row_counts": row_counts,
        "integrity_checks": checks,
        "baseline_failures": baseline_failures,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="CompeteX PostgreSQL Integrity Audit")
    parser.add_argument("--database-url", default=None)
    parser.add_argument("--check-phase10-baseline", action="store_true")
    args = parser.parse_args(argv)

    db_url = args.database_url or get_settings().database_url
    baseline = PHASE10_HISTORICAL_BASELINE if args.check_phase10_baseline else None
    report = asyncio.run(run_integrity_audit(db_url, baseline=baseline))
    print(json.dumps(report, indent=2))
    return 0 if report["status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
