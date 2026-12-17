"""Phase 6 strategic intelligence, recommendations, and executive reports tables.

Revision ID: 20261215_0006
Revises: 20261214_0005
Create Date: 2026-12-16 11:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261215_0006"
down_revision: str | Sequence[str] | None = "20261214_0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "strategic_analysis_runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("created_by_id", sa.Uuid(), nullable=True),
        sa.Column("market_country_code", sa.String(length=8), nullable=True),
        sa.Column("target_currency", sa.String(length=8), nullable=True),
        sa.Column("window_days", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("ai_used", sa.Boolean(), nullable=False),
        sa.Column("ai_provider", sa.String(length=32), nullable=True),
        sa.Column("ai_model", sa.String(length=120), nullable=True),
        sa.Column("executive_summary", sa.Text(), nullable=False),
        sa.Column("overall_confidence", sa.Numeric(precision=4, scale=3), nullable=False),
        sa.Column("competitors_analyzed", sa.Integer(), nullable=False),
        sa.Column("products_analyzed", sa.Integer(), nullable=False),
        sa.Column("recommendations_count", sa.Integer(), nullable=False),
        sa.Column("methodology", sa.Text(), nullable=False),
        sa.Column("limitations", sa.JSON(), nullable=False),
        sa.Column("generated_at", sa.DateTime(timezone=True), nullable=False),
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
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_strat_runs_org_generated",
        "strategic_analysis_runs",
        ["organization_id", "generated_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_strategic_analysis_runs_organization_id"),
        "strategic_analysis_runs",
        ["organization_id"],
        unique=False,
    )

    op.create_table(
        "competitor_strategy_profiles",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("analysis_run_id", sa.Uuid(), nullable=False),
        sa.Column("competitor_id", sa.Uuid(), nullable=False),
        sa.Column("competitor_name", sa.String(length=200), nullable=False),
        sa.Column("country_code", sa.String(length=8), nullable=True),
        sa.Column("target_currency", sa.String(length=8), nullable=True),
        sa.Column("strengths", sa.JSON(), nullable=False),
        sa.Column("weaknesses", sa.JSON(), nullable=False),
        sa.Column("unobserved_indicators", sa.JSON(), nullable=False),
        sa.Column("metrics_summary", sa.JSON(), nullable=False),
        sa.Column("recent_change_count", sa.Integer(), nullable=False),
        sa.Column("confidence_score", sa.Numeric(precision=4, scale=3), nullable=False),
        sa.Column("confidence_tier", sa.String(length=32), nullable=False),
        sa.Column("evidence_refs", sa.JSON(), nullable=False),
        sa.Column("limitations", sa.JSON(), nullable=False),
        sa.Column("methodology", sa.Text(), nullable=False),
        sa.Column("latest_observed_at", sa.DateTime(timezone=True), nullable=True),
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
            ["analysis_run_id"], ["strategic_analysis_runs.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["competitor_id"], ["competitors.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_comp_strat_org_comp",
        "competitor_strategy_profiles",
        ["organization_id", "competitor_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_competitor_strategy_profiles_analysis_run_id"),
        "competitor_strategy_profiles",
        ["analysis_run_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_competitor_strategy_profiles_competitor_id"),
        "competitor_strategy_profiles",
        ["competitor_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_competitor_strategy_profiles_organization_id"),
        "competitor_strategy_profiles",
        ["organization_id"],
        unique=False,
    )

    op.create_table(
        "pricing_strategy_recommendations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("analysis_run_id", sa.Uuid(), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("competitor_id", sa.Uuid(), nullable=True),
        sa.Column("product_title", sa.String(length=500), nullable=False),
        sa.Column("competitor_name", sa.String(length=200), nullable=True),
        sa.Column("market_country_code", sa.String(length=8), nullable=True),
        sa.Column("match_group_key", sa.String(length=120), nullable=True),
        sa.Column("strategy_type", sa.String(length=64), nullable=False),
        sa.Column("current_observed_price", sa.Numeric(precision=14, scale=4), nullable=False),
        sa.Column("comparison_median_price", sa.Numeric(precision=14, scale=4), nullable=True),
        sa.Column("comparison_min_price", sa.Numeric(precision=14, scale=4), nullable=True),
        sa.Column("comparison_max_price", sa.Numeric(precision=14, scale=4), nullable=True),
        sa.Column("currency_code", sa.String(length=8), nullable=False),
        sa.Column("fx_source", sa.String(length=120), nullable=True),
        sa.Column("exchange_rate_used", sa.Numeric(precision=18, scale=8), nullable=True),
        sa.Column("exchange_rate_timestamp", sa.DateTime(timezone=True), nullable=True),
        sa.Column("suggested_price_low", sa.Numeric(precision=14, scale=4), nullable=True),
        sa.Column("suggested_price_high", sa.Numeric(precision=14, scale=4), nullable=True),
        sa.Column("target_omitted_reason", sa.Text(), nullable=True),
        sa.Column("volatility_cv_percent", sa.Numeric(precision=9, scale=2), nullable=True),
        sa.Column("price_trend_percent", sa.Numeric(precision=9, scale=2), nullable=True),
        sa.Column("discount_frequency_ratio", sa.Numeric(precision=5, scale=4), nullable=True),
        sa.Column("historical_window_days", sa.Integer(), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("confidence_score", sa.Numeric(precision=4, scale=3), nullable=False),
        sa.Column("confidence_tier", sa.String(length=32), nullable=False),
        sa.Column("evidence_refs", sa.JSON(), nullable=False),
        sa.Column("limitations", sa.JSON(), nullable=False),
        sa.Column("methodology", sa.Text(), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=True),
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
            ["analysis_run_id"], ["strategic_analysis_runs.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["competitor_id"], ["competitors.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_price_strat_org_prod",
        "pricing_strategy_recommendations",
        ["organization_id", "product_id"],
        unique=False,
    )
    op.create_index(
        "ix_price_strat_org_type",
        "pricing_strategy_recommendations",
        ["organization_id", "strategy_type"],
        unique=False,
    )
    op.create_index(
        op.f("ix_pricing_strategy_recommendations_analysis_run_id"),
        "pricing_strategy_recommendations",
        ["analysis_run_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_pricing_strategy_recommendations_competitor_id"),
        "pricing_strategy_recommendations",
        ["competitor_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_pricing_strategy_recommendations_organization_id"),
        "pricing_strategy_recommendations",
        ["organization_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_pricing_strategy_recommendations_product_id"),
        "pricing_strategy_recommendations",
        ["product_id"],
        unique=False,
    )

    op.create_table(
        "product_positioning_analyses",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("analysis_run_id", sa.Uuid(), nullable=False),
        sa.Column("comparison_key", sa.String(length=160), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("equivalence_confidence", sa.Numeric(precision=4, scale=3), nullable=False),
        sa.Column("is_validated_match", sa.Boolean(), nullable=False),
        sa.Column("product_ids", sa.JSON(), nullable=False),
        sa.Column("feature_matrix", sa.JSON(), nullable=False),
        sa.Column("shared_features", sa.JSON(), nullable=False),
        sa.Column("unique_features_by_product", sa.JSON(), nullable=False),
        sa.Column("explicit_gaps_by_product", sa.JSON(), nullable=False),
        sa.Column("unverified_attributes_by_product", sa.JSON(), nullable=False),
        sa.Column("positioning_recommendations", sa.JSON(), nullable=False),
        sa.Column("confidence_score", sa.Numeric(precision=4, scale=3), nullable=False),
        sa.Column("evidence_refs", sa.JSON(), nullable=False),
        sa.Column("limitations", sa.JSON(), nullable=False),
        sa.Column("methodology", sa.Text(), nullable=False),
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
            ["analysis_run_id"], ["strategic_analysis_runs.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_prod_pos_org_key",
        "product_positioning_analyses",
        ["organization_id", "comparison_key"],
        unique=False,
    )
    op.create_index(
        op.f("ix_product_positioning_analyses_analysis_run_id"),
        "product_positioning_analyses",
        ["analysis_run_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_product_positioning_analyses_organization_id"),
        "product_positioning_analyses",
        ["organization_id"],
        unique=False,
    )

    op.create_table(
        "strategic_recommendations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("analysis_run_id", sa.Uuid(), nullable=False),
        sa.Column("recommendation_key", sa.String(length=160), nullable=False),
        sa.Column("category", sa.String(length=64), nullable=False),
        sa.Column("action_type", sa.String(length=64), nullable=False),
        sa.Column("priority", sa.String(length=32), nullable=False),
        sa.Column("priority_score", sa.Numeric(precision=5, scale=2), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("measured_facts", sa.JSON(), nullable=False),
        sa.Column("ai_rationale", sa.Text(), nullable=True),
        sa.Column("country_code", sa.String(length=8), nullable=True),
        sa.Column("competitor_id", sa.Uuid(), nullable=True),
        sa.Column("product_id", sa.Uuid(), nullable=True),
        sa.Column("confidence_score", sa.Numeric(precision=4, scale=3), nullable=False),
        sa.Column("confidence_tier", sa.String(length=32), nullable=False),
        sa.Column("evidence_refs", sa.JSON(), nullable=False),
        sa.Column("limitations", sa.JSON(), nullable=False),
        sa.Column("methodology", sa.Text(), nullable=False),
        sa.Column("reviewed_by_id", sa.Uuid(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_note", sa.Text(), nullable=True),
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
            ["analysis_run_id"], ["strategic_analysis_runs.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["competitor_id"], ["competitors.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["reviewed_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_strat_rec_org_key",
        "strategic_recommendations",
        ["organization_id", "recommendation_key"],
        unique=False,
    )
    op.create_index(
        "ix_strat_rec_org_status_prio",
        "strategic_recommendations",
        ["organization_id", "status", "priority_score"],
        unique=False,
    )
    op.create_index(
        op.f("ix_strategic_recommendations_analysis_run_id"),
        "strategic_recommendations",
        ["analysis_run_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_strategic_recommendations_competitor_id"),
        "strategic_recommendations",
        ["competitor_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_strategic_recommendations_organization_id"),
        "strategic_recommendations",
        ["organization_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_strategic_recommendations_product_id"),
        "strategic_recommendations",
        ["product_id"],
        unique=False,
    )

    op.create_table(
        "executive_reports",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("analysis_run_id", sa.Uuid(), nullable=True),
        sa.Column("created_by_id", sa.Uuid(), nullable=True),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("report_type", sa.String(length=64), nullable=False),
        sa.Column("country_code", sa.String(length=8), nullable=True),
        sa.Column("target_currency", sa.String(length=8), nullable=True),
        sa.Column("window_days", sa.Integer(), nullable=False),
        sa.Column("executive_summary", sa.Text(), nullable=False),
        sa.Column("ai_enhanced", sa.Boolean(), nullable=False),
        sa.Column("ai_provider", sa.String(length=32), nullable=True),
        sa.Column("ai_model", sa.String(length=120), nullable=True),
        sa.Column("overall_confidence", sa.Numeric(precision=4, scale=3), nullable=False),
        sa.Column("sections", sa.JSON(), nullable=False),
        sa.Column("markdown_content", sa.Text(), nullable=False),
        sa.Column("evidence_refs", sa.JSON(), nullable=False),
        sa.Column("limitations", sa.JSON(), nullable=False),
        sa.Column("methodology", sa.Text(), nullable=False),
        sa.Column("generated_at", sa.DateTime(timezone=True), nullable=False),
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
            ["analysis_run_id"], ["strategic_analysis_runs.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_exec_rep_org_gen",
        "executive_reports",
        ["organization_id", "generated_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_executive_reports_analysis_run_id"),
        "executive_reports",
        ["analysis_run_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_executive_reports_organization_id"),
        "executive_reports",
        ["organization_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_executive_reports_organization_id"), table_name="executive_reports")
    op.drop_index(op.f("ix_executive_reports_analysis_run_id"), table_name="executive_reports")
    op.drop_index("ix_exec_rep_org_gen", table_name="executive_reports")
    op.drop_table("executive_reports")

    op.drop_index(
        op.f("ix_strategic_recommendations_product_id"), table_name="strategic_recommendations"
    )
    op.drop_index(
        op.f("ix_strategic_recommendations_organization_id"),
        table_name="strategic_recommendations",
    )
    op.drop_index(
        op.f("ix_strategic_recommendations_competitor_id"), table_name="strategic_recommendations"
    )
    op.drop_index(
        op.f("ix_strategic_recommendations_analysis_run_id"),
        table_name="strategic_recommendations",
    )
    op.drop_index("ix_strat_rec_org_status_prio", table_name="strategic_recommendations")
    op.drop_index("ix_strat_rec_org_key", table_name="strategic_recommendations")
    op.drop_table("strategic_recommendations")

    op.drop_index(
        op.f("ix_product_positioning_analyses_organization_id"),
        table_name="product_positioning_analyses",
    )
    op.drop_index(
        op.f("ix_product_positioning_analyses_analysis_run_id"),
        table_name="product_positioning_analyses",
    )
    op.drop_index("ix_prod_pos_org_key", table_name="product_positioning_analyses")
    op.drop_table("product_positioning_analyses")

    op.drop_index(
        op.f("ix_pricing_strategy_recommendations_product_id"),
        table_name="pricing_strategy_recommendations",
    )
    op.drop_index(
        op.f("ix_pricing_strategy_recommendations_organization_id"),
        table_name="pricing_strategy_recommendations",
    )
    op.drop_index(
        op.f("ix_pricing_strategy_recommendations_competitor_id"),
        table_name="pricing_strategy_recommendations",
    )
    op.drop_index(
        op.f("ix_pricing_strategy_recommendations_analysis_run_id"),
        table_name="pricing_strategy_recommendations",
    )
    op.drop_index("ix_price_strat_org_type", table_name="pricing_strategy_recommendations")
    op.drop_index("ix_price_strat_org_prod", table_name="pricing_strategy_recommendations")
    op.drop_table("pricing_strategy_recommendations")

    op.drop_index(
        op.f("ix_competitor_strategy_profiles_organization_id"),
        table_name="competitor_strategy_profiles",
    )
    op.drop_index(
        op.f("ix_competitor_strategy_profiles_competitor_id"),
        table_name="competitor_strategy_profiles",
    )
    op.drop_index(
        op.f("ix_competitor_strategy_profiles_analysis_run_id"),
        table_name="competitor_strategy_profiles",
    )
    op.drop_index("ix_comp_strat_org_comp", table_name="competitor_strategy_profiles")
    op.drop_table("competitor_strategy_profiles")

    op.drop_index(
        op.f("ix_strategic_analysis_runs_organization_id"), table_name="strategic_analysis_runs"
    )
    op.drop_index("ix_strat_runs_org_generated", table_name="strategic_analysis_runs")
    op.drop_table("strategic_analysis_runs")
