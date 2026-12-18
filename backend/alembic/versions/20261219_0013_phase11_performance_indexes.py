"""Add Phase 11 composite performance indexes for high-traffic queries.

Revision ID: 20261219_0013
Revises: 20261217_0012
Create Date: 2026-12-19 00:40:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "20261219_0013"
down_revision: str | Sequence[str] | None = "20261217_0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_INDEXES: tuple[tuple[str, str, list[str]], ...] = (
    (
        "ix_research_exec_org_ver_created",
        "research_executions",
        ["organization_id", "workflow_version", "created_at"],
    ),
    (
        "ix_agent_events_org_created",
        "agent_execution_events",
        ["organization_id", "created_at"],
    ),
    (
        "ix_research_approvals_pending_exp",
        "research_approvals",
        ["status", "expires_at"],
    ),
    (
        "ix_research_approvals_org_created",
        "research_approvals",
        ["organization_id", "created_at"],
    ),
    (
        "ix_products_org_collected",
        "products",
        ["organization_id", "collected_at"],
    ),
)


def upgrade() -> None:
    """Create additive composite indexes safely without touching existing data."""
    for index_name, table_name, columns in _INDEXES:
        op.create_index(index_name, table_name, columns, unique=False, if_not_exists=True)


def downgrade() -> None:
    """Drop Phase 11 composite indexes cleanly on rollback to 20261217_0012."""
    for index_name, table_name, _ in reversed(_INDEXES):
        op.drop_index(index_name, table_name=table_name, if_exists=True)
