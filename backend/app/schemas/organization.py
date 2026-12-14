"""Organization and membership schemas."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.models.membership import OrganizationRole


class OrganizationSummary(BaseModel):
    """Organization paired with the current user's membership role."""

    id: UUID
    name: str
    slug: str
    owner_id: UUID
    role: OrganizationRole
    created_at: datetime
    updated_at: datetime


class OrganizationCreate(BaseModel):
    """Payload to create a new organization."""

    name: str = Field(min_length=2, max_length=255)

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Organization name must contain at least 2 characters")
        return cleaned


class OrganizationUpdate(BaseModel):
    """Payload to update organization metadata."""

    name: str = Field(min_length=2, max_length=255)

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Organization name must contain at least 2 characters")
        return cleaned


class OrganizationRead(BaseModel):
    """Full organization response."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    slug: str
    owner_id: UUID
    created_at: datetime
    updated_at: datetime


class OrganizationMemberCreate(BaseModel):
    """Payload to add an existing user to an organization."""

    email: EmailStr
    role: OrganizationRole = OrganizationRole.MEMBER

    @field_validator("role")
    @classmethod
    def disallow_owner_assignment(cls, value: OrganizationRole) -> OrganizationRole:
        if value == OrganizationRole.OWNER:
            raise ValueError("Additional members cannot be assigned the owner role directly")
        return value


class OrganizationMemberRead(BaseModel):
    """Organization member detail including user identity and role."""

    id: UUID
    organization_id: UUID
    user_id: UUID
    email: EmailStr
    full_name: str
    role: OrganizationRole
    created_at: datetime
