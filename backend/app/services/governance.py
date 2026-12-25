"""Enterprise governance service: security policies, role management, AI keys & audit logs."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.connectors.security import SecretVault
from app.core.config import Settings
from app.core.exceptions import AuthorizationError, ConflictError, NotFoundError
from app.models.enterprise import EnterpriseAuditEvent, OrganizationSecurityPolicy
from app.models.membership import OrganizationMembership, OrganizationRole
from app.models.organization import Organization
from app.models.user import User
from app.schemas.enterprise import (
    EnterpriseAuditEventRead,
    EnterpriseAuditPage,
    MemberRoleUpdate,
    SecurityPolicyRead,
    SecurityPolicyUpdate,
)
from app.services.sessions import record_audit_event


def _to_policy_read(org_id: UUID, policy: OrganizationSecurityPolicy | None) -> SecurityPolicyRead:
    if policy is None:
        return SecurityPolicyRead(
            organization_id=org_id,
            enforce_sso=False,
            allow_password_fallback=True,
            require_mfa_claim=False,
            session_ttl_minutes=60,
            refresh_ttl_days=14,
            max_concurrent_sessions=10,
            require_approval_for_high_cost=True,
            require_separation_of_duties=False,
            allowed_ai_providers=["gemini", "openai"],
            org_ai_provider=None,
            has_org_ai_key=False,
            org_ai_key_hint=None,
            updated_at=None,
        )
    return SecurityPolicyRead(
        organization_id=org_id,
        enforce_sso=policy.enforce_sso,
        allow_password_fallback=policy.allow_password_fallback,
        require_mfa_claim=policy.require_mfa_claim,
        session_ttl_minutes=policy.session_ttl_minutes,
        refresh_ttl_days=policy.refresh_ttl_days,
        max_concurrent_sessions=policy.max_concurrent_sessions,
        require_approval_for_high_cost=policy.require_approval_for_high_cost,
        require_separation_of_duties=policy.require_separation_of_duties,
        allowed_ai_providers=list(policy.allowed_ai_providers or ["gemini", "openai"]),
        org_ai_provider=policy.org_ai_provider,
        has_org_ai_key=bool(policy.org_encrypted_ai_keys),
        org_ai_key_hint=policy.org_ai_key_hint,
        updated_at=policy.updated_at,
    )


class EnterpriseGovernanceService:
    """Enforces org-level governance policies, RBAC role updates & immutable audit trails."""

    def __init__(self, session: AsyncSession, *, settings: Settings) -> None:
        self.session = session
        self.settings = settings
        self.vault = SecretVault(settings)

    async def _require_membership(
        self, user: User, org_id: UUID, *, require_admin: bool = False
    ) -> OrganizationMembership:
        org = (
            await self.session.execute(select(Organization).where(Organization.id == org_id))
        ).scalar_one_or_none()
        if org is None:
            raise NotFoundError("Organization not found")
        mem = (
            await self.session.execute(
                select(OrganizationMembership).where(
                    OrganizationMembership.organization_id == org_id,
                    OrganizationMembership.user_id == user.id,
                )
            )
        ).scalar_one_or_none()
        if mem is None:
            raise AuthorizationError("Not a member of this organization")
        if require_admin and mem.role not in (
            OrganizationRole.OWNER.value,
            OrganizationRole.ADMIN.value,
        ):
            raise AuthorizationError("Admin or owner role required for enterprise governance")
        return mem

    async def get_security_policy(self, user: User, org_id: UUID) -> SecurityPolicyRead:
        await self._require_membership(user, org_id, require_admin=False)
        policy = (
            await self.session.execute(
                select(OrganizationSecurityPolicy).where(
                    OrganizationSecurityPolicy.organization_id == org_id
                )
            )
        ).scalar_one_or_none()
        return _to_policy_read(org_id, policy)

    async def update_security_policy(
        self,
        user: User,
        org_id: UUID,
        payload: SecurityPolicyUpdate,
        *,
        ip_address: str | None = None,
    ) -> SecurityPolicyRead:
        await self._require_membership(user, org_id, require_admin=True)
        policy = (
            await self.session.execute(
                select(OrganizationSecurityPolicy).where(
                    OrganizationSecurityPolicy.organization_id == org_id
                )
            )
        ).scalar_one_or_none()

        before = {
            "enforce_sso": policy.enforce_sso if policy else False,
            "allow_password_fallback": policy.allow_password_fallback if policy else True,
            "session_ttl_minutes": policy.session_ttl_minutes if policy else 60,
            "require_separation_of_duties": policy.require_separation_of_duties
            if policy
            else False,
        }
        if policy is None:
            policy = OrganizationSecurityPolicy(organization_id=org_id)
            self.session.add(policy)

        policy.enforce_sso = payload.enforce_sso
        policy.allow_password_fallback = payload.allow_password_fallback
        policy.require_mfa_claim = payload.require_mfa_claim
        policy.session_ttl_minutes = payload.session_ttl_minutes
        policy.refresh_ttl_days = payload.refresh_ttl_days
        policy.max_concurrent_sessions = payload.max_concurrent_sessions
        policy.require_approval_for_high_cost = payload.require_approval_for_high_cost
        policy.require_separation_of_duties = payload.require_separation_of_duties
        policy.allowed_ai_providers = list(payload.allowed_ai_providers)
        policy.org_ai_provider = payload.org_ai_provider
        policy.updated_by_id = user.id

        if payload.org_ai_api_key:
            secret_map = {"api_key": payload.org_ai_api_key.strip()}
            policy.org_encrypted_ai_keys = self.vault.encrypt_credentials(secret_map)
            policy.org_ai_key_hint = SecretVault.build_hint(secret_map)

        await record_audit_event(
            self.session,
            organization_id=org_id,
            actor_user_id=user.id,
            event_type="policy_updated",
            target_type="organization_security_policy",
            target_id=str(org_id),
            outcome="success",
            details={
                "before": before,
                "after": {
                    "enforce_sso": policy.enforce_sso,
                    "allow_password_fallback": policy.allow_password_fallback,
                    "session_ttl_minutes": policy.session_ttl_minutes,
                    "require_separation_of_duties": policy.require_separation_of_duties,
                    "allowed_ai_providers": policy.allowed_ai_providers,
                },
            },
            ip_address=ip_address,
        )
        await self.session.commit()
        await self.session.refresh(policy)
        return _to_policy_read(org_id, policy)

    async def update_member_role(
        self,
        user: User,
        org_id: UUID,
        member_id: UUID,
        payload: MemberRoleUpdate,
        *,
        ip_address: str | None = None,
    ) -> dict[str, str]:
        actor_mem = await self._require_membership(user, org_id, require_admin=True)
        target = (
            await self.session.execute(
                select(OrganizationMembership).where(
                    OrganizationMembership.id == member_id,
                    OrganizationMembership.organization_id == org_id,
                )
            )
        ).scalar_one_or_none()
        if target is None:
            raise NotFoundError("Organization membership not found")

        if (
            payload.role == OrganizationRole.OWNER.value
            or target.role == OrganizationRole.OWNER.value
        ) and actor_mem.role != OrganizationRole.OWNER.value:
            raise AuthorizationError("Only an organization owner may assign or change owner roles")

        if (
            target.role == OrganizationRole.OWNER.value
            and payload.role != OrganizationRole.OWNER.value
        ):
            owner_count = int(
                (
                    await self.session.execute(
                        select(func.count(OrganizationMembership.id)).where(
                            OrganizationMembership.organization_id == org_id,
                            OrganizationMembership.role == OrganizationRole.OWNER.value,
                        )
                    )
                ).scalar_one()
            )
            if owner_count <= 1:
                raise ConflictError("Cannot demote the last owner of an organization")

        prev_role = target.role
        target.role = payload.role
        await record_audit_event(
            self.session,
            organization_id=org_id,
            actor_user_id=user.id,
            event_type="role_updated",
            target_type="organization_membership",
            target_id=str(target.id),
            outcome="success",
            details={
                "target_user_id": str(target.user_id),
                "previous_role": prev_role,
                "new_role": payload.role,
            },
            ip_address=ip_address,
        )
        await self.session.commit()
        return {"membership_id": str(target.id), "role": target.role, "previous_role": prev_role}

    async def list_audit_events(
        self,
        user: User,
        org_id: UUID,
        *,
        event_type: str | None = None,
        outcome: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> EnterpriseAuditPage:
        await self._require_membership(user, org_id, require_admin=True)
        filters = [EnterpriseAuditEvent.organization_id == org_id]
        if event_type:
            filters.append(EnterpriseAuditEvent.event_type == event_type)
        if outcome:
            filters.append(EnterpriseAuditEvent.outcome == outcome)

        total = int(
            (
                await self.session.execute(
                    select(func.count(EnterpriseAuditEvent.id)).where(*filters)
                )
            ).scalar_one()
        )
        rows = list(
            (
                await self.session.execute(
                    select(EnterpriseAuditEvent)
                    .where(*filters)
                    .order_by(desc(EnterpriseAuditEvent.created_at))
                    .limit(max(1, min(100, limit)))
                    .offset(max(0, offset))
                )
            )
            .scalars()
            .all()
        )
        return EnterpriseAuditPage(
            items=[
                EnterpriseAuditEventRead(
                    id=r.id,
                    organization_id=r.organization_id,
                    actor_user_id=r.actor_user_id,
                    event_type=r.event_type,
                    target_type=r.target_type,
                    target_id=r.target_id,
                    outcome=r.outcome,
                    details_json=dict(r.details_json or {}),
                    request_id=r.request_id,
                    created_at=r.created_at,
                )
                for r in rows
            ],
            total=total,
            limit=limit,
            offset=offset,
        )
