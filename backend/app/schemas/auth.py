"""Authentication request and token response schemas."""

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.schemas.organization import OrganizationSummary
from app.schemas.user import UserRead


class RegisterRequest(BaseModel):
    """User registration payload."""

    email: EmailStr
    full_name: str = Field(min_length=2, max_length=255)
    password: str = Field(min_length=8, max_length=128)
    organization_name: str | None = Field(default=None, min_length=2, max_length=255)

    @field_validator("password")
    @classmethod
    def validate_password_strength(cls, value: str) -> str:
        if not value or not value.strip() or len(value) < 8:
            raise ValueError("Password must be at least 8 characters long")
        has_alpha = any(ch.isalpha() for ch in value)
        has_digit_or_sym = any(not ch.isalpha() for ch in value)
        if not (has_alpha and has_digit_or_sym):
            raise ValueError("Password must combine letters with at least one digit or symbol")
        return value

    @field_validator("full_name")
    @classmethod
    def clean_full_name(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Full name must contain at least 2 characters")
        return cleaned

    @field_validator("organization_name")
    @classmethod
    def clean_organization_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Organization name must contain at least 2 characters")
        return cleaned


class LoginRequest(BaseModel):
    """User login payload."""

    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class TokenResponse(BaseModel):
    """JWT access token response."""

    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserRead
    organizations: list[OrganizationSummary]


class CurrentUserResponse(BaseModel):
    """Authenticated user profile paired with accessible organizations."""

    user: UserRead
    organizations: list[OrganizationSummary]
