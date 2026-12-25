"""Add Phase 12 enterprise SSO, rotating auth sessions, security policies & audit events.

Revision ID: 20261219_0014
Revises: 20261219_0013
Create Date: 2026-12-19 01:05:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261219_0014"
down_revision: str | Sequence[str] | None = "20261219_0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create additive Phase 12 enterprise tables without modifying Phase 1-11 data."""
    op.create_table(
        "organization_sso_configs",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "organization_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column("provider_type", sa.String(24), nullable=False, server_default="oidc"),
        sa.Column("provider_preset", sa.String(48), nullable=False, server_default="custom"),
        sa.Column("display_name", sa.String(120), nullable=False),
        sa.Column("issuer_url", sa.String(500), nullable=True),
        sa.Column("discovery_url", sa.String(500), nullable=True),
        sa.Column("authorization_endpoint", sa.String(500), nullable=True),
        sa.Column("token_endpoint", sa.String(500), nullable=True),
        sa.Column("jwks_uri", sa.String(500), nullable=True),
        sa.Column("userinfo_endpoint", sa.String(500), nullable=True),
        sa.Column("client_id", sa.String(255), nullable=True),
        sa.Column("encrypted_client_secret", sa.Text(), nullable=True),
        sa.Column("secret_hint", sa.String(180), nullable=True),
        sa.Column("scopes", sa.String(255), nullable=False, server_default="openid email profile"),
        sa.Column("saml_entity_id", sa.String(500), nullable=True),
        sa.Column("saml_sso_url", sa.String(500), nullable=True),
        sa.Column("saml_idp_certificate_pem", sa.Text(), nullable=True),
        sa.Column("saml_sp_entity_id", sa.String(500), nullable=True),
        sa.Column("allowed_domains", sa.JSON(), nullable=False),
        sa.Column("auto_provision_users", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("default_role", sa.String(32), nullable=False, server_default="member"),
        sa.Column("is_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_enforced", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("last_discovery_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.String(500), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index(
        "ix_organization_sso_configs_organization_id",
        "organization_sso_configs",
        ["organization_id"],
    )

    op.create_table(
        "user_external_identities",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "user_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "organization_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("provider_type", sa.String(24), nullable=False),
        sa.Column("issuer", sa.String(500), nullable=False),
        sa.Column("subject", sa.String(255), nullable=False),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("issuer", "subject", name="uq_ext_identity_issuer_subject"),
        sa.UniqueConstraint(
            "organization_id", "user_id", "issuer", name="uq_ext_identity_org_user_issuer"
        ),
    )
    op.create_index("ix_user_external_identities_user_id", "user_external_identities", ["user_id"])
    op.create_index(
        "ix_user_external_identities_organization_id",
        "user_external_identities",
        ["organization_id"],
    )

    op.create_table(
        "auth_sessions",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "user_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("token_family_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("refresh_token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("access_jti", sa.String(64), nullable=True),
        sa.Column("auth_method", sa.String(32), nullable=False, server_default="password"),
        sa.Column("ip_hash", sa.String(32), nullable=True),
        sa.Column("user_agent", sa.String(255), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_rotated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoke_reason", sa.String(120), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_auth_sessions_user_id", "auth_sessions", ["user_id"])
    op.create_index("ix_auth_sessions_user_active", "auth_sessions", ["user_id", "revoked_at"])
    op.create_index("ix_auth_sessions_family", "auth_sessions", ["token_family_id"])
    op.create_index("ix_auth_sessions_access_jti", "auth_sessions", ["access_jti"])

    op.create_table(
        "organization_security_policies",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "organization_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column("enforce_sso", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column(
            "allow_password_fallback", sa.Boolean(), nullable=False, server_default=sa.true()
        ),
        sa.Column("require_mfa_claim", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("session_ttl_minutes", sa.Integer(), nullable=False, server_default="60"),
        sa.Column("refresh_ttl_days", sa.Integer(), nullable=False, server_default="14"),
        sa.Column("max_concurrent_sessions", sa.Integer(), nullable=False, server_default="10"),
        sa.Column(
            "require_approval_for_high_cost", sa.Boolean(), nullable=False, server_default=sa.true()
        ),
        sa.Column(
            "require_separation_of_duties", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
        sa.Column("allowed_ai_providers", sa.JSON(), nullable=False),
        sa.Column("org_ai_provider", sa.String(32), nullable=True),
        sa.Column("org_encrypted_ai_keys", sa.Text(), nullable=True),
        sa.Column("org_ai_key_hint", sa.String(180), nullable=True),
        sa.Column(
            "updated_by_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index(
        "ix_organization_security_policies_organization_id",
        "organization_security_policies",
        ["organization_id"],
    )

    op.create_table(
        "enterprise_audit_events",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "organization_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column(
            "actor_user_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("event_type", sa.String(64), nullable=False),
        sa.Column("target_type", sa.String(64), nullable=True),
        sa.Column("target_id", sa.String(120), nullable=True),
        sa.Column("outcome", sa.String(24), nullable=False, server_default="success"),
        sa.Column("details_json", sa.JSON(), nullable=False),
        sa.Column("request_id", sa.String(64), nullable=True),
        sa.Column("ip_hash", sa.String(32), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index(
        "ix_enterprise_audit_org_created",
        "enterprise_audit_events",
        ["organization_id", "created_at"],
    )
    op.create_index("ix_enterprise_audit_event_type", "enterprise_audit_events", ["event_type"])
    op.create_index(
        "ix_enterprise_audit_events_actor_user_id",
        "enterprise_audit_events",
        ["actor_user_id"],
    )


def downgrade() -> None:
    """Drop Phase 12 enterprise tables cleanly on rollback to 20261219_0013."""
    op.drop_table("enterprise_audit_events")
    op.drop_table("organization_security_policies")
    op.drop_table("auth_sessions")
    op.drop_table("user_external_identities")
    op.drop_table("organization_sso_configs")
