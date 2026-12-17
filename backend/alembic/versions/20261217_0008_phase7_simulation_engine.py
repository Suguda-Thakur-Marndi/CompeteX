"""Phase 7 competitive strategy simulation engine schema migration.

Revision ID: 20261217_0008
Revises: 20261217_0007
Create Date: 2026-12-17 15:25:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261217_0008"
down_revision: str | Sequence[str] | None = "20261217_0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "simulation_scenarios",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("scenario_type", sa.String(length=48), nullable=False),
        sa.Column("market_id", sa.Uuid(), nullable=True),
        sa.Column("product_id", sa.Uuid(), nullable=True),
        sa.Column("target_currency", sa.String(length=8), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("config_payload", sa.JSON(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["market_id"], ["markets.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_sim_scenarios_market_id", "simulation_scenarios", ["market_id"])
    op.create_index("ix_sim_scenarios_org_id", "simulation_scenarios", ["organization_id"])
    op.create_index(
        "ix_sim_scenarios_org_status", "simulation_scenarios", ["organization_id", "status"]
    )
    op.create_index(
        "ix_sim_scenarios_org_type", "simulation_scenarios", ["organization_id", "scenario_type"]
    )
    op.create_index("ix_sim_scenarios_product_id", "simulation_scenarios", ["product_id"])
    op.create_index("ix_sim_scenarios_scenario_type", "simulation_scenarios", ["scenario_type"])

    op.create_table(
        "simulation_assumptions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("scenario_id", sa.Uuid(), nullable=False),
        sa.Column("assumption_key", sa.String(length=120), nullable=False),
        sa.Column("assumption_value", sa.Text(), nullable=False),
        sa.Column("numeric_value", sa.Numeric(precision=18, scale=6), nullable=True),
        sa.Column("unit", sa.String(length=32), nullable=True),
        sa.Column("currency", sa.String(length=8), nullable=True),
        sa.Column("source_type", sa.String(length=48), nullable=False),
        sa.Column("source_reference", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["scenario_id"], ["simulation_scenarios.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "scenario_id", "assumption_key", name="uq_sim_assumptions_scenario_key"
        ),
    )
    op.create_index(
        "ix_sim_assumptions_org_scenario",
        "simulation_assumptions",
        ["organization_id", "scenario_id"],
    )
    op.create_index("ix_sim_assumptions_scenario_id", "simulation_assumptions", ["scenario_id"])
    op.create_index(
        "ix_sim_assumptions_organization_id", "simulation_assumptions", ["organization_id"]
    )

    op.create_table(
        "simulation_runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("scenario_id", sa.Uuid(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("baseline_snapshot", sa.JSON(), nullable=False),
        sa.Column("assumptions_snapshot", sa.JSON(), nullable=False),
        sa.Column("fx_provenance", sa.JSON(), nullable=False),
        sa.Column("evidence_metadata", sa.JSON(), nullable=False),
        sa.Column("confidence_score", sa.Numeric(precision=4, scale=3), nullable=True),
        sa.Column("confidence_tier", sa.String(length=32), nullable=True),
        sa.Column("confidence_breakdown", sa.JSON(), nullable=False),
        sa.Column("warnings", sa.JSON(), nullable=False),
        sa.Column("ai_interpretation", sa.JSON(), nullable=True),
        sa.Column("calculation_version", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_details", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["scenario_id"], ["simulation_scenarios.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "scenario_id", "idempotency_key", name="uq_sim_runs_scenario_idempotency"
        ),
    )
    op.create_index("ix_sim_runs_org_created", "simulation_runs", ["organization_id", "created_at"])
    op.create_index("ix_sim_runs_organization_id", "simulation_runs", ["organization_id"])
    op.create_index("ix_sim_runs_scenario_id", "simulation_runs", ["scenario_id"])

    op.create_table(
        "simulation_results",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("simulation_run_id", sa.Uuid(), nullable=False),
        sa.Column("metric_key", sa.String(length=120), nullable=False),
        sa.Column("metric_label", sa.String(length=200), nullable=False),
        sa.Column("category", sa.String(length=48), nullable=False),
        sa.Column("baseline_value", sa.Numeric(precision=18, scale=6), nullable=True),
        sa.Column("simulated_value", sa.Numeric(precision=18, scale=6), nullable=True),
        sa.Column("difference_value", sa.Numeric(precision=18, scale=6), nullable=True),
        sa.Column("percentage_difference", sa.Numeric(precision=12, scale=4), nullable=True),
        sa.Column("display_value", sa.String(length=255), nullable=True),
        sa.Column("value_status", sa.String(length=32), nullable=False),
        sa.Column("unit", sa.String(length=32), nullable=True),
        sa.Column("currency", sa.String(length=8), nullable=True),
        sa.Column("formula_id", sa.String(length=120), nullable=True),
        sa.Column("rounding_policy", sa.String(length=64), nullable=True),
        sa.Column("methodology", sa.Text(), nullable=False),
        sa.Column("confidence", sa.Numeric(precision=4, scale=3), nullable=True),
        sa.Column("evidence_metadata", sa.JSON(), nullable=False),
        sa.Column("calculated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["simulation_run_id"], ["simulation_runs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_sim_results_run_metric", "simulation_results", ["simulation_run_id", "metric_key"]
    )
    op.create_index("ix_sim_results_simulation_run_id", "simulation_results", ["simulation_run_id"])

    op.create_table(
        "simulation_comparisons",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("target_currency", sa.String(length=8), nullable=True),
        sa.Column("comparison_summary", sa.JSON(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_sim_comp_org_created", "simulation_comparisons", ["organization_id", "created_at"]
    )
    op.create_index("ix_sim_comp_organization_id", "simulation_comparisons", ["organization_id"])

    op.create_table(
        "simulation_comparison_items",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("comparison_id", sa.Uuid(), nullable=False),
        sa.Column("simulation_run_id", sa.Uuid(), nullable=False),
        sa.Column("display_order", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["comparison_id"], ["simulation_comparisons.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["simulation_run_id"], ["simulation_runs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("comparison_id", "simulation_run_id", name="uq_sim_comp_item_run"),
    )
    op.create_index(
        "ix_sim_comp_items_comparison_id", "simulation_comparison_items", ["comparison_id"]
    )
    op.create_index(
        "ix_sim_comp_items_simulation_run_id",
        "simulation_comparison_items",
        ["simulation_run_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_sim_comp_items_simulation_run_id",
        table_name="simulation_comparison_items",
        if_exists=True,
    )
    op.drop_index(
        "ix_sim_comp_items_comparison_id",
        table_name="simulation_comparison_items",
        if_exists=True,
    )
    op.drop_table("simulation_comparison_items")

    op.drop_index(
        "ix_sim_comp_organization_id", table_name="simulation_comparisons", if_exists=True
    )
    op.drop_index("ix_sim_comp_org_created", table_name="simulation_comparisons", if_exists=True)
    op.drop_table("simulation_comparisons")

    op.drop_index(
        "ix_sim_results_simulation_run_id", table_name="simulation_results", if_exists=True
    )
    op.drop_index("ix_sim_results_run_metric", table_name="simulation_results", if_exists=True)
    op.drop_table("simulation_results")

    op.drop_index("ix_sim_runs_scenario_id", table_name="simulation_runs", if_exists=True)
    op.drop_index("ix_sim_runs_organization_id", table_name="simulation_runs", if_exists=True)
    op.drop_index("ix_sim_runs_org_created", table_name="simulation_runs", if_exists=True)
    op.drop_table("simulation_runs")

    op.drop_index(
        "ix_sim_assumptions_organization_id", table_name="simulation_assumptions", if_exists=True
    )
    op.drop_index(
        "ix_sim_assumptions_scenario_id", table_name="simulation_assumptions", if_exists=True
    )
    op.drop_index(
        "ix_sim_assumptions_org_scenario", table_name="simulation_assumptions", if_exists=True
    )
    op.drop_table("simulation_assumptions")

    op.drop_index(
        "ix_sim_scenarios_scenario_type", table_name="simulation_scenarios", if_exists=True
    )
    op.drop_index("ix_sim_scenarios_product_id", table_name="simulation_scenarios", if_exists=True)
    op.drop_index("ix_sim_scenarios_org_type", table_name="simulation_scenarios", if_exists=True)
    op.drop_index("ix_sim_scenarios_org_status", table_name="simulation_scenarios", if_exists=True)
    op.drop_index("ix_sim_scenarios_org_id", table_name="simulation_scenarios", if_exists=True)
    op.drop_index("ix_sim_scenarios_market_id", table_name="simulation_scenarios", if_exists=True)
    op.drop_table("simulation_scenarios")
