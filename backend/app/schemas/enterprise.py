"""Pydantic v2 schemas for Phase 12 Enterprise SSO, sessions, governance policies & audit logs."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


class SSOConfigUpdate(BaseModel):
    provider_type: Literal["oidc", "oauth2", "saml"] = "oidc"
    provider_preset: Literal["entra_id", "google_workspace", "okta", "custom"] = "custom"
    display_name: str = Field(min_length=2, max_length=120)
    issuer_url: str | None = Field(default=None, max_length=500)
    discovery_url: str | None = Field(default=None, max_length=500)
    authorization_endpoint: str | None = Field(default=None, max_length=500)
    token_endpoint: str | None = Field(default=None, max_length=500)
    jwks_uri: str | None = Field(default=None, max_length=500)
    userinfo_endpoint: str | None = Field(default=None, max_length=500)
    client_id: str | None = Field(default=None, max_length=255)
    client_secret: str | None = Field(default=None, max_length=1024)
    scopes: str = Field(default="openid email profile", max_length=255)
    saml_entity_id: str | None = Field(default=None, max_length=500)
    saml_sso_url: str | None = Field(default=None, max_length=500)
    saml_idp_certificate_pem: str | None = Field(default=None, max_length=8000)
    saml_sp_entity_id: str | None = Field(default=None, max_length=500)
    allowed_domains: list[str] = Field(default_factory=list)
    auto_provision_users: bool = True
    default_role: Literal["viewer", "member", "admin"] = "member"
    is_enabled: bool = False
    is_enforced: bool = False

    @field_validator("allowed_domains")
    @classmethod
    def normalize_domains(cls, values: list[str]) -> list[str]:
        cleaned: list[str] = []
        for raw in values:
            d = raw.strip().lower().lstrip("@")
            if d and "." in d and " " not in d and d not in cleaned:
                cleaned.append(d)
        return cleaned


class SSOConfigRead(BaseModel):
    id: UUID
    organization_id: UUID
    provider_type: str
    provider_preset: str
    display_name: str
    issuer_url: str | None = None
    discovery_url: str | None = None
    authorization_endpoint: str | None = None
    token_endpoint: str | None = None
    jwks_uri: str | None = None
    userinfo_endpoint: str | None = None
    client_id: str | None = None
    has_client_secret: bool = False
    secret_hint: str | None = None
    scopes: str
    saml_entity_id: str | None = None
    saml_sso_url: str | None = None
    has_saml_certificate: bool = False
    saml_sp_entity_id: str | None = None
    allowed_domains: list[str]
    auto_provision_users: bool
    default_role: str
    is_enabled: bool
    is_enforced: bool
    last_discovery_at: datetime | None = None
    last_error: str | None = None
    updated_at: datetime


class SSOProviderLookupResponse(BaseModel):
    sso_available: bool
    sso_enforced: bool = False
    organization_slug: str | None = None
    organization_name: str | None = None
    provider_type: str | None = None
    provider_preset: str | None = None
    display_name: str | None = None


class SSOInitiateRequest(BaseModel):
    redirect_after_login: str = "/"


class SSOInitiateResponse(BaseModel):
    authorization_url: str
    state: str
    provider_type: str
    pkce_enabled: bool


class AuthSessionRead(BaseModel):
    id: UUID
    token_family_id: UUID
    auth_method: str
    user_agent: str | None = None
    created_at: datetime
    last_rotated_at: datetime | None = None
    expires_at: datetime
    is_current: bool = False


class RefreshRequest(BaseModel):
    refresh_token: str | None = None


class SecurityPolicyUpdate(BaseModel):
    enforce_sso: bool = False
    allow_password_fallback: bool = True
    require_mfa_claim: bool = False
    session_ttl_minutes: int = Field(default=60, ge=5, le=1440)
    refresh_ttl_days: int = Field(default=14, ge=1, le=90)
    max_concurrent_sessions: int = Field(default=10, ge=1, le=50)
    require_approval_for_high_cost: bool = True
    require_separation_of_duties: bool = False
    allowed_ai_providers: list[Literal["gemini", "openai"]] = Field(
        default_factory=lambda: ["gemini", "openai"]
    )
    org_ai_provider: Literal["gemini", "openai"] | None = None
    org_ai_api_key: str | None = Field(default=None, max_length=512)


class SecurityPolicyRead(BaseModel):
    organization_id: UUID
    enforce_sso: bool
    allow_password_fallback: bool
    require_mfa_claim: bool
    session_ttl_minutes: int
    refresh_ttl_days: int
    max_concurrent_sessions: int
    require_approval_for_high_cost: bool
    require_separation_of_duties: bool
    allowed_ai_providers: list[str]
    org_ai_provider: str | None = None
    has_org_ai_key: bool = False
    org_ai_key_hint: str | None = None
    updated_at: datetime | None = None


class MemberRoleUpdate(BaseModel):
    role: Literal["owner", "admin", "member", "viewer"]


class EnterpriseAuditEventRead(BaseModel):
    id: UUID
    organization_id: UUID | None = None
    actor_user_id: UUID | None = None
    event_type: str
    target_type: str | None = None
    target_id: str | None = None
    outcome: str
    details_json: dict[str, Any]
    request_id: str | None = None
    created_at: datetime


class EnterpriseAuditPage(BaseModel):
    items: list[EnterpriseAuditEventRead]
    total: int
    limit: int
    offset: int
