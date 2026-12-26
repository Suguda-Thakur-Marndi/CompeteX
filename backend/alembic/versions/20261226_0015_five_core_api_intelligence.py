"""Additive migration for Five Core API unified competitor intelligence tables."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "20261226_0015"
down_revision = "20261219_0014"
branch_labels = None
depends_on = None

JSONBType = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.create_table(
        "external_research_jobs",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "organization_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "created_by_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("idempotency_key", sa.String(128), nullable=True),
        sa.Column("company_name", sa.String(200), nullable=False),
        sa.Column("industry", sa.String(160), nullable=False),
        sa.Column("objective", sa.Text(), nullable=False),
        sa.Column(
            "competitor_names_json",
            JSONBType,
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "competitor_urls_json",
            JSONBType,
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "options_json",
            JSONBType,
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.String(32),
            server_default=sa.text("'queued'"),
            nullable=False,
        ),
        sa.Column(
            "current_stage",
            sa.String(64),
            server_default=sa.text("'queued'"),
            nullable=False,
        ),
        sa.Column("progress_pct", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("attempt_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "provider_status_json",
            JSONBType,
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "missing_providers_json",
            JSONBType,
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "warnings_json",
            JSONBType,
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "analysis_json",
            JSONBType,
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("error_summary", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint(
            "organization_id",
            "idempotency_key",
            name="uq_ext_research_job_org_idemp",
        ),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'completed', 'partial_success', "
            "'cancelled', 'failed')",
            name="ext_research_job_status_valid",
        ),
    )
    op.create_index("ix_ext_research_job_org_id", "external_research_jobs", ["organization_id"])
    op.create_index("ix_ext_research_job_created_by", "external_research_jobs", ["created_by_id"])
    op.create_index(
        "ix_ext_research_job_org_status",
        "external_research_jobs",
        ["organization_id", "status"],
    )
    op.create_index(
        "ix_ext_research_job_org_created",
        "external_research_jobs",
        ["organization_id", "created_at"],
    )

    op.create_table(
        "external_research_sources",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "organization_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "job_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("external_research_jobs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("provider_name", sa.String(32), nullable=False),
        sa.Column("source_type", sa.String(48), nullable=False),
        sa.Column("url", sa.String(1000), nullable=False),
        sa.Column("canonical_url_hash", sa.String(64), nullable=False),
        sa.Column("title", sa.String(500), nullable=False),
        sa.Column("source_domain", sa.String(255), nullable=True),
        sa.Column("source_publisher", sa.String(255), nullable=True),
        sa.Column("competitor_name", sa.String(200), nullable=True),
        sa.Column("search_query", sa.String(300), nullable=True),
        sa.Column("rank_position", sa.Integer(), nullable=True),
        sa.Column("snippet", sa.Text(), nullable=True),
        sa.Column("normalized_content", sa.Text(), nullable=True),
        sa.Column("content_sha256", sa.String(64), nullable=True),
        sa.Column(
            "verification_status",
            sa.String(32),
            server_default=sa.text("'collected_unverified'"),
            nullable=False,
        ),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "collected_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "metadata_json",
            JSONBType,
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.UniqueConstraint(
            "job_id",
            "canonical_url_hash",
            "provider_name",
            "source_type",
            name="uq_ext_research_src_dedup",
        ),
    )
    op.create_index("ix_ext_research_src_org_id", "external_research_sources", ["organization_id"])
    op.create_index("ix_ext_research_src_job_id", "external_research_sources", ["job_id"])
    op.create_index(
        "ix_ext_research_src_org_provider",
        "external_research_sources",
        ["organization_id", "provider_name"],
    )
    op.create_index(
        "ix_ext_research_src_org_query",
        "external_research_sources",
        ["organization_id", "search_query"],
    )


def downgrade() -> None:
    op.drop_table("external_research_sources")
    op.drop_table("external_research_jobs")
