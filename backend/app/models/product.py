"""Collected product and product variant ORM models."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Any

from sqlalchemy import JSON, DateTime, ForeignKey, Index, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.competitor import Competitor
    from app.models.market import Market
    from app.models.price_observation import PriceObservation
    from app.models.research_source import ResearchSource


class DataQualityStatus(StrEnum):
    """Quality classification computed during product and price validation."""

    VALID = "valid"
    PARTIAL = "partial"
    INVALID = "invalid"


class Product(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Normalized product intelligence record tied to a source and organization."""

    __tablename__ = "products"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "source_id",
            "external_id",
            name="uq_products_org_source_external_id",
        ),
        Index("ix_products_org_market", "organization_id", "market_id"),
        Index("ix_products_gtin", "gtin"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("research_projects.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    competitor_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("competitors.id", ondelete="SET NULL"),
        index=True,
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

    external_id: Mapped[str] = mapped_column(String(255), nullable=False)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    brand: Mapped[str | None] = mapped_column(String(200), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    product_url: Mapped[str] = mapped_column(String(1000), nullable=False)
    image_urls: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    category: Mapped[str | None] = mapped_column(String(255), nullable=True)
    model_number: Mapped[str | None] = mapped_column(String(120), nullable=True)
    sku: Mapped[str | None] = mapped_column(String(120), nullable=True)
    gtin: Mapped[str | None] = mapped_column(String(64), nullable=True)
    specifications: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    availability: Mapped[str | None] = mapped_column(String(64), nullable=True)
    data_quality_status: Mapped[str] = mapped_column(
        String(32),
        default=DataQualityStatus.PARTIAL.value,
        nullable=False,
    )
    source_url: Mapped[str] = mapped_column(String(1000), nullable=False)
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    raw_attributes: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)

    competitor: Mapped[Competitor | None] = relationship(back_populates="products")
    market: Mapped[Market | None] = relationship(back_populates="products")
    source: Mapped[ResearchSource] = relationship(back_populates="products")
    variants: Mapped[list[ProductVariant]] = relationship(
        back_populates="product",
        cascade="all, delete-orphan",
    )
    price_observations: Mapped[list[PriceObservation]] = relationship(
        back_populates="product",
        cascade="all, delete-orphan",
    )


class ProductVariant(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Specific SKU/size/edition variant belonging to a Product."""

    __tablename__ = "product_variants"

    product_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("products.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    sku: Mapped[str | None] = mapped_column(String(120), nullable=True)
    gtin: Mapped[str | None] = mapped_column(String(64), nullable=True)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    attributes: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    availability: Mapped[str | None] = mapped_column(String(64), nullable=True)
    variant_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)

    product: Mapped[Product] = relationship(back_populates="variants")
    price_observations: Mapped[list[PriceObservation]] = relationship(back_populates="variant")
