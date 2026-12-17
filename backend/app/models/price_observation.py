"""Append-only historical price observation ORM model."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Index, Numeric, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.market import Market
    from app.models.product import Product, ProductVariant


class PriceObservation(UUIDPrimaryKeyMixin, Base):
    """Immutable historical price observation preserving original currency and timestamp."""

    __tablename__ = "price_observations"
    __table_args__ = (
        Index("ix_price_obs_product_observed", "product_id", "observed_at"),
        Index("ix_price_obs_org_market_observed", "organization_id", "market_id", "observed_at"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("products.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    variant_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("product_variants.id", ondelete="SET NULL"),
        nullable=True,
    )
    market_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("markets.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    source_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("research_sources.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("collection_jobs.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    evidence_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("raw_evidence_metadata.id", ondelete="SET NULL"),
        nullable=True,
    )

    price_amount: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    original_price_amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 4), nullable=True)
    currency_code: Mapped[str] = mapped_column(String(8), nullable=False)

    normalized_currency_code: Mapped[str | None] = mapped_column(String(8), nullable=True)
    normalized_price_amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 4), nullable=True)
    exchange_rate_used: Mapped[Decimal | None] = mapped_column(Numeric(18, 8), nullable=True)
    exchange_rate_timestamp: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    exchange_rate_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    fx_source: Mapped[str | None] = mapped_column(String(160), nullable=True)
    fx_rate_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    fx_provider_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    exchange_rate_observation_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "exchange_rate_observations.id",
            name="fk_price_obs_fx_obs_id",
            ondelete="SET NULL",
        ),
        index=True,
        nullable=True,
    )
    conversion_status: Mapped[str] = mapped_column(String(32), default="native", nullable=False)

    is_discounted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    tax_included: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    shipping_info: Mapped[str | None] = mapped_column(String(255), nullable=True)
    availability: Mapped[str | None] = mapped_column(String(64), nullable=True)
    data_quality_status: Mapped[str] = mapped_column(String(32), default="valid", nullable=False)

    source_url: Mapped[str] = mapped_column(String(1000), nullable=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    product: Mapped[Product] = relationship(back_populates="price_observations")
    variant: Mapped[ProductVariant | None] = relationship(back_populates="price_observations")
    market: Mapped[Market | None] = relationship(back_populates="price_observations")
