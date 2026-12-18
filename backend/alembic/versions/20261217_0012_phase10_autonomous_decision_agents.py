"""Create Phase 10 Autonomous Research & Decision Agent tables and extend research_executions.

Revision ID: 20261217_0012
Revises: 20261217_0011
Create Date: 2026-12-18 09:55:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261217_0012"
down_revision: str | Sequence[str] | None = "20261217_0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_JSONB = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.create_table(
        "autonomous_research_projects",
        sa.Column("id", sa.Uuid(), nullable=False),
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
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("legacy_project_id", sa.Uuid(), nullable=True),
        sa.Column("created_by_id", sa.Uuid(), nullable=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("slug", sa.String(length=160), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "status",
            sa.String(length=32),
            server_default=sa.text("'active'"),
            nullable=False,
        ),
        sa.Column(
            "target_markets",
            _JSONB,
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "competitor_scope",
            _JSONB,
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "product_categories",
            _JSONB,
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "require_plan_approval",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "require_action_approval",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column(
            "default_budget_json",
            _JSONB,
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("status IN ('active', 'archived')", name="auto_proj_status_valid"),
        sa.CheckConstraint("jsonb_typeof(target_markets) = 'array'", name="auto_proj_markets_arr"),
        sa.CheckConstraint("jsonb_typeof(competitor_scope) = 'array'", name="auto_proj_comp_arr"),
        sa.CheckConstraint("jsonb_typeof(product_categories) = 'array'", name="auto_proj_cats_arr"),
        sa.CheckConstraint(
            "jsonb_typeof(default_budget_json) = 'object'", name="auto_proj_budget_obj"
        ),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["legacy_project_id"], ["research_projects.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_autonomous_research_projects"),
        sa.UniqueConstraint("organization_id", "id", name="uq_auto_research_proj_org_id"),
        sa.UniqueConstraint("organization_id", "slug", name="uq_auto_research_proj_org_slug"),
    )
    op.create_index(
        "ix_autonomous_research_projects_organization_id",
        "autonomous_research_projects",
        ["organization_id"],
    )
    op.create_index(
        "ix_autonomous_research_projects_legacy_project_id",
        "autonomous_research_projects",
        ["legacy_project_id"],
    )
    op.create_index(
        "ix_autonomous_research_projects_created_by_id",
        "autonomous_research_projects",
        ["created_by_id"],
    )
    op.create_index(
        "ix_auto_research_proj_org_status",
        "autonomous_research_projects",
        ["organization_id", "status"],
    )

    op.create_table(
        "research_objectives",
        sa.Column("id", sa.Uuid(), nullable=False),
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
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("autonomous_project_id", sa.Uuid(), nullable=False),
        sa.Column("created_by_id", sa.Uuid(), nullable=True),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("title", sa.String(length=240), nullable=False),
        sa.Column("objective_text", sa.Text(), nullable=False),
        sa.Column(
            "target_countries",
            _JSONB,
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "competitor_hints",
            _JSONB,
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "product_categories",
            _JSONB,
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "research_depth",
            sa.String(length=32),
            server_default=sa.text("'standard'"),
            nullable=False,
        ),
        sa.Column(
            "budget_limits_json",
            _JSONB,
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "evidence_requirements_json",
            _JSONB,
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.CheckConstraint("version >= 1", name="research_obj_version_pos"),
        sa.CheckConstraint(
            "research_depth IN ('quick', 'standard', 'deep')", name="research_obj_depth_valid"
        ),
        sa.CheckConstraint(
            "jsonb_typeof(target_countries) = 'array'", name="research_obj_ctry_arr"
        ),
        sa.CheckConstraint(
            "jsonb_typeof(competitor_hints) = 'array'", name="research_obj_comp_arr"
        ),
        sa.CheckConstraint(
            "jsonb_typeof(product_categories) = 'array'", name="research_obj_cats_arr"
        ),
        sa.CheckConstraint(
            "jsonb_typeof(budget_limits_json) = 'object'", name="research_obj_bdg_obj"
        ),
        sa.CheckConstraint(
            "jsonb_typeof(evidence_requirements_json) = 'object'", name="research_obj_ev_obj"
        ),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["organization_id", "autonomous_project_id"],
            ["autonomous_research_projects.organization_id", "autonomous_research_projects.id"],
            name="fk_research_obj_org_proj",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_research_objectives"),
        sa.UniqueConstraint("organization_id", "id", name="uq_research_obj_org_id"),
        sa.UniqueConstraint("autonomous_project_id", "version", name="uq_research_obj_proj_ver"),
    )
    op.create_index(
        "ix_research_objectives_organization_id", "research_objectives", ["organization_id"]
    )
    op.create_index(
        "ix_research_objectives_autonomous_project_id",
        "research_objectives",
        ["autonomous_project_id"],
    )
    op.create_index(
        "ix_research_obj_proj_active",
        "research_objectives",
        ["autonomous_project_id", "is_active"],
    )

    op.create_table(
        "research_execution_plans",
        sa.Column("id", sa.Uuid(), nullable=False),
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
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("autonomous_project_id", sa.Uuid(), nullable=False),
        sa.Column("objective_id", sa.Uuid(), nullable=False),
        sa.Column("parent_plan_id", sa.Uuid(), nullable=True),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("interpreted_objective", sa.Text(), nullable=False),
        sa.Column("selected_agents", _JSONB, server_default=sa.text("'[]'::jsonb"), nullable=False),
        sa.Column(
            "research_questions", _JSONB, server_default=sa.text("'[]'::jsonb"), nullable=False
        ),
        sa.Column(
            "required_evidence_types",
            _JSONB,
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "selected_sources", _JSONB, server_default=sa.text("'[]'::jsonb"), nullable=False
        ),
        sa.Column("planned_tasks", _JSONB, server_default=sa.text("'[]'::jsonb"), nullable=False),
        sa.Column(
            "missing_information", _JSONB, server_default=sa.text("'[]'::jsonb"), nullable=False
        ),
        sa.Column("estimated_cost_usd", sa.Numeric(precision=12, scale=4), nullable=True),
        sa.Column("estimated_duration_seconds", sa.Integer(), nullable=True),
        sa.Column(
            "requires_human_approval",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "approval_status",
            sa.String(length=32),
            server_default=sa.text("'not_required'"),
            nullable=False,
        ),
        sa.Column("plan_hash", sa.String(length=64), nullable=False),
        sa.CheckConstraint("version >= 1", name="exec_plan_version_pos"),
        sa.CheckConstraint(
            "approval_status IN ('not_required', 'pending', 'approved', 'rejected')",
            name="exec_plan_approval_valid",
        ),
        sa.CheckConstraint(
            "estimated_cost_usd IS NULL OR estimated_cost_usd >= 0",
            name="exec_plan_cost_nonneg",
        ),
        sa.CheckConstraint(
            "estimated_duration_seconds IS NULL OR estimated_duration_seconds > 0",
            name="exec_plan_dur_pos",
        ),
        sa.CheckConstraint("jsonb_typeof(selected_agents) = 'array'", name="exec_plan_agents_arr"),
        sa.CheckConstraint("jsonb_typeof(research_questions) = 'array'", name="exec_plan_qs_arr"),
        sa.CheckConstraint(
            "jsonb_typeof(required_evidence_types) = 'array'", name="exec_plan_ev_arr"
        ),
        sa.CheckConstraint("jsonb_typeof(selected_sources) = 'array'", name="exec_plan_src_arr"),
        sa.CheckConstraint("jsonb_typeof(planned_tasks) = 'array'", name="exec_plan_tasks_arr"),
        sa.CheckConstraint(
            "jsonb_typeof(missing_information) = 'array'", name="exec_plan_miss_arr"
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["organization_id", "autonomous_project_id"],
            ["autonomous_research_projects.organization_id", "autonomous_research_projects.id"],
            name="fk_exec_plan_org_proj",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "objective_id"],
            ["research_objectives.organization_id", "research_objectives.id"],
            name="fk_exec_plan_org_obj",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "parent_plan_id"],
            ["research_execution_plans.organization_id", "research_execution_plans.id"],
            name="fk_exec_plan_org_parent",
            ondelete="NO ACTION",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_research_execution_plans"),
        sa.UniqueConstraint("organization_id", "id", name="uq_research_exec_plans_org_id"),
        sa.UniqueConstraint("objective_id", "version", name="uq_research_exec_plans_obj_ver"),
    )
    op.create_index(
        "ix_research_execution_plans_organization_id",
        "research_execution_plans",
        ["organization_id"],
    )
    op.create_index(
        "ix_research_execution_plans_autonomous_project_id",
        "research_execution_plans",
        ["autonomous_project_id"],
    )
    op.create_index(
        "ix_research_execution_plans_objective_id",
        "research_execution_plans",
        ["objective_id"],
    )
    op.create_index(
        "ix_exec_plan_org_status",
        "research_execution_plans",
        ["organization_id", "approval_status"],
    )

    # Extend existing Phase 3 research_executions safely without altering existing rows
    op.create_unique_constraint(
        "uq_research_exec_org_id", "research_executions", ["organization_id", "id"]
    )
    op.add_column(
        "research_executions",
        sa.Column("autonomous_project_id", sa.Uuid(), nullable=True),
    )
    op.add_column(
        "research_executions",
        sa.Column("objective_id", sa.Uuid(), nullable=True),
    )
    op.add_column(
        "research_executions",
        sa.Column("execution_plan_id", sa.Uuid(), nullable=True),
    )
    op.add_column(
        "research_executions",
        sa.Column(
            "selected_agents",
            _JSONB,
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
    )
    op.add_column(
        "research_executions",
        sa.Column("paused_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "research_executions",
        sa.Column("pause_reason", sa.String(length=200), nullable=True),
    )
    op.add_column(
        "research_executions",
        sa.Column(
            "workflow_version",
            sa.String(length=32),
            server_default=sa.text("'phase3_v1'"),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_research_executions_autonomous_project_id",
        "research_executions",
        ["autonomous_project_id"],
    )
    op.create_index(
        "ix_research_executions_objective_id",
        "research_executions",
        ["objective_id"],
    )
    op.create_index(
        "ix_research_executions_execution_plan_id",
        "research_executions",
        ["execution_plan_id"],
    )
    op.create_foreign_key(
        "fk_research_exec_org_auto_proj",
        "research_executions",
        "autonomous_research_projects",
        ["organization_id", "autonomous_project_id"],
        ["organization_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_research_exec_org_obj",
        "research_executions",
        "research_objectives",
        ["organization_id", "objective_id"],
        ["organization_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_research_exec_org_plan",
        "research_executions",
        "research_execution_plans",
        ["organization_id", "execution_plan_id"],
        ["organization_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_check_constraint(
        "exec_selected_agents_arr",
        "research_executions",
        "jsonb_typeof(selected_agents) = 'array'",
    )

    op.create_table(
        "research_findings",
        sa.Column("id", sa.Uuid(), nullable=False),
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
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("execution_id", sa.Uuid(), nullable=False),
        sa.Column("agent_name", sa.String(length=80), nullable=False),
        sa.Column("finding_category", sa.String(length=32), nullable=False),
        sa.Column("classification", sa.String(length=32), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("claim_text", sa.Text(), nullable=False),
        sa.Column(
            "structured_payload", _JSONB, server_default=sa.text("'{}'::jsonb"), nullable=False
        ),
        sa.Column("market_code", sa.String(length=8), nullable=True),
        sa.Column("currency_code", sa.String(length=8), nullable=True),
        sa.Column(
            "confidence_score",
            sa.Numeric(precision=4, scale=3),
            server_default=sa.text("0.500"),
            nullable=False,
        ),
        sa.Column(
            "confidence_breakdown",
            _JSONB,
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "freshness_status",
            sa.String(length=32),
            server_default=sa.text("'unknown'"),
            nullable=False,
        ),
        sa.Column(
            "qa_status",
            sa.String(length=32),
            server_default=sa.text("'needs_review'"),
            nullable=False,
        ),
        sa.Column("qa_notes", sa.Text(), nullable=True),
        sa.Column("contradicts_finding_id", sa.Uuid(), nullable=True),
        sa.Column("dedup_fingerprint", sa.String(length=64), nullable=False),
        sa.CheckConstraint(
            "finding_category IN "
            "('competitor', 'product', 'pricing', 'customer', 'market', 'decision')",
            name="finding_cat_valid",
        ),
        sa.CheckConstraint(
            "classification IN "
            "('OBSERVED_FACT', 'CALCULATED_RESULT', 'ASSUMPTION', 'AI_INTERPRETATION')",
            name="finding_class_valid",
        ),
        sa.CheckConstraint(
            "qa_status IN ('verified', 'needs_review', 'rejected', 'incomplete')",
            name="finding_qa_valid",
        ),
        sa.CheckConstraint(
            "confidence_score >= 0 AND confidence_score <= 1", name="finding_conf_range"
        ),
        sa.CheckConstraint(
            "jsonb_typeof(structured_payload) = 'object'", name="finding_payload_obj"
        ),
        sa.CheckConstraint(
            "jsonb_typeof(confidence_breakdown) = 'object'", name="finding_conf_obj"
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["organization_id", "execution_id"],
            ["research_executions.organization_id", "research_executions.id"],
            name="fk_finding_org_exec",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "contradicts_finding_id"],
            ["research_findings.organization_id", "research_findings.id"],
            name="fk_finding_org_contradiction",
            ondelete="NO ACTION",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_research_findings"),
        sa.UniqueConstraint("organization_id", "id", name="uq_research_findings_org_id"),
        sa.UniqueConstraint(
            "execution_id", "dedup_fingerprint", name="uq_research_findings_exec_fp"
        ),
    )
    op.create_index(
        "ix_research_findings_organization_id", "research_findings", ["organization_id"]
    )
    op.create_index("ix_research_findings_execution_id", "research_findings", ["execution_id"])
    op.create_index(
        "ix_research_findings_exec_class", "research_findings", ["execution_id", "classification"]
    )
    op.create_index(
        "ix_research_findings_org_cat_qa",
        "research_findings",
        ["organization_id", "finding_category", "qa_status"],
    )

    op.create_table(
        "research_recommendations",
        sa.Column("id", sa.Uuid(), nullable=False),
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
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("execution_id", sa.Uuid(), nullable=False),
        sa.Column("simulation_run_id", sa.Uuid(), nullable=True),
        sa.Column("forecast_run_id", sa.Uuid(), nullable=True),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("action_summary", sa.Text(), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column(
            "priority", sa.String(length=24), server_default=sa.text("'medium'"), nullable=False
        ),
        sa.Column(
            "expected_tradeoffs", _JSONB, server_default=sa.text("'[]'::jsonb"), nullable=False
        ),
        sa.Column("risks", _JSONB, server_default=sa.text("'[]'::jsonb"), nullable=False),
        sa.Column(
            "assumptions_json", _JSONB, server_default=sa.text("'{}'::jsonb"), nullable=False
        ),
        sa.Column(
            "supporting_finding_ids",
            _JSONB,
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "confidence_score",
            sa.Numeric(precision=4, scale=3),
            server_default=sa.text("0.500"),
            nullable=False,
        ),
        sa.Column(
            "qa_status",
            sa.String(length=32),
            server_default=sa.text("'needs_review'"),
            nullable=False,
        ),
        sa.Column(
            "approval_status",
            sa.String(length=32),
            server_default=sa.text("'pending'"),
            nullable=False,
        ),
        sa.Column("applied_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("applied_result_json", _JSONB, nullable=True),
        sa.CheckConstraint(
            "priority IN ('low', 'medium', 'high', 'critical')", name="rec_priority_valid"
        ),
        sa.CheckConstraint(
            "qa_status IN ('verified', 'needs_review', 'rejected', 'incomplete')",
            name="rec_qa_valid",
        ),
        sa.CheckConstraint(
            "approval_status IN ('not_required', 'pending', 'approved', 'rejected')",
            name="rec_approval_valid",
        ),
        sa.CheckConstraint(
            "confidence_score >= 0 AND confidence_score <= 1", name="rec_conf_range"
        ),
        sa.CheckConstraint("jsonb_typeof(expected_tradeoffs) = 'array'", name="rec_tradeoffs_arr"),
        sa.CheckConstraint("jsonb_typeof(risks) = 'array'", name="rec_risks_arr"),
        sa.CheckConstraint("jsonb_typeof(assumptions_json) = 'object'", name="rec_assump_obj"),
        sa.CheckConstraint("jsonb_typeof(supporting_finding_ids) = 'array'", name="rec_finds_arr"),
        sa.ForeignKeyConstraint(["forecast_run_id"], ["forecast_runs.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["simulation_run_id"], ["simulation_runs.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["organization_id", "execution_id"],
            ["research_executions.organization_id", "research_executions.id"],
            name="fk_rec_org_exec",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_research_recommendations"),
        sa.UniqueConstraint("organization_id", "id", name="uq_research_recs_org_id"),
    )
    op.create_index(
        "ix_research_recommendations_organization_id",
        "research_recommendations",
        ["organization_id"],
    )
    op.create_index(
        "ix_research_recommendations_execution_id", "research_recommendations", ["execution_id"]
    )
    op.create_index(
        "ix_research_recommendations_simulation_run_id",
        "research_recommendations",
        ["simulation_run_id"],
    )
    op.create_index(
        "ix_research_recommendations_forecast_run_id",
        "research_recommendations",
        ["forecast_run_id"],
    )
    op.create_index(
        "ix_research_recs_org_app",
        "research_recommendations",
        ["organization_id", "approval_status"],
    )

    op.create_table(
        "research_evidence_links",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("execution_id", sa.Uuid(), nullable=False),
        sa.Column("finding_id", sa.Uuid(), nullable=True),
        sa.Column("recommendation_id", sa.Uuid(), nullable=True),
        sa.Column("source_id", sa.Uuid(), nullable=True),
        sa.Column("connector_key", sa.String(length=64), nullable=True),
        sa.Column("source_type", sa.String(length=48), nullable=False),
        sa.Column("source_url", sa.String(length=1000), nullable=True),
        sa.Column("collection_job_id", sa.Uuid(), nullable=True),
        sa.Column("raw_evidence_id", sa.Uuid(), nullable=True),
        sa.Column("product_id", sa.Uuid(), nullable=True),
        sa.Column("competitor_id", sa.Uuid(), nullable=True),
        sa.Column("price_observation_id", sa.Uuid(), nullable=True),
        sa.Column("review_observation_id", sa.Uuid(), nullable=True),
        sa.Column("forecast_run_id", sa.Uuid(), nullable=True),
        sa.Column("simulation_run_id", sa.Uuid(), nullable=True),
        sa.Column("market_code", sa.String(length=8), nullable=True),
        sa.Column("currency_code", sa.String(length=8), nullable=True),
        sa.Column("evidence_excerpt", sa.Text(), nullable=True),
        sa.Column(
            "collected_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "lineage_metadata", _JSONB, server_default=sa.text("'{}'::jsonb"), nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "finding_id IS NOT NULL OR recommendation_id IS NOT NULL",
            name="ev_link_target_required",
        ),
        sa.CheckConstraint(
            "source_url IS NOT NULL OR raw_evidence_id IS NOT NULL OR "
            "price_observation_id IS NOT NULL OR review_observation_id IS NOT NULL OR "
            "forecast_run_id IS NOT NULL OR simulation_run_id IS NOT NULL OR "
            "product_id IS NOT NULL OR competitor_id IS NOT NULL",
            name="ev_link_source_anchor_required",
        ),
        sa.CheckConstraint("jsonb_typeof(lineage_metadata) = 'object'", name="ev_link_meta_obj"),
        sa.ForeignKeyConstraint(["collection_job_id"], ["collection_jobs.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["competitor_id"], ["competitors.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["forecast_run_id"], ["forecast_runs.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["price_observation_id"], ["price_observations.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["raw_evidence_id"], ["raw_evidence_metadata.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["review_observation_id"], ["review_observations.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["simulation_run_id"], ["simulation_runs.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["source_id"], ["research_sources.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["organization_id", "execution_id"],
            ["research_executions.organization_id", "research_executions.id"],
            name="fk_ev_link_org_exec",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "finding_id"],
            ["research_findings.organization_id", "research_findings.id"],
            name="fk_ev_link_org_finding",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "recommendation_id"],
            ["research_recommendations.organization_id", "research_recommendations.id"],
            name="fk_ev_link_org_rec",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_research_evidence_links"),
    )
    op.create_index(
        "ix_research_evidence_links_organization_id",
        "research_evidence_links",
        ["organization_id"],
    )
    op.create_index(
        "ix_research_evidence_links_execution_id", "research_evidence_links", ["execution_id"]
    )
    op.create_index(
        "ix_research_evidence_links_finding_id", "research_evidence_links", ["finding_id"]
    )
    op.create_index(
        "ix_research_evidence_links_recommendation_id",
        "research_evidence_links",
        ["recommendation_id"],
    )
    op.create_index(
        "ix_ev_link_org_exec", "research_evidence_links", ["organization_id", "execution_id"]
    )

    op.create_table(
        "research_approvals",
        sa.Column("id", sa.Uuid(), nullable=False),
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
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("autonomous_project_id", sa.Uuid(), nullable=False),
        sa.Column("execution_id", sa.Uuid(), nullable=True),
        sa.Column("approval_type", sa.String(length=48), nullable=False),
        sa.Column("subject_type", sa.String(length=48), nullable=False),
        sa.Column("subject_id", sa.Uuid(), nullable=False),
        sa.Column(
            "status", sa.String(length=32), server_default=sa.text("'pending'"), nullable=False
        ),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("requested_by_id", sa.Uuid(), nullable=True),
        sa.Column("decided_by_id", sa.Uuid(), nullable=True),
        sa.Column("summary", sa.String(length=500), nullable=False),
        sa.Column("details_json", _JSONB, server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("decision_reason", sa.Text(), nullable=True),
        sa.Column(
            "decision_history", _JSONB, server_default=sa.text("'[]'::jsonb"), nullable=False
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "approval_type IN ('budget_exceeded', 'plan_scope', 'scope_change', "
            "'consequential_action', 'strategic_recommendation')",
            name="approval_type_valid",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'expired', 'cancelled')",
            name="approval_status_valid",
        ),
        sa.CheckConstraint("version >= 1", name="approval_version_pos"),
        sa.CheckConstraint(
            "(status NOT IN ('approved', 'rejected')) OR "
            "(decided_at IS NOT NULL AND decided_by_id IS NOT NULL)",
            name="approval_decided_fields_req",
        ),
        sa.CheckConstraint(
            "(status != 'pending') OR (decided_at IS NULL)",
            name="approval_pending_no_decided_at",
        ),
        sa.CheckConstraint("jsonb_typeof(details_json) = 'object'", name="approval_details_obj"),
        sa.CheckConstraint("jsonb_typeof(decision_history) = 'array'", name="approval_hist_arr"),
        sa.ForeignKeyConstraint(["decided_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["requested_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["organization_id", "autonomous_project_id"],
            ["autonomous_research_projects.organization_id", "autonomous_research_projects.id"],
            name="fk_approval_org_proj",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "execution_id"],
            ["research_executions.organization_id", "research_executions.id"],
            name="fk_approval_org_exec",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_research_approvals"),
    )
    op.create_index(
        "ix_research_approvals_organization_id", "research_approvals", ["organization_id"]
    )
    op.create_index(
        "ix_research_approvals_autonomous_project_id",
        "research_approvals",
        ["autonomous_project_id"],
    )
    op.create_index("ix_research_approvals_execution_id", "research_approvals", ["execution_id"])
    op.create_index(
        "ix_research_approvals_org_status", "research_approvals", ["organization_id", "status"]
    )
    op.create_index(
        "uq_research_approvals_active_pending",
        "research_approvals",
        ["organization_id", "approval_type", "subject_type", "subject_id"],
        unique=True,
        postgresql_where=sa.text("status = 'pending'"),
    )

    op.create_table(
        "autonomous_research_reports",
        sa.Column("id", sa.Uuid(), nullable=False),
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
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("autonomous_project_id", sa.Uuid(), nullable=False),
        sa.Column("execution_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("executive_summary", sa.Text(), nullable=False),
        sa.Column("methodology", sa.Text(), nullable=False),
        sa.Column("fact_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("calculated_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("assumption_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "interpretation_count", sa.Integer(), server_default=sa.text("0"), nullable=False
        ),
        sa.Column("sections_json", _JSONB, server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column(
            "limitations_json", _JSONB, server_default=sa.text("'[]'::jsonb"), nullable=False
        ),
        sa.Column(
            "confidence_breakdown", _JSONB, server_default=sa.text("'{}'::jsonb"), nullable=False
        ),
        sa.CheckConstraint(
            "fact_count >= 0 AND calculated_count >= 0 AND "
            "assumption_count >= 0 AND interpretation_count >= 0",
            name="auto_report_counts_nonneg",
        ),
        sa.CheckConstraint("jsonb_typeof(sections_json) = 'object'", name="auto_report_sec_obj"),
        sa.CheckConstraint("jsonb_typeof(limitations_json) = 'array'", name="auto_report_lim_arr"),
        sa.CheckConstraint(
            "jsonb_typeof(confidence_breakdown) = 'object'", name="auto_report_conf_obj"
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["organization_id", "autonomous_project_id"],
            ["autonomous_research_projects.organization_id", "autonomous_research_projects.id"],
            name="fk_auto_report_org_proj",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "execution_id"],
            ["research_executions.organization_id", "research_executions.id"],
            name="fk_auto_report_org_exec",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_autonomous_research_reports"),
    )
    op.create_index(
        "ix_autonomous_research_reports_organization_id",
        "autonomous_research_reports",
        ["organization_id"],
    )
    op.create_index(
        "ix_autonomous_research_reports_autonomous_project_id",
        "autonomous_research_reports",
        ["autonomous_project_id"],
    )
    op.create_index(
        "ix_autonomous_research_reports_execution_id",
        "autonomous_research_reports",
        ["execution_id"],
    )
    op.create_index(
        "ix_auto_report_org_exec",
        "autonomous_research_reports",
        ["organization_id", "execution_id"],
    )

    # DB-level trigger enforcing same organization across Phase 2/4/7/8/9 FK references
    op.execute(
        """
        CREATE OR REPLACE FUNCTION fn_enforce_phase10_external_org()
        RETURNS TRIGGER AS $$
        DECLARE
            ref_org uuid;
        BEGIN
            IF NEW.simulation_run_id IS NOT NULL THEN
                SELECT organization_id INTO ref_org
                FROM simulation_runs WHERE id = NEW.simulation_run_id;
                IF ref_org IS DISTINCT FROM NEW.organization_id THEN
                    RAISE EXCEPTION 'Cross-org simulation_run_id forbidden'
                    USING ERRCODE = '23514';
                END IF;
            END IF;
            IF NEW.forecast_run_id IS NOT NULL THEN
                SELECT organization_id INTO ref_org
                FROM forecast_runs WHERE id = NEW.forecast_run_id;
                IF ref_org IS DISTINCT FROM NEW.organization_id THEN
                    RAISE EXCEPTION 'Cross-org forecast_run_id forbidden'
                    USING ERRCODE = '23514';
                END IF;
            END IF;
            IF TG_TABLE_NAME = 'research_evidence_links' THEN
                IF NEW.collection_job_id IS NOT NULL THEN
                    SELECT organization_id INTO ref_org
                    FROM collection_jobs WHERE id = NEW.collection_job_id;
                    IF ref_org IS DISTINCT FROM NEW.organization_id THEN
                        RAISE EXCEPTION 'Cross-org collection_job_id forbidden'
                        USING ERRCODE = '23514';
                    END IF;
                END IF;
                IF NEW.raw_evidence_id IS NOT NULL THEN
                    SELECT organization_id INTO ref_org
                    FROM raw_evidence_metadata WHERE id = NEW.raw_evidence_id;
                    IF ref_org IS DISTINCT FROM NEW.organization_id THEN
                        RAISE EXCEPTION 'Cross-org raw_evidence_id forbidden'
                        USING ERRCODE = '23514';
                    END IF;
                END IF;
                IF NEW.product_id IS NOT NULL THEN
                    SELECT organization_id INTO ref_org
                    FROM products WHERE id = NEW.product_id;
                    IF ref_org IS DISTINCT FROM NEW.organization_id THEN
                        RAISE EXCEPTION 'Cross-org product_id forbidden'
                        USING ERRCODE = '23514';
                    END IF;
                END IF;
                IF NEW.competitor_id IS NOT NULL THEN
                    SELECT organization_id INTO ref_org
                    FROM competitors WHERE id = NEW.competitor_id;
                    IF ref_org IS DISTINCT FROM NEW.organization_id THEN
                        RAISE EXCEPTION 'Cross-org competitor_id forbidden'
                        USING ERRCODE = '23514';
                    END IF;
                END IF;
                IF NEW.price_observation_id IS NOT NULL THEN
                    SELECT organization_id INTO ref_org
                    FROM price_observations WHERE id = NEW.price_observation_id;
                    IF ref_org IS DISTINCT FROM NEW.organization_id THEN
                        RAISE EXCEPTION 'Cross-org price_observation_id forbidden'
                        USING ERRCODE = '23514';
                    END IF;
                END IF;
                IF NEW.review_observation_id IS NOT NULL THEN
                    SELECT organization_id INTO ref_org
                    FROM review_observations WHERE id = NEW.review_observation_id;
                    IF ref_org IS DISTINCT FROM NEW.organization_id THEN
                        RAISE EXCEPTION 'Cross-org review_observation_id forbidden'
                        USING ERRCODE = '23514';
                    END IF;
                END IF;
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute("DROP TRIGGER IF EXISTS trg_phase10_rec_external_org ON research_recommendations")
    op.execute(
        """
        CREATE TRIGGER trg_phase10_rec_external_org
        BEFORE INSERT OR UPDATE ON research_recommendations
        FOR EACH ROW EXECUTE FUNCTION fn_enforce_phase10_external_org()
        """
    )
    op.execute("DROP TRIGGER IF EXISTS trg_phase10_ev_external_org ON research_evidence_links")
    op.execute(
        """
        CREATE TRIGGER trg_phase10_ev_external_org
        BEFORE INSERT OR UPDATE ON research_evidence_links
        FOR EACH ROW EXECUTE FUNCTION fn_enforce_phase10_external_org()
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_phase10_ev_external_org ON research_evidence_links;")
    op.execute("DROP TRIGGER IF EXISTS trg_phase10_rec_external_org ON research_recommendations;")
    op.execute("DROP FUNCTION IF EXISTS fn_enforce_phase10_external_org();")

    op.drop_table("autonomous_research_reports")
    op.drop_table("research_approvals")
    op.drop_table("research_evidence_links")
    op.drop_table("research_recommendations")
    op.drop_table("research_findings")

    op.drop_constraint("exec_selected_agents_arr", "research_executions", type_="check")
    op.drop_constraint("fk_research_exec_org_plan", "research_executions", type_="foreignkey")
    op.drop_constraint("fk_research_exec_org_obj", "research_executions", type_="foreignkey")
    op.drop_constraint("fk_research_exec_org_auto_proj", "research_executions", type_="foreignkey")
    op.drop_index("ix_research_executions_execution_plan_id", table_name="research_executions")
    op.drop_index("ix_research_executions_objective_id", table_name="research_executions")
    op.drop_index("ix_research_executions_autonomous_project_id", table_name="research_executions")
    op.drop_column("research_executions", "workflow_version")
    op.drop_column("research_executions", "pause_reason")
    op.drop_column("research_executions", "paused_at")
    op.drop_column("research_executions", "selected_agents")
    op.drop_column("research_executions", "execution_plan_id")
    op.drop_column("research_executions", "objective_id")
    op.drop_column("research_executions", "autonomous_project_id")
    op.drop_constraint("uq_research_exec_org_id", "research_executions", type_="unique")

    op.drop_table("research_execution_plans")
    op.drop_table("research_objectives")
    op.drop_table("autonomous_research_projects")
