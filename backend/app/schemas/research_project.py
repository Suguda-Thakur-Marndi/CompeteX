"""Research project schemas."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.research_project import ProjectStatus
from app.schemas.market import MarketRead


class ResearchProjectCreate(BaseModel):
    """Payload to create a new competitor research project."""

    organization_id: UUID
    market_id: UUID | None = None
    name: str = Field(min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    target_category: str | None = Field(default=None, max_length=120)
    status: ProjectStatus = ProjectStatus.DRAFT

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Project name must contain at least 2 characters")
        return cleaned

    @field_validator("description", "target_category")
    @classmethod
    def clean_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class ResearchProjectUpdate(BaseModel):
    """Payload to update an existing research project."""

    market_id: UUID | None = None
    name: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    target_category: str | None = Field(default=None, max_length=120)
    status: ProjectStatus | None = None

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Project name must contain at least 2 characters")
        return cleaned


class ResearchProjectRead(BaseModel):
    """Research project response with optional expanded market metadata."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    market_id: UUID | None
    created_by_id: UUID | None
    name: str
    slug: str
    description: str | None
    target_category: str | None
    status: ProjectStatus
    market: MarketRead | None = None
    created_at: datetime
    updated_at: datetime
