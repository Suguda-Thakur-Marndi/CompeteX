"""Phase 3 autonomous multi-agent research tables.

Revision ID: 20261214_0003
Revises: 20261214_0002
Create Date: 2026-12-14 14:30:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261214_0003"
down_revision: str | Sequence[str] | None = "20261214_0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "research_executions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=True),
        sa.Column("created_by_id", sa.Uuid(), nullable=True),
        sa.Column("objective", sa.Text(), nullable=False),
        sa.Column("category", sa.String(length=120), nullable=True),
        sa.Column("brand_or_product", sa.String(length=200), nullable=True),
        sa.Column("target_countries", sa.JSON(), nullable=False),
        sa.Column("research_depth", sa.String(length=32), nullable=False),
        sa.Column("target_urls", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("current_node", sa.String(length=64), nullable=True),
        sa.Column("progress_percent", sa.Integer(), nullable=False),
        sa.Column("langgraph_thread_id", sa.String(length=128), nullable=False),
        sa.Column("checkpoint_ns", sa.String(length=128), nullable=False),
        sa.Column("model_provider", sa.String(length=32), nullable=True),
        sa.Column("model_name", sa.String(length=120), nullable=True),
        sa.Column("max_duration_seconds", sa.Integer(), nullable=False),
        sa.Column("max_iterations", sa.Integer(), nullable=False),
        sa.Column("max_collection_tasks", sa.Integer(), nullable=False),
        sa.Column("max_retries", sa.Integer(), nullable=False),
        sa.Column("max_tokens", sa.Integer(), nullable=False),
        sa.Column("max_cost_usd", sa.Numeric(precision=10, scale=4), nullable=True),
        sa.Column("iterations_used", sa.Integer(), nullable=False),
        sa.Column("collection_tasks_used", sa.Integer(), nullable=False),
        sa.Column("retries_used", sa.Integer(), nullable=False),
        sa.Column("prompt_tokens", sa.Integer(), nullable=False),
        sa.Column("completion_tokens", sa.Integer(), nullable=False),
        sa.Column("total_tokens", sa.Integer(), nullable=False),
        sa.Column("estimated_cost_usd", sa.Numeric(precision=12, scale=6), nullable=True),
        sa.Column("verified_observations_count", sa.Integer(), nullable=False),
        sa.Column("review_availability_status", sa.String(length=32), nullable=False),
        sa.Column("review_summary_payload", sa.JSON(), nullable=True),
        sa.Column("pricing_summary_payload", sa.JSON(), nullable=True),
        sa.Column("qa_summary_payload", sa.JSON(), nullable=True),
        sa.Column("error_summary", sa.Text(), nullable=True),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("follow_up_interval_hours", sa.Integer(), nullable=True),
        sa.Column("next_scheduled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.ForeignKeyConstraint(
            ["created_by_id"],
            ["users.id"],
            name=op.f("fk_research_executions_created_by_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_research_executions_organization_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["research_projects.id"],
            name=op.f("fk_research_executions_project_id_research_projects"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_research_executions")),
        sa.UniqueConstraint(
            "organization_id",
            "idempotency_key",
            name="uq_research_exec_org_idempotency",
        ),
    )
    op.create_index(
        op.f("ix_research_executions_created_by_id"),
        "research_executions",
        ["created_by_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_research_executions_langgraph_thread_id"),
        "research_executions",
        ["langgraph_thread_id"],
        unique=True,
    )
    op.create_index(
        "ix_research_exec_next_sched",
        "research_executions",
        ["next_scheduled_at"],
        unique=False,
    )
    op.create_index(
        "ix_research_exec_org_status",
        "research_executions",
        ["organization_id", "status"],
        unique=False,
    )
    op.create_index(
        op.f("ix_research_executions_organization_id"),
        "research_executions",
        ["organization_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_research_executions_project_id"),
        "research_executions",
        ["project_id"],
        unique=False,
    )

    op.create_table(
        "research_plans",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("execution_id", sa.Uuid(), nullable=False),
        sa.Column("product_category", sa.String(length=160), nullable=True),
        sa.Column("interpreted_objective", sa.Text(), nullable=False),
        sa.Column("target_countries", sa.JSON(), nullable=False),
        sa.Column("research_depth", sa.String(length=32), nullable=False),
        sa.Column("required_data_types", sa.JSON(), nullable=False),
        sa.Column("selected_sources", sa.JSON(), nullable=False),
        sa.Column("planned_tasks", sa.JSON(), nullable=False),
        sa.Column("unsupported_requests", sa.JSON(), nullable=False),
        sa.Column("estimated_tasks_count", sa.Integer(), nullable=False),
        sa.Column("plan_payload", sa.JSON(), nullable=False),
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
        sa.ForeignKeyConstraint(
            ["execution_id"],
            ["research_executions.id"],
            name=op.f("fk_research_plans_execution_id_research_executions"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_research_plans_organization_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_research_plans")),
    )
    op.create_index(
        op.f("ix_research_plans_execution_id"),
        "research_plans",
        ["execution_id"],
        unique=True,
    )
    op.create_index(
        op.f("ix_research_plans_organization_id"),
        "research_plans",
        ["organization_id"],
        unique=False,
    )

    op.create_table(
        "agent_runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("execution_id", sa.Uuid(), nullable=False),
        sa.Column("agent_name", sa.String(length=64), nullable=False),
        sa.Column("node_name", sa.String(length=64), nullable=False),
        sa.Column("attempt_number", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("current_task", sa.String(length=500), nullable=True),
        sa.Column("progress_percent", sa.Integer(), nullable=False),
        sa.Column("model_provider", sa.String(length=32), nullable=True),
        sa.Column("model_name", sa.String(length=120), nullable=True),
        sa.Column("prompt_tokens", sa.Integer(), nullable=False),
        sa.Column("completion_tokens", sa.Integer(), nullable=False),
        sa.Column("total_tokens", sa.Integer(), nullable=False),
        sa.Column("estimated_cost_usd", sa.Numeric(precision=12, scale=6), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("input_summary", sa.JSON(), nullable=False),
        sa.Column("output_summary", sa.JSON(), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.ForeignKeyConstraint(
            ["execution_id"],
            ["research_executions.id"],
            name=op.f("fk_agent_runs_execution_id_research_executions"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_agent_runs_organization_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_agent_runs")),
    )
    op.create_index(
        "ix_agent_runs_exec_node",
        "agent_runs",
        ["execution_id", "node_name"],
        unique=False,
    )
    op.create_index(
        op.f("ix_agent_runs_execution_id"),
        "agent_runs",
        ["execution_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_agent_runs_organization_id"),
        "agent_runs",
        ["organization_id"],
        unique=False,
    )

    op.create_table(
        "agent_execution_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("execution_id", sa.Uuid(), nullable=False),
        sa.Column("agent_run_id", sa.Uuid(), nullable=True),
        sa.Column("agent_name", sa.String(length=64), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("details", sa.JSON(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["agent_run_id"],
            ["agent_runs.id"],
            name=op.f("fk_agent_execution_events_agent_run_id_agent_runs"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["execution_id"],
            ["research_executions.id"],
            name=op.f("fk_agent_execution_events_execution_id_research_executions"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_agent_execution_events_organization_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_agent_execution_events")),
    )
    op.create_index(
        op.f("ix_agent_execution_events_agent_run_id"),
        "agent_execution_events",
        ["agent_run_id"],
        unique=False,
    )
    op.create_index(
        "ix_agent_events_exec_created",
        "agent_execution_events",
        ["execution_id", "created_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_agent_execution_events_execution_id"),
        "agent_execution_events",
        ["execution_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_agent_execution_events_organization_id"),
        "agent_execution_events",
        ["organization_id"],
        unique=False,
    )

    op.create_table(
        "discovered_competitors",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("execution_id", sa.Uuid(), nullable=False),
        sa.Column("competitor_id", sa.Uuid(), nullable=True),
        sa.Column("market_id", sa.Uuid(), nullable=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("competitor_type", sa.String(length=32), nullable=False),
        sa.Column("domain", sa.String(length=255), nullable=True),
        sa.Column("website_url", sa.String(length=500), nullable=True),
        sa.Column("categories", sa.JSON(), nullable=False),
        sa.Column("confidence_score", sa.Numeric(precision=4, scale=3), nullable=False),
        sa.Column("qa_status", sa.String(length=32), nullable=False),
        sa.Column("discovery_rationale", sa.Text(), nullable=True),
        sa.Column("source_key", sa.String(length=64), nullable=True),
        sa.Column("source_url", sa.String(length=1000), nullable=False),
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
        sa.ForeignKeyConstraint(
            ["competitor_id"],
            ["competitors.id"],
            name=op.f("fk_discovered_competitors_competitor_id_competitors"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["execution_id"],
            ["research_executions.id"],
            name=op.f("fk_discovered_competitors_execution_id_research_executions"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["market_id"],
            ["markets.id"],
            name=op.f("fk_discovered_competitors_market_id_markets"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_discovered_competitors_organization_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_discovered_competitors")),
    )
    op.create_index(
        "ix_disc_comp_exec_qa",
        "discovered_competitors",
        ["execution_id", "qa_status"],
        unique=False,
    )
    op.create_index(
        op.f("ix_discovered_competitors_competitor_id"),
        "discovered_competitors",
        ["competitor_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_discovered_competitors_execution_id"),
        "discovered_competitors",
        ["execution_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_discovered_competitors_market_id"),
        "discovered_competitors",
        ["market_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_discovered_competitors_organization_id"),
        "discovered_competitors",
        ["organization_id"],
        unique=False,
    )

    op.create_table(
        "product_match_results",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("execution_id", sa.Uuid(), nullable=False),
        sa.Column("primary_product_id", sa.Uuid(), nullable=False),
        sa.Column("matched_product_id", sa.Uuid(), nullable=False),
        sa.Column("match_confidence", sa.Numeric(precision=4, scale=3), nullable=False),
        sa.Column("validation_status", sa.String(length=32), nullable=False),
        sa.Column("qa_status", sa.String(length=32), nullable=False),
        sa.Column("matched_identifiers", sa.JSON(), nullable=False),
        sa.Column("differences", sa.JSON(), nullable=False),
        sa.Column("matching_explanation", sa.Text(), nullable=False),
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
        sa.ForeignKeyConstraint(
            ["execution_id"],
            ["research_executions.id"],
            name=op.f("fk_product_match_results_execution_id_research_executions"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["matched_product_id"],
            ["products.id"],
            name=op.f("fk_product_match_results_matched_product_id_products"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_product_match_results_organization_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["primary_product_id"],
            ["products.id"],
            name=op.f("fk_product_match_results_primary_product_id_products"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_product_match_results")),
    )
    op.create_index(
        "ix_prod_match_exec_qa",
        "product_match_results",
        ["execution_id", "qa_status"],
        unique=False,
    )
    op.create_index(
        op.f("ix_product_match_results_execution_id"),
        "product_match_results",
        ["execution_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_product_match_results_matched_product_id"),
        "product_match_results",
        ["matched_product_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_product_match_results_organization_id"),
        "product_match_results",
        ["organization_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_product_match_results_primary_product_id"),
        "product_match_results",
        ["primary_product_id"],
        unique=False,
    )

    op.create_table(
        "market_insights",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("execution_id", sa.Uuid(), nullable=False),
        sa.Column("insight_type", sa.String(length=48), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("measured_facts", sa.JSON(), nullable=False),
        sa.Column("interpretations", sa.JSON(), nullable=False),
        sa.Column("confidence_score", sa.Numeric(precision=4, scale=3), nullable=False),
        sa.Column("qa_status", sa.String(length=32), nullable=False),
        sa.Column("countries_covered", sa.JSON(), nullable=False),
        sa.Column("supporting_product_ids", sa.JSON(), nullable=False),
        sa.Column("supporting_price_ids", sa.JSON(), nullable=False),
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
        sa.ForeignKeyConstraint(
            ["execution_id"],
            ["research_executions.id"],
            name=op.f("fk_market_insights_execution_id_research_executions"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_market_insights_organization_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_market_insights")),
    )
    op.create_index(
        "ix_market_insights_exec_type",
        "market_insights",
        ["execution_id", "insight_type"],
        unique=False,
    )
    op.create_index(
        op.f("ix_market_insights_execution_id"),
        "market_insights",
        ["execution_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_market_insights_organization_id"),
        "market_insights",
        ["organization_id"],
        unique=False,
    )

    op.create_table(
        "research_evidence_references",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("execution_id", sa.Uuid(), nullable=False),
        sa.Column("collection_job_id", sa.Uuid(), nullable=True),
        sa.Column("raw_evidence_id", sa.Uuid(), nullable=True),
        sa.Column("product_id", sa.Uuid(), nullable=True),
        sa.Column("price_observation_id", sa.Uuid(), nullable=True),
        sa.Column("source_key", sa.String(length=64), nullable=True),
        sa.Column("source_url", sa.String(length=1000), nullable=False),
        sa.Column("entity_type", sa.String(length=48), nullable=False),
        sa.Column("entity_id", sa.Uuid(), nullable=True),
        sa.Column("evidence_summary", sa.Text(), nullable=True),
        sa.Column("captured_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["collection_job_id"],
            ["collection_jobs.id"],
            name=op.f("fk_research_evidence_references_collection_job_id_collection_jobs"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["execution_id"],
            ["research_executions.id"],
            name=op.f("fk_research_evidence_references_execution_id_research_executions"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_research_evidence_references_organization_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["price_observation_id"],
            ["price_observations.id"],
            name=op.f("fk_research_evidence_references_price_observation_id_price_observations"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["products.id"],
            name=op.f("fk_research_evidence_references_product_id_products"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["raw_evidence_id"],
            ["raw_evidence_metadata.id"],
            name=op.f("fk_research_evidence_references_raw_evidence_id_raw_evidence_metadata"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_research_evidence_references")),
    )
    op.create_index(
        "ix_research_ev_exec_entity",
        "research_evidence_references",
        ["execution_id", "entity_type"],
        unique=False,
    )
    op.create_index(
        op.f("ix_research_evidence_references_collection_job_id"),
        "research_evidence_references",
        ["collection_job_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_research_evidence_references_execution_id"),
        "research_evidence_references",
        ["execution_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_research_evidence_references_organization_id"),
        "research_evidence_references",
        ["organization_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_research_evidence_references_price_observation_id"),
        "research_evidence_references",
        ["price_observation_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_research_evidence_references_product_id"),
        "research_evidence_references",
        ["product_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_research_evidence_references_raw_evidence_id"),
        "research_evidence_references",
        ["raw_evidence_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_research_evidence_references_raw_evidence_id"),
        table_name="research_evidence_references",
    )
    op.drop_index(
        op.f("ix_research_evidence_references_product_id"),
        table_name="research_evidence_references",
    )
    op.drop_index(
        op.f("ix_research_evidence_references_price_observation_id"),
        table_name="research_evidence_references",
    )
    op.drop_index(
        op.f("ix_research_evidence_references_organization_id"),
        table_name="research_evidence_references",
    )
    op.drop_index(
        op.f("ix_research_evidence_references_execution_id"),
        table_name="research_evidence_references",
    )
    op.drop_index(
        op.f("ix_research_evidence_references_collection_job_id"),
        table_name="research_evidence_references",
    )
    op.drop_index("ix_research_ev_exec_entity", table_name="research_evidence_references")
    op.drop_table("research_evidence_references")

    op.drop_index(op.f("ix_market_insights_organization_id"), table_name="market_insights")
    op.drop_index(op.f("ix_market_insights_execution_id"), table_name="market_insights")
    op.drop_index("ix_market_insights_exec_type", table_name="market_insights")
    op.drop_table("market_insights")

    op.drop_index(
        op.f("ix_product_match_results_primary_product_id"),
        table_name="product_match_results",
    )
    op.drop_index(
        op.f("ix_product_match_results_organization_id"),
        table_name="product_match_results",
    )
    op.drop_index(
        op.f("ix_product_match_results_matched_product_id"),
        table_name="product_match_results",
    )
    op.drop_index(
        op.f("ix_product_match_results_execution_id"),
        table_name="product_match_results",
    )
    op.drop_index("ix_prod_match_exec_qa", table_name="product_match_results")
    op.drop_table("product_match_results")

    op.drop_index(
        op.f("ix_discovered_competitors_organization_id"),
        table_name="discovered_competitors",
    )
    op.drop_index(
        op.f("ix_discovered_competitors_market_id"),
        table_name="discovered_competitors",
    )
    op.drop_index(
        op.f("ix_discovered_competitors_execution_id"),
        table_name="discovered_competitors",
    )
    op.drop_index(
        op.f("ix_discovered_competitors_competitor_id"),
        table_name="discovered_competitors",
    )
    op.drop_index("ix_disc_comp_exec_qa", table_name="discovered_competitors")
    op.drop_table("discovered_competitors")

    op.drop_index(
        op.f("ix_agent_execution_events_organization_id"),
        table_name="agent_execution_events",
    )
    op.drop_index(
        op.f("ix_agent_execution_events_execution_id"),
        table_name="agent_execution_events",
    )
    op.drop_index("ix_agent_events_exec_created", table_name="agent_execution_events")
    op.drop_index(
        op.f("ix_agent_execution_events_agent_run_id"),
        table_name="agent_execution_events",
    )
    op.drop_table("agent_execution_events")

    op.drop_index(op.f("ix_agent_runs_organization_id"), table_name="agent_runs")
    op.drop_index(op.f("ix_agent_runs_execution_id"), table_name="agent_runs")
    op.drop_index("ix_agent_runs_exec_node", table_name="agent_runs")
    op.drop_table("agent_runs")

    op.drop_index(op.f("ix_research_plans_organization_id"), table_name="research_plans")
    op.drop_index(op.f("ix_research_plans_execution_id"), table_name="research_plans")
    op.drop_table("research_plans")

    op.drop_index(op.f("ix_research_executions_project_id"), table_name="research_executions")
    op.drop_index(op.f("ix_research_executions_organization_id"), table_name="research_executions")
    op.drop_index("ix_research_exec_org_status", table_name="research_executions")
    op.drop_index("ix_research_exec_next_sched", table_name="research_executions")
    op.drop_index(
        op.f("ix_research_executions_langgraph_thread_id"),
        table_name="research_executions",
    )
    op.drop_index(op.f("ix_research_executions_created_by_id"), table_name="research_executions")
    op.drop_table("research_executions")
