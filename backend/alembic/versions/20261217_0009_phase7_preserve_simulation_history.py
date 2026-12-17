"""Preserve historical simulation runs & comparisons when scenarios are archived/deleted.

Revision ID: 20261217_0009
Revises: 20261217_0008
Create Date: 2026-12-17 16:05:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261217_0009"
down_revision: str | Sequence[str] | None = "20261217_0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _replace_fk_ondelete(
    *,
    table_name: str,
    column_name: str,
    referred_table: str,
    fallback_name: str,
    ondelete: str,
) -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    fk_name = next(
        (
            fk["name"]
            for fk in insp.get_foreign_keys(table_name)
            if fk.get("constrained_columns") == [column_name]
            and fk.get("referred_table") == referred_table
            and fk.get("name")
        ),
        fallback_name,
    )
    op.drop_constraint(fk_name, table_name, type_="foreignkey")
    op.create_foreign_key(
        fallback_name,
        table_name,
        referred_table,
        [column_name],
        ["id"],
        ondelete=ondelete,
    )


def upgrade() -> None:
    op.add_column(
        "simulation_scenarios",
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_sim_scenarios_archived_at",
        "simulation_scenarios",
        ["archived_at"],
    )

    _replace_fk_ondelete(
        table_name="simulation_runs",
        column_name="scenario_id",
        referred_table="simulation_scenarios",
        fallback_name="fk_simulation_runs_scenario_id_simulation_scenarios",
        ondelete="RESTRICT",
    )
    _replace_fk_ondelete(
        table_name="simulation_comparison_items",
        column_name="simulation_run_id",
        referred_table="simulation_runs",
        fallback_name="fk_simulation_comparison_items_simulation_run_id_simula_dcf9",
        ondelete="RESTRICT",
    )


def downgrade() -> None:
    _replace_fk_ondelete(
        table_name="simulation_comparison_items",
        column_name="simulation_run_id",
        referred_table="simulation_runs",
        fallback_name="fk_simulation_comparison_items_simulation_run_id_simula_dcf9",
        ondelete="CASCADE",
    )
    _replace_fk_ondelete(
        table_name="simulation_runs",
        column_name="scenario_id",
        referred_table="simulation_scenarios",
        fallback_name="fk_simulation_runs_scenario_id_simulation_scenarios",
        ondelete="CASCADE",
    )

    op.drop_index(
        "ix_sim_scenarios_archived_at",
        table_name="simulation_scenarios",
        if_exists=True,
    )
    op.drop_column("simulation_scenarios", "archived_at")
