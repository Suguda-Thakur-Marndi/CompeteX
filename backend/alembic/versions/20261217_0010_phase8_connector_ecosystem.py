"""Create Phase 8 Global Data Intelligence & Multi-Source Connector Ecosystem tables.

Revision ID: 20261217_0010
Revises: 20261217_0009
Create Date: 2026-12-17 17:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261217_0010"
down_revision: str | Sequence[str] | None = "20261217_0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "markets",
        sa.Column(
            "supported_languages",
            sa.JSON(),
            server_default=sa.text("'[\"en\"]'"),
            nullable=False,
        ),
    )

    # Enrich seeded global markets IN, US, GB, DE cleanly without altering historical IDs
    for cc, langs_json, tz in (
        ("IN", '["en", "hi"]', "Asia/Kolkata"),
        ("US", '["en"]', "America/New_York"),
        ("GB", '["en"]', "Europe/London"),
        ("DE", '["de", "en"]', "Europe/Berlin"),
    ):
        op.execute(
            sa.text(
                "UPDATE markets SET supported_languages = CAST(:langs AS json), "
                "timezone = COALESCE(timezone, :tz) WHERE UPPER(country_code) = :cc"
            ).bindparams(langs=langs_json, tz=tz, cc=cc)
        )

    op.create_table(
        "connector_registry",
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
        sa.Column("connector_key", sa.String(length=64), nullable=False),
        sa.Column("provider_name", sa.String(length=120), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("category", sa.String(length=48), nullable=False),
        sa.Column("base_url", sa.String(length=500), nullable=False),
        sa.Column("documentation_url", sa.String(length=500), nullable=True),
        sa.Column("supported_countries", sa.JSON(), nullable=False),
        sa.Column("supported_data_categories", sa.JSON(), nullable=False),
        sa.Column("capabilities", sa.JSON(), nullable=False),
        sa.Column("auth_requirements", sa.JSON(), nullable=False),
        sa.Column("permission_requirements", sa.Text(), nullable=False),
        sa.Column("rate_limit_rpm", sa.Integer(), nullable=False),
        sa.Column("freshness_sla_hours", sa.Integer(), nullable=False),
        sa.Column("is_builtin", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("version", sa.String(length=32), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("connector_key"),
    )
    op.create_index("ix_connector_registry_category", "connector_registry", ["category"])
    op.create_index("ix_connector_registry_connector_key", "connector_registry", ["connector_key"])

    op.create_table(
        "connector_configurations",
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
        sa.Column("connector_key", sa.String(length=64), nullable=False),
        sa.Column("research_source_id", sa.Uuid(), nullable=True),
        sa.Column("market_id", sa.Uuid(), nullable=True),
        sa.Column("created_by_id", sa.Uuid(), nullable=True),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("enabled", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("lifecycle_state", sa.String(length=40), nullable=False),
        sa.Column("config_settings", sa.JSON(), nullable=False),
        sa.Column("encrypted_credentials", sa.Text(), nullable=True),
        sa.Column("credential_hint", sa.String(length=200), nullable=True),
        sa.Column("allowed_domains", sa.JSON(), nullable=False),
        sa.Column("custom_rate_limit_rpm", sa.Integer(), nullable=True),
        sa.Column("freshness_window_hours", sa.Integer(), nullable=False),
        sa.Column("last_tested_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["connector_key"], ["connector_registry.connector_key"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["market_id"], ["markets.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["research_source_id"], ["research_sources.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "name", name="uq_connector_cfg_org_name"),
    )
    op.create_index(
        "ix_connector_cfg_org_key", "connector_configurations", ["organization_id", "connector_key"]
    )
    op.create_index(
        "ix_connector_configurations_connector_key", "connector_configurations", ["connector_key"]
    )
    op.create_index(
        "ix_connector_configurations_lifecycle_state",
        "connector_configurations",
        ["lifecycle_state"],
    )
    op.create_index(
        "ix_connector_configurations_market_id", "connector_configurations", ["market_id"]
    )
    op.create_index(
        "ix_connector_configurations_organization_id",
        "connector_configurations",
        ["organization_id"],
    )
    op.create_index(
        "ix_connector_configurations_research_source_id",
        "connector_configurations",
        ["research_source_id"],
    )

    op.create_table(
        "source_policies",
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
        sa.Column("configuration_id", sa.Uuid(), nullable=False),
        sa.Column("connector_key", sa.String(length=64), nullable=False),
        sa.Column(
            "permission_granted", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("permission_evidence_note", sa.Text(), nullable=True),
        sa.Column("allowed_domains", sa.JSON(), nullable=False),
        sa.Column("allowed_countries", sa.JSON(), nullable=False),
        sa.Column("allowed_categories", sa.JSON(), nullable=False),
        sa.Column("license_type", sa.String(length=120), nullable=True),
        sa.Column(
            "attribution_required", sa.Boolean(), server_default=sa.text("true"), nullable=False
        ),
        sa.Column("retention_days", sa.Integer(), nullable=False),
        sa.Column(
            "respects_robots_txt", sa.Boolean(), server_default=sa.text("true"), nullable=False
        ),
        sa.Column("proxy_allowed", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("updated_by_id", sa.Uuid(), nullable=True),
        sa.ForeignKeyConstraint(
            ["configuration_id"], ["connector_configurations.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["updated_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("configuration_id", name="uq_source_policy_cfg"),
    )
    op.create_index("ix_source_policies_configuration_id", "source_policies", ["configuration_id"])
    op.create_index("ix_source_policies_organization_id", "source_policies", ["organization_id"])
    op.create_index(
        "ix_source_policy_org_key", "source_policies", ["organization_id", "connector_key"]
    )

    op.create_table(
        "connector_health_checks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("configuration_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=40), nullable=False),
        sa.Column("healthy", sa.Boolean(), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("http_status", sa.Integer(), nullable=True),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.Column(
            "checked_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["configuration_id"], ["connector_configurations.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_conn_health_cfg_checked", "connector_health_checks", ["configuration_id", "checked_at"]
    )
    op.create_index(
        "ix_connector_health_checks_configuration_id",
        "connector_health_checks",
        ["configuration_id"],
    )
    op.create_index(
        "ix_connector_health_checks_organization_id", "connector_health_checks", ["organization_id"]
    )

    op.create_table(
        "connector_sync_runs",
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
        sa.Column("configuration_id", sa.Uuid(), nullable=False),
        sa.Column("collection_job_id", sa.Uuid(), nullable=True),
        sa.Column("market_id", sa.Uuid(), nullable=True),
        sa.Column("triggered_by_id", sa.Uuid(), nullable=True),
        sa.Column("connector_key", sa.String(length=64), nullable=False),
        sa.Column("trigger_type", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("target_url", sa.String(length=1000), nullable=True),
        sa.Column("query", sa.String(length=255), nullable=True),
        sa.Column(
            "freshness_skipped", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("items_discovered", sa.Integer(), nullable=False),
        sa.Column("items_normalized", sa.Integer(), nullable=False),
        sa.Column("prices_recorded", sa.Integer(), nullable=False),
        sa.Column("reviews_recorded", sa.Integer(), nullable=False),
        sa.Column("matches_created", sa.Integer(), nullable=False),
        sa.Column("errors_count", sa.Integer(), nullable=False),
        sa.Column("error_summary", sa.Text(), nullable=True),
        sa.Column("provenance_summary", sa.JSON(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["collection_job_id"], ["collection_jobs.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["configuration_id"], ["connector_configurations.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["market_id"], ["markets.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["triggered_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "organization_id", "idempotency_key", name="uq_conn_sync_org_idempotency"
        ),
    )
    op.create_index("ix_conn_sync_org_status", "connector_sync_runs", ["organization_id", "status"])
    op.create_index(
        "ix_connector_sync_runs_collection_job_id", "connector_sync_runs", ["collection_job_id"]
    )
    op.create_index(
        "ix_connector_sync_runs_configuration_id", "connector_sync_runs", ["configuration_id"]
    )
    op.create_index("ix_connector_sync_runs_market_id", "connector_sync_runs", ["market_id"])
    op.create_index(
        "ix_connector_sync_runs_organization_id", "connector_sync_runs", ["organization_id"]
    )

    op.create_table(
        "connector_sync_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("sync_run_id", sa.Uuid(), nullable=False),
        sa.Column("stage", sa.String(length=48), nullable=False),
        sa.Column("level", sa.String(length=24), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["sync_run_id"], ["connector_sync_runs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_connector_sync_events_organization_id", "connector_sync_events", ["organization_id"]
    )
    op.create_index(
        "ix_connector_sync_events_sync_run_id", "connector_sync_events", ["sync_run_id"]
    )

    op.create_table(
        "market_source_coverage",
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
        sa.Column("market_id", sa.Uuid(), nullable=False),
        sa.Column("connector_key", sa.String(length=64), nullable=False),
        sa.Column("availability_state", sa.String(length=32), nullable=False),
        sa.Column("product_count", sa.Integer(), nullable=False),
        sa.Column("price_count", sa.Integer(), nullable=False),
        sa.Column("review_count", sa.Integer(), nullable=False),
        sa.Column("fresh_ratio", sa.Numeric(precision=5, scale=4), nullable=False),
        sa.Column("completeness_ratio", sa.Numeric(precision=5, scale=4), nullable=False),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("component_metrics", sa.JSON(), nullable=False),
        sa.Column("coverage_notes", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(["market_id"], ["markets.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "organization_id", "market_id", "connector_key", name="uq_mkt_src_cov_org_mkt_conn"
        ),
    )
    op.create_index("ix_market_source_coverage_market_id", "market_source_coverage", ["market_id"])
    op.create_index(
        "ix_market_source_coverage_organization_id", "market_source_coverage", ["organization_id"]
    )

    op.create_table(
        "product_match_reviews",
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
        sa.Column("primary_product_id", sa.Uuid(), nullable=False),
        sa.Column("candidate_product_id", sa.Uuid(), nullable=False),
        sa.Column("classification", sa.String(length=32), nullable=False),
        sa.Column("review_status", sa.String(length=32), nullable=False),
        sa.Column("confidence_score", sa.Numeric(precision=5, scale=4), nullable=False),
        sa.Column("matched_identifiers", sa.JSON(), nullable=False),
        sa.Column("conflicts", sa.JSON(), nullable=False),
        sa.Column("evidence_summary", sa.JSON(), nullable=False),
        sa.Column("methodology", sa.String(length=120), nullable=False),
        sa.Column("reviewed_by_id", sa.Uuid(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_note", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["candidate_product_id"], ["products.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["primary_product_id"], ["products.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["reviewed_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "organization_id",
            "primary_product_id",
            "candidate_product_id",
            name="uq_prod_match_rev_pair",
        ),
    )
    op.create_index(
        "ix_prod_match_rev_org_status",
        "product_match_reviews",
        ["organization_id", "review_status"],
    )
    op.create_index(
        "ix_product_match_reviews_candidate_product_id",
        "product_match_reviews",
        ["candidate_product_id"],
    )
    op.create_index(
        "ix_product_match_reviews_organization_id", "product_match_reviews", ["organization_id"]
    )
    op.create_index(
        "ix_product_match_reviews_primary_product_id",
        "product_match_reviews",
        ["primary_product_id"],
    )
    op.create_index(
        "ix_product_match_reviews_review_status", "product_match_reviews", ["review_status"]
    )

    op.create_table(
        "review_observations",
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
        sa.Column("product_id", sa.Uuid(), nullable=True),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("configuration_id", sa.Uuid(), nullable=True),
        sa.Column("sync_run_id", sa.Uuid(), nullable=True),
        sa.Column("evidence_id", sa.Uuid(), nullable=True),
        sa.Column("external_review_id", sa.String(length=200), nullable=False),
        sa.Column("rating", sa.Numeric(precision=5, scale=2), nullable=True),
        sa.Column("rating_scale_max", sa.Numeric(precision=5, scale=2), nullable=False),
        sa.Column("review_title", sa.String(length=300), nullable=True),
        sa.Column("review_text", sa.Text(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("verified_purchase", sa.Boolean(), nullable=True),
        sa.Column("language", sa.String(length=16), nullable=True),
        sa.Column(
            "text_access_permitted", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column(
            "is_aggregate_only", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("aggregate_review_count", sa.Integer(), nullable=True),
        sa.Column("source_url", sa.String(length=1000), nullable=False),
        sa.Column("provenance_origin", sa.String(length=32), nullable=False),
        sa.Column("consent_metadata", sa.JSON(), nullable=False),
        sa.Column("raw_payload", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(
            ["configuration_id"], ["connector_configurations.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["evidence_id"], ["raw_evidence_metadata.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["source_id"], ["research_sources.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["sync_run_id"], ["connector_sync_runs.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "organization_id", "source_id", "external_review_id", name="uq_review_obs_org_src_ext"
        ),
    )
    op.create_index(
        "ix_review_obs_org_prod", "review_observations", ["organization_id", "product_id"]
    )
    op.create_index(
        "ix_review_observations_configuration_id", "review_observations", ["configuration_id"]
    )
    op.create_index(
        "ix_review_observations_organization_id", "review_observations", ["organization_id"]
    )
    op.create_index("ix_review_observations_product_id", "review_observations", ["product_id"])
    op.create_index("ix_review_observations_source_id", "review_observations", ["source_id"])


def downgrade() -> None:
    op.drop_table("review_observations")
    op.drop_table("product_match_reviews")
    op.drop_table("market_source_coverage")
    op.drop_table("connector_sync_events")
    op.drop_table("connector_sync_runs")
    op.drop_table("connector_health_checks")
    op.drop_table("source_policies")
    op.drop_table("connector_configurations")
    op.drop_table("connector_registry")
    op.drop_column("markets", "supported_languages")
