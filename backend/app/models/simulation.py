"""ORM models and domain enums for Phase 7 competitive strategy simulation & what-if planning."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    JSON,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class SimulationScenarioType(StrEnum):
    """Supported deterministic competitive strategy simulation categories."""

    PRICING_ADJUSTMENT = "pricing_adjustment"
    DISCOUNT_CAMPAIGN = "discount_campaign"
    COMPETITOR_PRICE_CHANGE = "competitor_price_change"
    PRODUCT_FEATURE_CHANGE = "product_feature_change"
    MARKET_ENTRY = "market_entry"
    POSITIONING_CHANGE = "positioning_change"
    CUSTOM_SCENARIO = "custom_scenario"


class SimulationScenarioStatus(StrEnum):
    """Lifecycle states for a saved simulation scenario."""

    DRAFT = "draft"
    ACTIVE = "active"
    ARCHIVED = "archived"


class SimulationRunStatus(StrEnum):
    """Execution states for a bounded deterministic simulation run."""

    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class AssumptionSourceType(StrEnum):
    """Provenance classification separating user inputs from verified observations."""

    USER_INPUT = "user_input"
    OBSERVED_DATA = "observed_data"
    PHASE4_ANALYTICS = "phase4_analytics"
    PHASE5_MONITORING = "phase5_monitoring"
    PHASE6_STRATEGY = "phase6_strategy"
    FX_PROVIDER = "fx_provider"


class SimulationValueStatus(StrEnum):
    """Distinguishes calculated metrics from assumption-dependent or unavailable outputs."""

    CALCULATED = "calculated"
    ASSUMPTION_BASED = "assumption_based"
    UNAVAILABLE = "unavailable"


class SimulationScenario(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """User-defined hypothetical business scenario scoped strictly to an organization."""

    __tablename__ = "simulation_scenarios"
    __table_args__ = (
        Index("ix_sim_scenarios_org_type", "organization_id", "scenario_type"),
        Index("ix_sim_scenarios_org_status", "organization_id", "status"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    scenario_type: Mapped[str] = mapped_column(String(48), index=True, nullable=False)
    market_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("markets.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    product_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("products.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    target_currency: Mapped[str | None] = mapped_column(String(8), nullable=True)
    status: Mapped[str] = mapped_column(
        String(32),
        default=SimulationScenarioStatus.DRAFT.value,
        nullable=False,
    )
    config_payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    archived_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), index=True, nullable=True
    )

    assumptions: Mapped[list[SimulationAssumption]] = relationship(
        back_populates="scenario",
        cascade="all, delete-orphan",
    )
    runs: Mapped[list[SimulationRun]] = relationship(
        back_populates="scenario",
        passive_deletes=True,
    )


class SimulationAssumption(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Explicit assumption record attributed by source, unit, and currency."""

    __tablename__ = "simulation_assumptions"
    __table_args__ = (
        UniqueConstraint("scenario_id", "assumption_key", name="uq_sim_assumptions_scenario_key"),
        Index("ix_sim_assumptions_org_scenario", "organization_id", "scenario_id"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    scenario_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("simulation_scenarios.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    assumption_key: Mapped[str] = mapped_column(String(120), nullable=False)
    assumption_value: Mapped[str] = mapped_column(Text, nullable=False)
    numeric_value: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    unit: Mapped[str | None] = mapped_column(String(32), nullable=True)
    currency: Mapped[str | None] = mapped_column(String(8), nullable=True)
    source_type: Mapped[str] = mapped_column(
        String(48),
        default=AssumptionSourceType.USER_INPUT.value,
        nullable=False,
    )
    source_reference: Mapped[str | None] = mapped_column(Text, nullable=True)

    scenario: Mapped[SimulationScenario] = relationship(back_populates="assumptions")


class SimulationRun(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Reproducible execution snapshot pinning baseline facts, assumptions, and FX provenance."""

    __tablename__ = "simulation_runs"
    __table_args__ = (
        UniqueConstraint(
            "scenario_id",
            "idempotency_key",
            name="uq_sim_runs_scenario_idempotency",
        ),
        Index("ix_sim_runs_org_created", "organization_id", "created_at"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    scenario_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("simulation_scenarios.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    baseline_snapshot: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    assumptions_snapshot: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, default=list, nullable=False
    )
    fx_provenance: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    evidence_metadata: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    confidence_score: Mapped[Decimal | None] = mapped_column(Numeric(4, 3), nullable=True)
    confidence_tier: Mapped[str | None] = mapped_column(String(32), nullable=True)
    confidence_breakdown: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    warnings: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    ai_interpretation: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    calculation_version: Mapped[str] = mapped_column(
        String(32), default="sim-v1.0.0", nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(32),
        default=SimulationRunStatus.PENDING.value,
        nullable=False,
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error_details: Mapped[str | None] = mapped_column(Text, nullable=True)

    scenario: Mapped[SimulationScenario] = relationship(back_populates="runs")
    results: Mapped[list[SimulationResult]] = relationship(
        back_populates="simulation_run",
        cascade="all, delete-orphan",
    )


class SimulationResult(UUIDPrimaryKeyMixin, Base):
    """Persisted Decimal calculation row preserving methodology, rounding, and evidence."""

    __tablename__ = "simulation_results"
    __table_args__ = (Index("ix_sim_results_run_metric", "simulation_run_id", "metric_key"),)

    simulation_run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("simulation_runs.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    metric_key: Mapped[str] = mapped_column(String(120), nullable=False)
    metric_label: Mapped[str] = mapped_column(String(200), nullable=False)
    category: Mapped[str] = mapped_column(String(48), default="pricing", nullable=False)
    baseline_value: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    simulated_value: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    difference_value: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    percentage_difference: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), nullable=True)
    display_value: Mapped[str | None] = mapped_column(String(255), nullable=True)
    value_status: Mapped[str] = mapped_column(
        String(32),
        default=SimulationValueStatus.CALCULATED.value,
        nullable=False,
    )
    unit: Mapped[str | None] = mapped_column(String(32), nullable=True)
    currency: Mapped[str | None] = mapped_column(String(8), nullable=True)
    formula_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    rounding_policy: Mapped[str | None] = mapped_column(String(64), nullable=True)
    methodology: Mapped[str] = mapped_column(Text, nullable=False)
    confidence: Mapped[Decimal | None] = mapped_column(Numeric(4, 3), nullable=True)
    evidence_metadata: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    calculated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    simulation_run: Mapped[SimulationRun] = relationship(back_populates="results")


class SimulationComparison(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Side-by-side comparison across two or more comparable simulation runs."""

    __tablename__ = "simulation_comparisons"
    __table_args__ = (Index("ix_sim_comp_org_created", "organization_id", "created_at"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    target_currency: Mapped[str | None] = mapped_column(String(8), nullable=True)
    comparison_summary: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)

    items: Mapped[list[SimulationComparisonItem]] = relationship(
        back_populates="comparison",
        cascade="all, delete-orphan",
    )


class SimulationComparisonItem(UUIDPrimaryKeyMixin, Base):
    """Ordered link connecting a persisted SimulationRun to a SimulationComparison."""

    __tablename__ = "simulation_comparison_items"
    __table_args__ = (
        UniqueConstraint(
            "comparison_id",
            "simulation_run_id",
            name="uq_sim_comp_item_run",
        ),
    )

    comparison_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("simulation_comparisons.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    simulation_run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("simulation_runs.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    display_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    comparison: Mapped[SimulationComparison] = relationship(back_populates="items")
