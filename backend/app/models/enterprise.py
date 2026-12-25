"""Phase 12 ORM models: Enterprise SSO, HttpOnly refresh sessions, security policy & audit log."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class OrganizationSSOConfig(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Per-organization Enterprise SSO configuration (OIDC, OAuth 2.0, SAML 2.0)."""

    __tablename__ = "organization_sso_configs"

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        unique=True,
        index=True,
        nullable=False,
    )
    provider_type: Mapped[str] = mapped_column(String(24), default="oidc", nullable=False)
    provider_preset: Mapped[str] = mapped_column(String(48), default="custom", nullable=False)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)

    issuer_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    discovery_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    authorization_endpoint: Mapped[str | None] = mapped_column(String(500), nullable=True)
    token_endpoint: Mapped[str | None] = mapped_column(String(500), nullable=True)
    jwks_uri: Mapped[str | None] = mapped_column(String(500), nullable=True)
    userinfo_endpoint: Mapped[str | None] = mapped_column(String(500), nullable=True)

    client_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    encrypted_client_secret: Mapped[str | None] = mapped_column(Text, nullable=True)
    secret_hint: Mapped[str | None] = mapped_column(String(180), nullable=True)
    scopes: Mapped[str] = mapped_column(String(255), default="openid email profile", nullable=False)

    saml_entity_id: Mapped[str | None] = mapped_column(String(500), nullable=True)
    saml_sso_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    saml_idp_certificate_pem: Mapped[str | None] = mapped_column(Text, nullable=True)
    saml_sp_entity_id: Mapped[str | None] = mapped_column(String(500), nullable=True)

    allowed_domains: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    auto_provision_users: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    default_role: Mapped[str] = mapped_column(String(32), default="member", nullable=False)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_enforced: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    last_discovery_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_error: Mapped[str | None] = mapped_column(String(500), nullable=True)


class UserExternalIdentity(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Verified link between a local user account and an external enterprise IdP subject."""

    __tablename__ = "user_external_identities"
    __table_args__ = (
        UniqueConstraint("issuer", "subject", name="uq_ext_identity_issuer_subject"),
        UniqueConstraint(
            "organization_id", "user_id", "issuer", name="uq_ext_identity_org_user_issuer"
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    provider_type: Mapped[str] = mapped_column(String(24), nullable=False)
    issuer: Mapped[str] = mapped_column(String(500), nullable=False)
    subject: Mapped[str] = mapped_column(String(255), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AuthSession(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Server-side rotating refresh-token session record (never stores plaintext tokens)."""

    __tablename__ = "auth_sessions"
    __table_args__ = (
        Index("ix_auth_sessions_user_active", "user_id", "revoked_at"),
        Index("ix_auth_sessions_family", "token_family_id"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    token_family_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), default=uuid.uuid4, nullable=False
    )
    refresh_token_hash: Mapped[str] = mapped_column(
        String(64), unique=True, index=True, nullable=False
    )
    access_jti: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    auth_method: Mapped[str] = mapped_column(String(32), default="password", nullable=False)
    ip_hash: Mapped[str | None] = mapped_column(String(32), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(255), nullable=True)

    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_rotated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoke_reason: Mapped[str | None] = mapped_column(String(120), nullable=True)


class OrganizationSecurityPolicy(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Organization-level enterprise governance, SSO enforcement, session & AI policies."""

    __tablename__ = "organization_security_policies"

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        unique=True,
        index=True,
        nullable=False,
    )
    enforce_sso: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    allow_password_fallback: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    require_mfa_claim: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    session_ttl_minutes: Mapped[int] = mapped_column(Integer, default=60, nullable=False)
    refresh_ttl_days: Mapped[int] = mapped_column(Integer, default=14, nullable=False)
    max_concurrent_sessions: Mapped[int] = mapped_column(Integer, default=10, nullable=False)

    require_approval_for_high_cost: Mapped[bool] = mapped_column(
        Boolean, default=True, nullable=False
    )
    require_separation_of_duties: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )

    allowed_ai_providers: Mapped[list[str]] = mapped_column(
        JSON, default=lambda: ["gemini", "openai"], nullable=False
    )
    org_ai_provider: Mapped[str | None] = mapped_column(String(32), nullable=True)
    org_encrypted_ai_keys: Mapped[str | None] = mapped_column(Text, nullable=True)
    org_ai_key_hint: Mapped[str | None] = mapped_column(String(180), nullable=True)

    updated_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )


class EnterpriseAuditEvent(UUIDPrimaryKeyMixin, Base):
    """Immutable administrative, SSO, session, and security policy change audit trail."""

    __tablename__ = "enterprise_audit_events"
    __table_args__ = (
        Index("ix_enterprise_audit_org_created", "organization_id", "created_at"),
        Index("ix_enterprise_audit_event_type", "event_type"),
    )

    organization_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=True,
    )
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    target_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    target_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    outcome: Mapped[str] = mapped_column(String(24), default="success", nullable=False)
    details_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    request_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ip_hash: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
