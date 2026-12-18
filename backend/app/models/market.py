"""Global e-commerce market ORM model."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import JSON, Boolean, String, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.collection_job import CollectionJob
    from app.models.competitor import Competitor
    from app.models.price_observation import PriceObservation
    from app.models.product import Product
    from app.models.research_project import ResearchProject


class Market(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Target geographic/regional e-commerce market definition."""

    __tablename__ = "markets"

    code: Mapped[str] = mapped_column(String(16), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    country_code: Mapped[str] = mapped_column(String(8), nullable=False)
    currency_code: Mapped[str] = mapped_column(String(8), nullable=False)
    region: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    marketplace_domain: Mapped[str | None] = mapped_column(String(255), nullable=True)
    default_locale: Mapped[str | None] = mapped_column(String(16), nullable=True)
    timezone: Mapped[str | None] = mapped_column(String(64), nullable=True)
    supported_languages: Mapped[list[str]] = mapped_column(
        JSON,
        default=lambda: ["en"],
        server_default=text("'[\"en\"]'"),
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
    )

    research_projects: Mapped[list[ResearchProject]] = relationship(back_populates="market")
    competitors: Mapped[list[Competitor]] = relationship(back_populates="market")
    products: Mapped[list[Product]] = relationship(back_populates="market")
    collection_jobs: Mapped[list[CollectionJob]] = relationship(back_populates="market")
    price_observations: Mapped[list[PriceObservation]] = relationship(back_populates="market")
