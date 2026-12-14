"""Competitor / merchant entity ORM model."""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.market import Market
    from app.models.product import Product


class Competitor(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Observed merchant, storefront, or brand attributed during collection."""

    __tablename__ = "competitors"
    __table_args__ = (UniqueConstraint("organization_id", "slug", name="uq_competitors_org_slug"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    market_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("markets.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(String(160), nullable=False)
    domain: Mapped[str | None] = mapped_column(String(255), nullable=True)
    website_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    source_key: Mapped[str | None] = mapped_column(String(64), nullable=True)

    market: Mapped[Market | None] = relationship(back_populates="competitors")
    products: Mapped[list[Product]] = relationship(back_populates="competitor")
