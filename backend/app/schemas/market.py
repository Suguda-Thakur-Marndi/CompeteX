"""Global e-commerce market schemas."""

import re
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

_MARKET_CODE_RE = re.compile(r"^[A-Z0-9_-]{2,16}$")
_ISO_CODE_RE = re.compile(r"^[A-Z]{2,3}$")


class MarketCreate(BaseModel):
    """Payload to register a target e-commerce market."""

    code: str = Field(min_length=2, max_length=16)
    name: str = Field(min_length=2, max_length=120)
    country_code: str = Field(min_length=2, max_length=8)
    currency_code: str = Field(min_length=3, max_length=8)
    region: str = Field(min_length=2, max_length=64)
    marketplace_domain: str | None = Field(default=None, max_length=255)
    is_active: bool = True

    @field_validator("code")
    @classmethod
    def validate_code(cls, value: str) -> str:
        normalized = value.strip().upper()
        if not _MARKET_CODE_RE.match(normalized):
            raise ValueError("Market code must be 2-16 uppercase alphanumeric characters")
        return normalized

    @field_validator("country_code", "currency_code")
    @classmethod
    def validate_iso_codes(cls, value: str) -> str:
        normalized = value.strip().upper()
        if not _ISO_CODE_RE.match(normalized):
            raise ValueError("Code must be a 2-3 letter uppercase ISO code")
        return normalized

    @field_validator("name", "region")
    @classmethod
    def clean_text(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Value must contain at least 2 characters")
        return cleaned

    @field_validator("marketplace_domain")
    @classmethod
    def clean_domain(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip().lower()
        return cleaned or None


class MarketUpdate(BaseModel):
    """Payload to update a market's configuration."""

    name: str | None = Field(default=None, min_length=2, max_length=120)
    marketplace_domain: str | None = Field(default=None, max_length=255)
    is_active: bool | None = None

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Market name must contain at least 2 characters")
        return cleaned


class MarketRead(BaseModel):
    """Market record returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    code: str
    name: str
    country_code: str
    currency_code: str
    region: str
    marketplace_domain: str | None
    default_locale: str | None = None
    timezone: str | None = None
    supported_languages: list[str] = Field(default_factory=lambda: ["en"])
    is_active: bool
    created_at: datetime
    updated_at: datetime
