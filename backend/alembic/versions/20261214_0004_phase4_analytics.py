"""Phase 4 competitive intelligence and analytics tables.

Revision ID: 20261214_0004
Revises: 20261214_0003
Create Date: 2026-12-14 20:45:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261214_0004"
down_revision: str | Sequence[str] | None = "20261214_0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "market_insights",
        sa.Column("evidence_urls", sa.JSON(), nullable=False, server_default="[]"),
    )
    op.add_column(
        "market_insights",
        sa.Column("data_limitations", sa.JSON(), nullable=False, server_default="[]"),
    )
    op.add_column(
        "market_insights",
        sa.Column("generated_at", sa.DateTime(timezone=True), nullable=True),
    )

    op.create_table(
        "pricing_analytics_snapshots",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("execution_id", sa.Uuid(), nullable=True),
        sa.Column("product_id", sa.Uuid(), nullable=True),
        sa.Column("competitor_id", sa.Uuid(), nullable=True),
        sa.Column("market_id", sa.Uuid(), nullable=True),
        sa.Column("match_group_key", sa.String(length=120), nullable=True),
        sa.Column("country_code", sa.String(length=8), nullable=True),
        sa.Column("currency_code", sa.String(length=8), nullable=False),
        sa.Column("target_currency", sa.String(length=8), nullable=True),
        sa.Column("fx_source", sa.String(length=120), nullable=True),
        sa.Column("exchange_rate_used", sa.Numeric(precision=18, scale=8), nullable=True),
        sa.Column("exchange_rate_timestamp", sa.DateTime(timezone=True), nullable=True),
        sa.Column("current_price", sa.Numeric(precision=14, scale=4), nullable=False),
        sa.Column("lowest_price", sa.Numeric(precision=14, scale=4), nullable=False),
        sa.Column("highest_price", sa.Numeric(precision=14, scale=4), nullable=False),
        sa.Column("average_price", sa.Numeric(precision=14, scale=4), nullable=False),
        sa.Column("median_price", sa.Numeric(precision=14, scale=4), nullable=False),
        sa.Column("price_range", sa.Numeric(precision=14, scale=4), nullable=False),
        sa.Column("original_price", sa.Numeric(precision=14, scale=4), nullable=True),
        sa.Column("discount_percent", sa.Numeric(precision=7, scale=2), nullable=True),
        sa.Column("price_change_percent", sa.Numeric(precision=9, scale=2), nullable=True),
        sa.Column("price_index_value", sa.Numeric(precision=10, scale=4), nullable=True),
        sa.Column("observation_count", sa.Integer(), nullable=False),
        sa.Column("latest_observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("data_freshness", sa.String(length=32), nullable=False),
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
        sa.ForeignKeyConstraint(["competitor_id"], ["competitors.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["execution_id"], ["research_executions.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["market_id"], ["markets.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_pricing_analytics_snapshots_organization_id"),
        "pricing_analytics_snapshots",
        ["organization_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_pricing_analytics_snapshots_execution_id"),
        "pricing_analytics_snapshots",
        ["execution_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_pricing_analytics_snapshots_product_id"),
        "pricing_analytics_snapshots",
        ["product_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_pricing_analytics_snapshots_competitor_id"),
        "pricing_analytics_snapshots",
        ["competitor_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_pricing_analytics_snapshots_market_id"),
        "pricing_analytics_snapshots",
        ["market_id"],
        unique=False,
    )
    op.create_index(
        "ix_pricing_snap_org_prod_curr",
        "pricing_analytics_snapshots",
        ["organization_id", "product_id", "currency_code"],
        unique=False,
    )
    op.create_index(
        "ix_pricing_snap_org_observed",
        "pricing_analytics_snapshots",
        ["organization_id", "latest_observed_at"],
        unique=False,
    )

    op.create_table(
        "competitor_benchmarks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("execution_id", sa.Uuid(), nullable=True),
        sa.Column("competitor_id", sa.Uuid(), nullable=True),
        sa.Column("competitor_name", sa.String(length=200), nullable=False),
        sa.Column("currency_code", sa.String(length=8), nullable=True),
        sa.Column("catalog_breadth", sa.Integer(), nullable=False),
        sa.Column("categories_count", sa.Integer(), nullable=False),
        sa.Column("variants_count", sa.Integer(), nullable=False),
        sa.Column("spec_completeness_ratio", sa.Numeric(precision=5, scale=4), nullable=False),
        sa.Column("avg_price", sa.Numeric(precision=14, scale=4), nullable=True),
        sa.Column("min_price", sa.Numeric(precision=14, scale=4), nullable=True),
        sa.Column("max_price", sa.Numeric(precision=14, scale=4), nullable=True),
        sa.Column("price_position_rank", sa.Integer(), nullable=True),
        sa.Column("price_position_label", sa.String(length=48), nullable=True),
        sa.Column("avg_rating", sa.Numeric(precision=4, scale=2), nullable=True),
        sa.Column("rating_count", sa.Integer(), nullable=False),
        sa.Column("availability_rate", sa.Numeric(precision=5, scale=4), nullable=True),
        sa.Column("countries_covered", sa.JSON(), nullable=False),
        sa.Column("historical_price_changes", sa.Integer(), nullable=False),
        sa.Column("benchmark_payload", sa.JSON(), nullable=False),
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
        sa.ForeignKeyConstraint(["competitor_id"], ["competitors.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["execution_id"], ["research_executions.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_competitor_benchmarks_organization_id"),
        "competitor_benchmarks",
        ["organization_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_competitor_benchmarks_execution_id"),
        "competitor_benchmarks",
        ["execution_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_competitor_benchmarks_competitor_id"),
        "competitor_benchmarks",
        ["competitor_id"],
        unique=False,
    )
    op.create_index(
        "ix_comp_bench_org_name",
        "competitor_benchmarks",
        ["organization_id", "competitor_name"],
        unique=False,
    )

    op.create_table(
        "review_topics",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("execution_id", sa.Uuid(), nullable=True),
        sa.Column("product_id", sa.Uuid(), nullable=True),
        sa.Column("competitor_id", sa.Uuid(), nullable=True),
        sa.Column("topic_key", sa.String(length=64), nullable=False),
        sa.Column("topic_label", sa.String(length=120), nullable=False),
        sa.Column("mention_count", sa.Integer(), nullable=False),
        sa.Column("positive_count", sa.Integer(), nullable=False),
        sa.Column("neutral_count", sa.Integer(), nullable=False),
        sa.Column("negative_count", sa.Integer(), nullable=False),
        sa.Column("is_feature_request", sa.Boolean(), nullable=False),
        sa.Column("is_repeated_complaint", sa.Boolean(), nullable=False),
        sa.Column("avg_rating", sa.Numeric(precision=4, scale=2), nullable=True),
        sa.Column("sample_excerpts", sa.JSON(), nullable=False),
        sa.Column("source_urls", sa.JSON(), nullable=False),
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
        sa.ForeignKeyConstraint(["competitor_id"], ["competitors.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["execution_id"], ["research_executions.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_review_topics_organization_id"),
        "review_topics",
        ["organization_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_review_topics_execution_id"),
        "review_topics",
        ["execution_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_review_topics_product_id"),
        "review_topics",
        ["product_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_review_topics_competitor_id"),
        "review_topics",
        ["competitor_id"],
        unique=False,
    )
    op.create_index(
        "ix_review_topics_org_topic",
        "review_topics",
        ["organization_id", "topic_key"],
        unique=False,
    )

    op.create_table(
        "product_feature_comparisons",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("execution_id", sa.Uuid(), nullable=True),
        sa.Column("comparison_key", sa.String(length=160), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("match_group_id", sa.Uuid(), nullable=True),
        sa.Column("product_ids", sa.JSON(), nullable=False),
        sa.Column("shared_attributes", sa.JSON(), nullable=False),
        sa.Column("differing_attributes", sa.JSON(), nullable=False),
        sa.Column("missing_attributes_by_product", sa.JSON(), nullable=False),
        sa.Column("comparison_rows", sa.JSON(), nullable=False),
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
        sa.ForeignKeyConstraint(["execution_id"], ["research_executions.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_product_feature_comparisons_organization_id"),
        "product_feature_comparisons",
        ["organization_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_product_feature_comparisons_execution_id"),
        "product_feature_comparisons",
        ["execution_id"],
        unique=False,
    )
    op.create_index(
        "ix_prod_feat_cmp_org_key",
        "product_feature_comparisons",
        ["organization_id", "comparison_key"],
        unique=False,
    )

    op.create_table(
        "market_opportunities",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("execution_id", sa.Uuid(), nullable=True),
        sa.Column("opportunity_type", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("country_code", sa.String(length=8), nullable=True),
        sa.Column("confidence_score", sa.Numeric(precision=4, scale=3), nullable=False),
        sa.Column("data_freshness", sa.String(length=32), nullable=False),
        sa.Column("supporting_observations", sa.JSON(), nullable=False),
        sa.Column("competitor_references", sa.JSON(), nullable=False),
        sa.Column("product_references", sa.JSON(), nullable=False),
        sa.Column("evidence_urls", sa.JSON(), nullable=False),
        sa.Column("limitations", sa.JSON(), nullable=False),
        sa.Column("llm_explanation", sa.Text(), nullable=True),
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
        sa.ForeignKeyConstraint(["execution_id"], ["research_executions.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_market_opportunities_organization_id"),
        "market_opportunities",
        ["organization_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_market_opportunities_execution_id"),
        "market_opportunities",
        ["execution_id"],
        unique=False,
    )
    op.create_index(
        "ix_market_opp_org_type_country",
        "market_opportunities",
        ["organization_id", "opportunity_type", "country_code"],
        unique=False,
    )

    op.create_table(
        "intelligence_insights",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("execution_id", sa.Uuid(), nullable=True),
        sa.Column("insight_type", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("measured_facts", sa.JSON(), nullable=False),
        sa.Column("interpretations", sa.JSON(), nullable=False),
        sa.Column("supporting_evidence_refs", sa.JSON(), nullable=False),
        sa.Column("confidence_score", sa.Numeric(precision=4, scale=3), nullable=False),
        sa.Column("data_limitations", sa.JSON(), nullable=False),
        sa.Column("countries_covered", sa.JSON(), nullable=False),
        sa.Column("generated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("quality_status", sa.String(length=32), nullable=False),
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
        sa.ForeignKeyConstraint(["execution_id"], ["research_executions.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_intelligence_insights_organization_id"),
        "intelligence_insights",
        ["organization_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_intelligence_insights_execution_id"),
        "intelligence_insights",
        ["execution_id"],
        unique=False,
    )
    op.create_index(
        "ix_intel_insights_org_type",
        "intelligence_insights",
        ["organization_id", "insight_type"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_intel_insights_org_type", table_name="intelligence_insights")
    op.drop_index(op.f("ix_intelligence_insights_execution_id"), table_name="intelligence_insights")
    op.drop_index(
        op.f("ix_intelligence_insights_organization_id"), table_name="intelligence_insights"
    )
    op.drop_table("intelligence_insights")

    op.drop_index("ix_market_opp_org_type_country", table_name="market_opportunities")
    op.drop_index(op.f("ix_market_opportunities_execution_id"), table_name="market_opportunities")
    op.drop_index(
        op.f("ix_market_opportunities_organization_id"), table_name="market_opportunities"
    )
    op.drop_table("market_opportunities")

    op.drop_index("ix_prod_feat_cmp_org_key", table_name="product_feature_comparisons")
    op.drop_index(
        op.f("ix_product_feature_comparisons_execution_id"),
        table_name="product_feature_comparisons",
    )
    op.drop_index(
        op.f("ix_product_feature_comparisons_organization_id"),
        table_name="product_feature_comparisons",
    )
    op.drop_table("product_feature_comparisons")

    op.drop_index("ix_review_topics_org_topic", table_name="review_topics")
    op.drop_index(op.f("ix_review_topics_competitor_id"), table_name="review_topics")
    op.drop_index(op.f("ix_review_topics_product_id"), table_name="review_topics")
    op.drop_index(op.f("ix_review_topics_execution_id"), table_name="review_topics")
    op.drop_index(op.f("ix_review_topics_organization_id"), table_name="review_topics")
    op.drop_table("review_topics")

    op.drop_index("ix_comp_bench_org_name", table_name="competitor_benchmarks")
    op.drop_index(op.f("ix_competitor_benchmarks_competitor_id"), table_name="competitor_benchmarks")
    op.drop_index(op.f("ix_competitor_benchmarks_execution_id"), table_name="competitor_benchmarks")
    op.drop_index(
        op.f("ix_competitor_benchmarks_organization_id"), table_name="competitor_benchmarks"
    )
    op.drop_table("competitor_benchmarks")

    op.drop_index("ix_pricing_snap_org_observed", table_name="pricing_analytics_snapshots")
    op.drop_index("ix_pricing_snap_org_prod_curr", table_name="pricing_analytics_snapshots")
    op.drop_index(
        op.f("ix_pricing_analytics_snapshots_market_id"),
        table_name="pricing_analytics_snapshots",
    )
    op.drop_index(
        op.f("ix_pricing_analytics_snapshots_competitor_id"),
        table_name="pricing_analytics_snapshots",
    )
    op.drop_index(
        op.f("ix_pricing_analytics_snapshots_product_id"),
        table_name="pricing_analytics_snapshots",
    )
    op.drop_index(
        op.f("ix_pricing_analytics_snapshots_execution_id"),
        table_name="pricing_analytics_snapshots",
    )
    op.drop_index(
        op.f("ix_pricing_analytics_snapshots_organization_id"),
        table_name="pricing_analytics_snapshots",
    )
    op.drop_table("pricing_analytics_snapshots")

    op.drop_column("market_insights", "generated_at")
    op.drop_column("market_insights", "data_limitations")
    op.drop_column("market_insights", "evidence_urls")
