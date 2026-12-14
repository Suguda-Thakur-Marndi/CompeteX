"""Phase 2 data acquisition tables and initial market/source definitions.

Revision ID: 20261214_0002
Revises: 20261214_0001
Create Date: 2026-12-14 08:15:00
"""

from collections.abc import Sequence
import uuid

from alembic import op
import sqlalchemy as sa

revision: str = "20261214_0002"
down_revision: str | Sequence[str] | None = "20261214_0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("markets", sa.Column("default_locale", sa.String(length=16), nullable=True))
    op.add_column("markets", sa.Column("timezone", sa.String(length=64), nullable=True))

    op.create_table(
        "research_sources",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("source_key", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("source_type", sa.String(length=32), nullable=False),
        sa.Column("base_url", sa.String(length=500), nullable=False),
        sa.Column("supported_countries", sa.JSON(), nullable=False),
        sa.Column("supported_methods", sa.JSON(), nullable=False),
        sa.Column("requires_proxy", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("permissions_notes", sa.Text(), nullable=True),
        sa.Column("config_metadata", sa.JSON(), nullable=False),
        sa.Column("last_collected_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.PrimaryKeyConstraint("id", name=op.f("pk_research_sources")),
    )
    op.create_index(
        op.f("ix_research_sources_source_key"),
        "research_sources",
        ["source_key"],
        unique=True,
    )

    op.create_table(
        "competitors",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("market_id", sa.Uuid(), nullable=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("slug", sa.String(length=160), nullable=False),
        sa.Column("domain", sa.String(length=255), nullable=True),
        sa.Column("website_url", sa.String(length=500), nullable=True),
        sa.Column("source_key", sa.String(length=64), nullable=True),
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
            ["market_id"],
            ["markets.id"],
            name=op.f("fk_competitors_market_id_markets"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_competitors_organization_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_competitors")),
        sa.UniqueConstraint("organization_id", "slug", name="uq_competitors_org_slug"),
    )
    op.create_index(
        op.f("ix_competitors_market_id"), "competitors", ["market_id"], unique=False
    )
    op.create_index(
        op.f("ix_competitors_organization_id"),
        "competitors",
        ["organization_id"],
        unique=False,
    )

    op.create_table(
        "products",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=True),
        sa.Column("competitor_id", sa.Uuid(), nullable=True),
        sa.Column("market_id", sa.Uuid(), nullable=True),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("external_id", sa.String(length=255), nullable=False),
        sa.Column("title", sa.String(length=500), nullable=False),
        sa.Column("brand", sa.String(length=200), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("product_url", sa.String(length=1000), nullable=False),
        sa.Column("image_urls", sa.JSON(), nullable=False),
        sa.Column("category", sa.String(length=255), nullable=True),
        sa.Column("model_number", sa.String(length=120), nullable=True),
        sa.Column("sku", sa.String(length=120), nullable=True),
        sa.Column("gtin", sa.String(length=64), nullable=True),
        sa.Column("specifications", sa.JSON(), nullable=False),
        sa.Column("availability", sa.String(length=64), nullable=True),
        sa.Column("data_quality_status", sa.String(length=32), nullable=False),
        sa.Column("source_url", sa.String(length=1000), nullable=False),
        sa.Column("collected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("raw_attributes", sa.JSON(), nullable=False),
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
            name=op.f("fk_products_competitor_id_competitors"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["market_id"],
            ["markets.id"],
            name=op.f("fk_products_market_id_markets"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_products_organization_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["research_projects.id"],
            name=op.f("fk_products_project_id_research_projects"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["research_sources.id"],
            name=op.f("fk_products_source_id_research_sources"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_products")),
        sa.UniqueConstraint(
            "organization_id",
            "source_id",
            "external_id",
            name="uq_products_org_source_external_id",
        ),
    )
    op.create_index(op.f("ix_products_competitor_id"), "products", ["competitor_id"], unique=False)
    op.create_index("ix_products_gtin", "products", ["gtin"], unique=False)
    op.create_index(op.f("ix_products_market_id"), "products", ["market_id"], unique=False)
    op.create_index("ix_products_org_market", "products", ["organization_id", "market_id"])
    op.create_index(
        op.f("ix_products_organization_id"), "products", ["organization_id"], unique=False
    )
    op.create_index(op.f("ix_products_project_id"), "products", ["project_id"], unique=False)
    op.create_index(op.f("ix_products_source_id"), "products", ["source_id"], unique=False)

    op.create_table(
        "product_variants",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("sku", sa.String(length=120), nullable=True),
        sa.Column("gtin", sa.String(length=64), nullable=True),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("attributes", sa.JSON(), nullable=False),
        sa.Column("availability", sa.String(length=64), nullable=True),
        sa.Column("variant_url", sa.String(length=1000), nullable=True),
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
            ["product_id"],
            ["products.id"],
            name=op.f("fk_product_variants_product_id_products"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_product_variants")),
    )
    op.create_index(
        op.f("ix_product_variants_product_id"), "product_variants", ["product_id"], unique=False
    )

    op.create_table(
        "collection_jobs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=True),
        sa.Column("market_id", sa.Uuid(), nullable=True),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("created_by_id", sa.Uuid(), nullable=True),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("query", sa.String(length=255), nullable=True),
        sa.Column("target_url", sa.String(length=1000), nullable=True),
        sa.Column("collection_method", sa.String(length=32), nullable=False),
        sa.Column("use_proxy", sa.Boolean(), nullable=False),
        sa.Column("max_items", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("max_attempts", sa.Integer(), nullable=False),
        sa.Column("items_discovered", sa.Integer(), nullable=False),
        sa.Column("items_extracted", sa.Integer(), nullable=False),
        sa.Column("prices_recorded", sa.Integer(), nullable=False),
        sa.Column("errors_count", sa.Integer(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_summary", sa.Text(), nullable=True),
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
            name=op.f("fk_collection_jobs_created_by_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["market_id"],
            ["markets.id"],
            name=op.f("fk_collection_jobs_market_id_markets"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_collection_jobs_organization_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["research_projects.id"],
            name=op.f("fk_collection_jobs_project_id_research_projects"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["research_sources.id"],
            name=op.f("fk_collection_jobs_source_id_research_sources"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_collection_jobs")),
        sa.UniqueConstraint(
            "organization_id", "idempotency_key", name="uq_collection_jobs_org_idempotency"
        ),
    )
    op.create_index(
        op.f("ix_collection_jobs_created_by_id"),
        "collection_jobs",
        ["created_by_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_collection_jobs_market_id"), "collection_jobs", ["market_id"], unique=False
    )
    op.create_index(
        "ix_collection_jobs_org_status", "collection_jobs", ["organization_id", "status"]
    )
    op.create_index(
        op.f("ix_collection_jobs_organization_id"),
        "collection_jobs",
        ["organization_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_collection_jobs_project_id"), "collection_jobs", ["project_id"], unique=False
    )
    op.create_index(
        op.f("ix_collection_jobs_source_id"), "collection_jobs", ["source_id"], unique=False
    )

    op.create_table(
        "raw_evidence_metadata",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("source_url", sa.String(length=1000), nullable=False),
        sa.Column("storage_backend", sa.String(length=32), nullable=False),
        sa.Column("storage_uri", sa.String(length=1000), nullable=False),
        sa.Column("content_type", sa.String(length=120), nullable=False),
        sa.Column("byte_size", sa.Integer(), nullable=False),
        sa.Column("sha256_checksum", sa.String(length=64), nullable=False),
        sa.Column("http_status", sa.Integer(), nullable=True),
        sa.Column("extraction_status", sa.String(length=32), nullable=False),
        sa.Column(
            "captured_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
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
            ["job_id"],
            ["collection_jobs.id"],
            name=op.f("fk_raw_evidence_metadata_job_id_collection_jobs"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_raw_evidence_metadata_organization_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["research_sources.id"],
            name=op.f("fk_raw_evidence_metadata_source_id_research_sources"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_raw_evidence_metadata")),
    )
    op.create_index(
        "ix_raw_evidence_job_captured", "raw_evidence_metadata", ["job_id", "captured_at"]
    )
    op.create_index(
        op.f("ix_raw_evidence_metadata_job_id"), "raw_evidence_metadata", ["job_id"], unique=False
    )
    op.create_index(
        op.f("ix_raw_evidence_metadata_organization_id"),
        "raw_evidence_metadata",
        ["organization_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_raw_evidence_metadata_source_id"),
        "raw_evidence_metadata",
        ["source_id"],
        unique=False,
    )

    op.create_table(
        "collection_errors",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=True),
        sa.Column("stage", sa.String(length=32), nullable=False),
        sa.Column("error_code", sa.String(length=64), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("target_url", sa.String(length=1000), nullable=True),
        sa.Column("retryable", sa.Boolean(), nullable=False),
        sa.Column("details", sa.JSON(), nullable=True),
        sa.Column(
            "occurred_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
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
            ["job_id"],
            ["collection_jobs.id"],
            name=op.f("fk_collection_errors_job_id_collection_jobs"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_collection_errors_organization_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["research_sources.id"],
            name=op.f("fk_collection_errors_source_id_research_sources"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_collection_errors")),
    )
    op.create_index(
        op.f("ix_collection_errors_job_id"), "collection_errors", ["job_id"], unique=False
    )
    op.create_index(
        op.f("ix_collection_errors_organization_id"),
        "collection_errors",
        ["organization_id"],
        unique=False,
    )

    op.create_table(
        "price_observations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("variant_id", sa.Uuid(), nullable=True),
        sa.Column("market_id", sa.Uuid(), nullable=True),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=True),
        sa.Column("evidence_id", sa.Uuid(), nullable=True),
        sa.Column("price_amount", sa.Numeric(precision=14, scale=4), nullable=False),
        sa.Column("original_price_amount", sa.Numeric(precision=14, scale=4), nullable=True),
        sa.Column("currency_code", sa.String(length=8), nullable=False),
        sa.Column("normalized_currency_code", sa.String(length=8), nullable=True),
        sa.Column("normalized_price_amount", sa.Numeric(precision=14, scale=4), nullable=True),
        sa.Column("exchange_rate_used", sa.Numeric(precision=18, scale=8), nullable=True),
        sa.Column("exchange_rate_timestamp", sa.DateTime(timezone=True), nullable=True),
        sa.Column("conversion_status", sa.String(length=32), nullable=False),
        sa.Column("is_discounted", sa.Boolean(), nullable=False),
        sa.Column("tax_included", sa.Boolean(), nullable=True),
        sa.Column("shipping_info", sa.String(length=255), nullable=True),
        sa.Column("availability", sa.String(length=64), nullable=True),
        sa.Column("data_quality_status", sa.String(length=32), nullable=False),
        sa.Column("source_url", sa.String(length=1000), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["evidence_id"],
            ["raw_evidence_metadata.id"],
            name=op.f("fk_price_observations_evidence_id_raw_evidence_metadata"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["collection_jobs.id"],
            name=op.f("fk_price_observations_job_id_collection_jobs"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["market_id"],
            ["markets.id"],
            name=op.f("fk_price_observations_market_id_markets"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_price_observations_organization_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["products.id"],
            name=op.f("fk_price_observations_product_id_products"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["research_sources.id"],
            name=op.f("fk_price_observations_source_id_research_sources"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["variant_id"],
            ["product_variants.id"],
            name=op.f("fk_price_observations_variant_id_product_variants"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_price_observations")),
    )
    op.create_index(
        "ix_price_obs_org_market_observed",
        "price_observations",
        ["organization_id", "market_id", "observed_at"],
    )
    op.create_index(
        "ix_price_obs_product_observed",
        "price_observations",
        ["product_id", "observed_at"],
    )
    op.create_index(
        op.f("ix_price_observations_job_id"), "price_observations", ["job_id"], unique=False
    )
    op.create_index(
        op.f("ix_price_observations_market_id"), "price_observations", ["market_id"], unique=False
    )
    op.create_index(
        op.f("ix_price_observations_organization_id"),
        "price_observations",
        ["organization_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_price_observations_product_id"), "price_observations", ["product_id"], unique=False
    )
    op.create_index(
        op.f("ix_price_observations_source_id"), "price_observations", ["source_id"], unique=False
    )

    # Seed initial Phase 2 global markets idempotently
    markets_seed = [
        ("IN", "India", "IN", "INR", "Asia-Pacific", "en-IN", "Asia/Kolkata"),
        ("US", "United States", "US", "USD", "North America", "en-US", "America/New_York"),
        ("GB", "United Kingdom", "GB", "GBP", "Europe", "en-GB", "Europe/London"),
        ("DE", "Germany", "DE", "EUR", "Europe", "de-DE", "Europe/Berlin"),
    ]
    conn = op.get_bind()
    for code, name, country_code, currency_code, region, locale, tz in markets_seed:
        conn.execute(
            sa.text(
                """
                INSERT INTO markets (
                    id, code, name, country_code, currency_code, region,
                    default_locale, timezone, is_active
                )
                VALUES (
                    :id, :code, :name, :country_code, :currency_code, :region,
                    :default_locale, :timezone, true
                )
                ON CONFLICT (code) DO UPDATE
                SET default_locale = COALESCE(markets.default_locale, EXCLUDED.default_locale),
                    timezone = COALESCE(markets.timezone, EXCLUDED.timezone)
                """
            ),
            {
                "id": uuid.uuid4(),
                "code": code,
                "name": name,
                "country_code": country_code,
                "currency_code": currency_code,
                "region": region,
                "default_locale": locale,
                "timezone": tz,
            },
        )

    # Seed primary permitted open-data source
    conn.execute(
        sa.text(
            """
            INSERT INTO research_sources (
                id, source_key, name, source_type, base_url,
                supported_countries, supported_methods, requires_proxy, is_active,
                permissions_notes, config_metadata
            )
            VALUES (
                :id,
                'open_food_facts',
                'Open Food Facts & Open Prices API',
                'api',
                'https://world.openfoodfacts.org',
                '["IN", "US", "GB", "DE"]',
                '["api"]',
                false,
                true,
                'Public ODbL open-data REST APIs (world.openfoodfacts.org + prices.openfoodfacts.org). Requires descriptive User-Agent header and polite rate limiting.',
                '{"prices_base_url": "https://prices.openfoodfacts.org", "license": "ODbL"}'
            )
            ON CONFLICT (source_key) DO NOTHING
            """
        ),
        {"id": uuid.uuid4()},
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_price_observations_source_id"), table_name="price_observations")
    op.drop_index(op.f("ix_price_observations_product_id"), table_name="price_observations")
    op.drop_index(op.f("ix_price_observations_organization_id"), table_name="price_observations")
    op.drop_index(op.f("ix_price_observations_market_id"), table_name="price_observations")
    op.drop_index(op.f("ix_price_observations_job_id"), table_name="price_observations")
    op.drop_index("ix_price_obs_product_observed", table_name="price_observations")
    op.drop_index("ix_price_obs_org_market_observed", table_name="price_observations")
    op.drop_table("price_observations")

    op.drop_index(op.f("ix_collection_errors_organization_id"), table_name="collection_errors")
    op.drop_index(op.f("ix_collection_errors_job_id"), table_name="collection_errors")
    op.drop_table("collection_errors")

    op.drop_index(
        op.f("ix_raw_evidence_metadata_source_id"), table_name="raw_evidence_metadata"
    )
    op.drop_index(
        op.f("ix_raw_evidence_metadata_organization_id"), table_name="raw_evidence_metadata"
    )
    op.drop_index(op.f("ix_raw_evidence_metadata_job_id"), table_name="raw_evidence_metadata")
    op.drop_index("ix_raw_evidence_job_captured", table_name="raw_evidence_metadata")
    op.drop_table("raw_evidence_metadata")

    op.drop_index(op.f("ix_collection_jobs_source_id"), table_name="collection_jobs")
    op.drop_index(op.f("ix_collection_jobs_project_id"), table_name="collection_jobs")
    op.drop_index(op.f("ix_collection_jobs_organization_id"), table_name="collection_jobs")
    op.drop_index("ix_collection_jobs_org_status", table_name="collection_jobs")
    op.drop_index(op.f("ix_collection_jobs_market_id"), table_name="collection_jobs")
    op.drop_index(op.f("ix_collection_jobs_created_by_id"), table_name="collection_jobs")
    op.drop_table("collection_jobs")

    op.drop_index(op.f("ix_product_variants_product_id"), table_name="product_variants")
    op.drop_table("product_variants")

    op.drop_index(op.f("ix_products_source_id"), table_name="products")
    op.drop_index(op.f("ix_products_project_id"), table_name="products")
    op.drop_index(op.f("ix_products_organization_id"), table_name="products")
    op.drop_index("ix_products_org_market", table_name="products")
    op.drop_index(op.f("ix_products_market_id"), table_name="products")
    op.drop_index("ix_products_gtin", table_name="products")
    op.drop_index(op.f("ix_products_competitor_id"), table_name="products")
    op.drop_table("products")

    op.drop_index(op.f("ix_competitors_organization_id"), table_name="competitors")
    op.drop_index(op.f("ix_competitors_market_id"), table_name="competitors")
    op.drop_table("competitors")

    op.drop_index(op.f("ix_research_sources_source_key"), table_name="research_sources")
    op.drop_table("research_sources")

    op.drop_column("markets", "timezone")
    op.drop_column("markets", "default_locale")
