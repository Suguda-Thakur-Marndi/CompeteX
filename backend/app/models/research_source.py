"""Research data source ORM model."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import JSON, Boolean, DateTime, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.collection_job import CollectionJob
    from app.models.product import Product


class ResearchSource(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Registered and permitted data source definition."""

    __tablename__ = "research_sources"

    source_key: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    base_url: Mapped[str] = mapped_column(String(500), nullable=False)
    supported_countries: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    supported_methods: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    requires_proxy: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
    )
    permissions_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    config_metadata: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    last_collected_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    products: Mapped[list[Product]] = relationship(back_populates="source")
    collection_jobs: Mapped[list[CollectionJob]] = relationship(back_populates="source")
