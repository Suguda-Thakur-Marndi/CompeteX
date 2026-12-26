"""ORM models for Five Core API unified competitor intelligence jobs and source evidence."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

JSONBType = JSON().with_variant(JSONB(), "postgresql")


class ExternalResearchJobStatus(StrEnum):
    """Lifecycle states for unified 5-API competitor intelligence jobs."""

    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    PARTIAL_SUCCESS = "partial_success"
    CANCELLED = "cancelled"
    FAILED = "failed"


class ExternalResearchJob(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Organization-scoped competitor intelligence run orchestrating all 5 external APIs."""

    __tablename__ = "external_research_jobs"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "idempotency_key",
            name="uq_ext_research_job_org_idemp",
        ),
        Index("ix_ext_research_job_org_status", "organization_id", "status"),
        Index("ix_ext_research_job_org_created", "organization_id", "created_at"),
        CheckConstraint(
            "status IN ('queued', 'running', 'completed', 'partial_success', "
            "'cancelled', 'failed')",
            name="ext_research_job_status_valid",
        ),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)

    company_name: Mapped[str] = mapped_column(String(200), nullable=False)
    industry: Mapped[str] = mapped_column(String(160), nullable=False)
    objective: Mapped[str] = mapped_column(Text, nullable=False)
    competitor_names_json: Mapped[list[str]] = mapped_column(
        JSONBType, default=list, server_default=text("'[]'::jsonb"), nullable=False
    )
    competitor_urls_json: Mapped[list[str]] = mapped_column(
        JSONBType, default=list, server_default=text("'[]'::jsonb"), nullable=False
    )
    options_json: Mapped[dict[str, Any]] = mapped_column(
        JSONBType, default=dict, server_default=text("'{}'::jsonb"), nullable=False
    )

    status: Mapped[str] = mapped_column(
        String(32),
        default=ExternalResearchJobStatus.QUEUED.value,
        server_default=text("'queued'"),
        nullable=False,
    )
    current_stage: Mapped[str] = mapped_column(
        String(64), default="queued", server_default=text("'queued'"), nullable=False
    )
    progress_pct: Mapped[int] = mapped_column(
        Integer, default=0, server_default=text("0"), nullable=False
    )
    attempt_count: Mapped[int] = mapped_column(
        Integer, default=0, server_default=text("0"), nullable=False
    )

    provider_status_json: Mapped[dict[str, Any]] = mapped_column(
        JSONBType, default=dict, server_default=text("'{}'::jsonb"), nullable=False
    )
    missing_providers_json: Mapped[list[str]] = mapped_column(
        JSONBType, default=list, server_default=text("'[]'::jsonb"), nullable=False
    )
    warnings_json: Mapped[list[str]] = mapped_column(
        JSONBType, default=list, server_default=text("'[]'::jsonb"), nullable=False
    )
    analysis_json: Mapped[dict[str, Any]] = mapped_column(
        JSONBType, default=dict, server_default=text("'{}'::jsonb"), nullable=False
    )
    error_summary: Mapped[str | None] = mapped_column(Text, nullable=True)

    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    sources: Mapped[list[ExternalResearchSource]] = relationship(
        back_populates="job",
        cascade="all, delete-orphan",
        order_by="ExternalResearchSource.collected_at.asc()",
    )


class ExternalResearchSource(UUIDPrimaryKeyMixin, Base):
    """Deduplicated, source-attributed evidence collected by external intelligence APIs."""

    __tablename__ = "external_research_sources"
    __table_args__ = (
        UniqueConstraint(
            "job_id",
            "canonical_url_hash",
            "provider_name",
            "source_type",
            name="uq_ext_research_src_dedup",
        ),
        Index("ix_ext_research_src_org_provider", "organization_id", "provider_name"),
        Index("ix_ext_research_src_org_query", "organization_id", "search_query"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    job_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("external_research_jobs.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    provider_name: Mapped[str] = mapped_column(String(32), nullable=False)
    source_type: Mapped[str] = mapped_column(String(48), nullable=False)
    url: Mapped[str] = mapped_column(String(1000), nullable=False)
    canonical_url_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    source_domain: Mapped[str | None] = mapped_column(String(255), nullable=True)
    source_publisher: Mapped[str | None] = mapped_column(String(255), nullable=True)
    competitor_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    search_query: Mapped[str | None] = mapped_column(String(300), nullable=True)
    rank_position: Mapped[int | None] = mapped_column(Integer, nullable=True)
    snippet: Mapped[str | None] = mapped_column(Text, nullable=True)
    normalized_content: Mapped[str | None] = mapped_column(Text, nullable=True)
    content_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    verification_status: Mapped[str] = mapped_column(
        String(32),
        default="collected_unverified",
        server_default=text("'collected_unverified'"),
        nullable=False,
    )
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    collected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        JSONBType, default=dict, server_default=text("'{}'::jsonb"), nullable=False
    )

    job: Mapped[ExternalResearchJob] = relationship(back_populates="sources")
