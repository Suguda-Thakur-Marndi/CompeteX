"""Research project ORM model and lifecycle status enumeration."""

from __future__ import annotations

import uuid
from enum import StrEnum
from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, Index, String, Text, UniqueConstraint, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.market import Market
    from app.models.organization import Organization
    from app.models.user import User


class ProjectStatus(StrEnum):
    """Supported lifecycle states for a Phase 1 research project."""

    DRAFT = "draft"
    CONFIGURED = "configured"
    ARCHIVED = "archived"


class ResearchProject(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Organization-scoped competitor research project definition."""

    __tablename__ = "research_projects"
    __table_args__ = (
        UniqueConstraint("organization_id", "slug", name="uq_research_project_org_slug"),
        Index("ix_research_projects_org_status", "organization_id", "status"),
    )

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
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    target_category: Mapped[str | None] = mapped_column(String(120), nullable=True)
    status: Mapped[str] = mapped_column(
        String(32),
        default=ProjectStatus.DRAFT.value,
        server_default=text("'draft'"),
        nullable=False,
    )

    organization: Mapped[Organization] = relationship(back_populates="research_projects")
    market: Mapped[Market | None] = relationship(back_populates="research_projects")
    created_by: Mapped[User | None] = relationship(back_populates="created_projects")
