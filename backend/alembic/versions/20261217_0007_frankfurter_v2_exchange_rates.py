"""Frankfurter v2 exchange rate observations and FX provenance schema migration.

Revision ID: 20261217_0007
Revises: 20261215_0006
Create Date: 2026-12-17 11:45:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261217_0007"
down_revision: str | Sequence[str] | None = "20261215_0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "exchange_rate_observations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("base_currency", sa.String(length=12), nullable=False),
        sa.Column("quote_currency", sa.String(length=12), nullable=False),
        sa.Column("rate", sa.Numeric(precision=24, scale=10), nullable=False),
        sa.Column("observation_date", sa.Date(), nullable=False),
        sa.Column("provider_key", sa.String(length=64), nullable=False),
        sa.Column("rate_type", sa.String(length=32), nullable=False),
        sa.Column("fx_source", sa.String(length=160), nullable=False),
        sa.Column("api_version", sa.String(length=16), nullable=False),
        sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("provider_attribution", sa.JSON(), nullable=True),
        sa.Column("freshness_status", sa.String(length=32), nullable=False),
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
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "base_currency",
            "quote_currency",
            "observation_date",
            "provider_key",
            "rate_type",
            name="uq_fx_obs_pair_date_provider_type",
        ),
    )
    op.create_index(
        "ix_fx_obs_pair_date",
        "exchange_rate_observations",
        ["base_currency", "quote_currency", "observation_date"],
        unique=False,
    )
    op.create_index(
        "ix_fx_obs_retrieved",
        "exchange_rate_observations",
        ["retrieved_at"],
        unique=False,
    )

    op.add_column("price_observations", sa.Column("exchange_rate_date", sa.Date(), nullable=True))
    op.add_column("price_observations", sa.Column("fx_source", sa.String(length=160), nullable=True))
    op.add_column(
        "price_observations", sa.Column("fx_rate_type", sa.String(length=32), nullable=True)
    )
    op.add_column(
        "price_observations", sa.Column("fx_provider_key", sa.String(length=64), nullable=True)
    )
    op.add_column(
        "price_observations",
        sa.Column("exchange_rate_observation_id", sa.Uuid(), nullable=True),
    )
    op.create_index(
        "ix_price_observations_exchange_rate_observation_id",
        "price_observations",
        ["exchange_rate_observation_id"],
        unique=False,
    )
    op.create_foreign_key(
        "fk_price_obs_fx_obs_id",
        "price_observations",
        "exchange_rate_observations",
        ["exchange_rate_observation_id"],
        ["id"],
        ondelete="SET NULL",
    )

    op.alter_column(
        "pricing_analytics_snapshots",
        "fx_source",
        existing_type=sa.String(length=120),
        type_=sa.String(length=160),
        existing_nullable=True,
    )
    op.add_column(
        "pricing_analytics_snapshots",
        sa.Column("exchange_rate_date", sa.Date(), nullable=True),
    )
    op.add_column(
        "pricing_analytics_snapshots",
        sa.Column("fx_rate_type", sa.String(length=32), nullable=True),
    )
    op.add_column(
        "pricing_analytics_snapshots",
        sa.Column("fx_provider_key", sa.String(length=64), nullable=True),
    )

    op.alter_column(
        "detected_changes",
        "fx_source",
        existing_type=sa.String(length=120),
        type_=sa.String(length=160),
        existing_nullable=True,
    )
    op.add_column(
        "detected_changes",
        sa.Column("exchange_rate_date", sa.Date(), nullable=True),
    )
    op.add_column(
        "detected_changes",
        sa.Column("fx_rate_type", sa.String(length=32), nullable=True),
    )
    op.add_column(
        "detected_changes",
        sa.Column("fx_provider_key", sa.String(length=64), nullable=True),
    )

    op.alter_column(
        "pricing_strategy_recommendations",
        "fx_source",
        existing_type=sa.String(length=120),
        type_=sa.String(length=160),
        existing_nullable=True,
    )
    op.add_column(
        "pricing_strategy_recommendations",
        sa.Column("exchange_rate_date", sa.Date(), nullable=True),
    )
    op.add_column(
        "pricing_strategy_recommendations",
        sa.Column("fx_rate_type", sa.String(length=32), nullable=True),
    )
    op.add_column(
        "pricing_strategy_recommendations",
        sa.Column("fx_provider_key", sa.String(length=64), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("pricing_strategy_recommendations", "fx_provider_key")
    op.drop_column("pricing_strategy_recommendations", "fx_rate_type")
    op.drop_column("pricing_strategy_recommendations", "exchange_rate_date")
    op.alter_column(
        "pricing_strategy_recommendations",
        "fx_source",
        existing_type=sa.String(length=160),
        type_=sa.String(length=120),
        existing_nullable=True,
    )

    op.drop_column("detected_changes", "fx_provider_key")
    op.drop_column("detected_changes", "fx_rate_type")
    op.drop_column("detected_changes", "exchange_rate_date")
    op.alter_column(
        "detected_changes",
        "fx_source",
        existing_type=sa.String(length=160),
        type_=sa.String(length=120),
        existing_nullable=True,
    )

    op.drop_column("pricing_analytics_snapshots", "fx_provider_key")
    op.drop_column("pricing_analytics_snapshots", "fx_rate_type")
    op.drop_column("pricing_analytics_snapshots", "exchange_rate_date")
    op.alter_column(
        "pricing_analytics_snapshots",
        "fx_source",
        existing_type=sa.String(length=160),
        type_=sa.String(length=120),
        existing_nullable=True,
    )

    op.drop_constraint("fk_price_obs_fx_obs_id", "price_observations", type_="foreignkey")
    op.drop_index(
        "ix_price_observations_exchange_rate_observation_id",
        table_name="price_observations",
    )
    op.drop_column("price_observations", "exchange_rate_observation_id")
    op.drop_column("price_observations", "fx_provider_key")
    op.drop_column("price_observations", "fx_rate_type")
    op.drop_column("price_observations", "fx_source")
    op.drop_column("price_observations", "exchange_rate_date")

    op.drop_index("ix_fx_obs_retrieved", table_name="exchange_rate_observations")
    op.drop_index("ix_fx_obs_pair_date", table_name="exchange_rate_observations")
    op.drop_table("exchange_rate_observations")
