"""ORM model for persisted Frankfurter v2 and configured reference exchange-rate observations."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON,
    Date,
    DateTime,
    Index,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class ExchangeRateObservation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Durable historical and latest reference exchange-rate observation with full FX provenance."""

    __tablename__ = "exchange_rate_observations"
    __table_args__ = (
        UniqueConstraint(
            "base_currency",
            "quote_currency",
            "observation_date",
            "provider_key",
            "rate_type",
            name="uq_fx_obs_pair_date_provider_type",
        ),
        Index(
            "ix_fx_obs_pair_date",
            "base_currency",
            "quote_currency",
            "observation_date",
        ),
        Index("ix_fx_obs_retrieved", "retrieved_at"),
    )

    base_currency: Mapped[str] = mapped_column(String(12), nullable=False)
    quote_currency: Mapped[str] = mapped_column(String(12), nullable=False)
    rate: Mapped[Decimal] = mapped_column(Numeric(24, 10), nullable=False)
    observation_date: Mapped[date] = mapped_column(Date, nullable=False)
    provider_key: Mapped[str] = mapped_column(String(64), default="blended", nullable=False)
    rate_type: Mapped[str] = mapped_column(String(32), default="blended", nullable=False)
    fx_source: Mapped[str] = mapped_column(String(160), nullable=False)
    api_version: Mapped[str] = mapped_column(String(16), default="v2", nullable=False)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    provider_attribution: Mapped[list[dict[str, Any]] | None] = mapped_column(
        JSON,
        nullable=True,
    )
    freshness_status: Mapped[str] = mapped_column(String(32), default="fresh", nullable=False)
