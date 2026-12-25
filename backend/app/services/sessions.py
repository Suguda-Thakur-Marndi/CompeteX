"""HttpOnly cookie, CSRF double-submit, rotating refresh session & reuse-detection service."""

from __future__ import annotations

import hashlib
import logging
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from fastapi import Response
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import AuthenticationError
from app.core.logging import redact_sensitive_text, request_id_ctx
from app.core.security import create_access_token, decode_access_token, revoke_access_token
from app.models.enterprise import AuthSession, EnterpriseAuditEvent

logger = logging.getLogger(__name__)

ACCESS_COOKIE_NAME = "competex_access_token"
REFRESH_COOKIE_NAME = "competex_refresh_token"
CSRF_COOKIE_NAME = "competex_csrf_token"
CSRF_HEADER_NAME = "X-CSRF-Token"


def hash_refresh_token(raw_token: str) -> str:
    """Return SHA-256 hex digest of an opaque refresh token (never store raw tokens)."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def hash_ip(ip_value: str | None) -> str | None:
    if not ip_value:
        return None
    return hashlib.sha256(ip_value.encode("utf-8")).hexdigest()[:24]


def generate_refresh_token() -> str:
    return secrets.token_urlsafe(48)


def generate_csrf_token() -> str:
    return secrets.token_urlsafe(32)


def set_auth_cookies(
    response: Response,
    *,
    settings: Settings,
    access_token: str,
    refresh_token: str,
    csrf_token: str,
    access_max_age: int | None = None,
    refresh_max_age: int | None = None,
) -> None:
    """Attach HttpOnly access/refresh cookies plus readable double-submit CSRF cookie."""
    # Production strictly enforces cookie_secure=True in validate_runtime_configuration().
    secure = bool(settings.cookie_secure)
    samesite = settings.cookie_samesite
    domain = settings.cookie_domain
    acc_age = access_max_age or (settings.access_token_expire_minutes * 60)
    ref_age = refresh_max_age or (settings.refresh_token_expire_days * 86400)

    response.set_cookie(
        key=ACCESS_COOKIE_NAME,
        value=access_token,
        max_age=acc_age,
        httponly=True,
        secure=secure,
        samesite=samesite,
        path="/",
        domain=domain,
    )
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=refresh_token,
        max_age=ref_age,
        httponly=True,
        secure=secure,
        samesite=samesite,
        path="/api/v1/auth",
        domain=domain,
    )
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=csrf_token,
        max_age=ref_age,
        httponly=False,
        secure=secure,
        samesite=samesite,
        path="/",
        domain=domain,
    )


def clear_auth_cookies(response: Response, *, settings: Settings) -> None:
    """Expire all auth and CSRF cookies cleanly."""
    domain = settings.cookie_domain
    response.delete_cookie(key=ACCESS_COOKIE_NAME, path="/", domain=domain)
    response.delete_cookie(key=REFRESH_COOKIE_NAME, path="/api/v1/auth", domain=domain)
    response.delete_cookie(key=CSRF_COOKIE_NAME, path="/", domain=domain)


def _sanitize_details(details: dict[str, Any] | None) -> dict[str, Any]:
    if not details:
        return {}
    clean: dict[str, Any] = {}
    for k, v in details.items():
        if any(s in k.lower() for s in ("secret", "password", "token", "api_key", "private_key")):
            clean[k] = "***REDACTED***"
        elif isinstance(v, str):
            clean[k] = redact_sensitive_text(v)[:400]
        else:
            clean[k] = v
    return clean


async def record_audit_event(
    session: AsyncSession,
    *,
    organization_id: UUID | None,
    actor_user_id: UUID | None,
    event_type: str,
    target_type: str | None = None,
    target_id: str | None = None,
    outcome: str = "success",
    details: dict[str, Any] | None = None,
    ip_address: str | None = None,
) -> EnterpriseAuditEvent:
    """Persist an immutable, secret-scrubbed enterprise audit record."""
    event = EnterpriseAuditEvent(
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        event_type=event_type[:64],
        target_type=target_type[:64] if target_type else None,
        target_id=str(target_id)[:120] if target_id else None,
        outcome=outcome[:24],
        details_json=_sanitize_details(details),
        request_id=request_id_ctx.get()[:64],
        ip_hash=hash_ip(ip_address),
    )
    session.add(event)
    await session.flush()
    return event


class SessionService:
    """Manages server-side refresh sessions, token rotation, reuse detection & revocation."""

    def __init__(
        self,
        session: AsyncSession,
        *,
        settings: Settings,
        redis_client: Any = None,
    ) -> None:
        self.session = session
        self.settings = settings
        self.redis_client = redis_client

    async def create_session(
        self,
        *,
        user_id: UUID,
        access_token: str,
        auth_method: str = "password",
        ip_address: str | None = None,
        user_agent: str | None = None,
        token_family_id: UUID | None = None,
        max_concurrent_sessions: int | None = None,
        refresh_ttl_days: int | None = None,
    ) -> tuple[AuthSession, str, str]:
        """Persist a new hashed refresh session and enforce per-user concurrency limits."""
        payload = decode_access_token(access_token)
        access_jti = payload.get("jti")
        raw_refresh = generate_refresh_token()
        csrf_token = generate_csrf_token()
        now = datetime.now(UTC)
        ttl_days = refresh_ttl_days or self.settings.refresh_token_expire_days
        max_sessions = max_concurrent_sessions or self.settings.max_concurrent_sessions_per_user

        # Enforce concurrent session limit by revoking oldest excess active sessions
        active = list(
            (
                await self.session.execute(
                    select(AuthSession)
                    .where(
                        AuthSession.user_id == user_id,
                        AuthSession.revoked_at.is_(None),
                        AuthSession.expires_at > now,
                    )
                    .order_by(AuthSession.created_at.asc())
                )
            )
            .scalars()
            .all()
        )
        while len(active) >= max_sessions:
            oldest = active.pop(0)
            oldest.revoked_at = now
            oldest.revoke_reason = "max_concurrent_sessions_exceeded"
            if oldest.access_jti:
                await revoke_access_token(
                    jti=oldest.access_jti,
                    exp_timestamp=int(oldest.expires_at.timestamp()),
                    redis_client=self.redis_client,
                )

        record = AuthSession(
            user_id=user_id,
            token_family_id=token_family_id or uuid4(),
            refresh_token_hash=hash_refresh_token(raw_refresh),
            access_jti=access_jti,
            auth_method=auth_method[:32],
            ip_hash=hash_ip(ip_address),
            user_agent=(user_agent or "")[:255] or None,
            expires_at=now + timedelta(days=ttl_days),
        )
        self.session.add(record)
        await self.session.commit()
        await self.session.refresh(record)
        return record, raw_refresh, csrf_token

    async def rotate_session(
        self,
        *,
        raw_refresh_token: str,
        email: str | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> tuple[AuthSession, str, str, str, UUID]:
        """Rotate refresh token atomically; reuse of a revoked token revokes the entire family."""
        now = datetime.now(UTC)
        token_hash = hash_refresh_token(raw_refresh_token)
        stmt = (
            select(AuthSession)
            .where(AuthSession.refresh_token_hash == token_hash)
            .with_for_update()
        )
        current = (await self.session.execute(stmt)).scalar_one_or_none()
        if current is None:
            raise AuthenticationError("Invalid refresh token")

        if current.revoked_at is not None:
            # Refresh-token reuse indicates theft or replay -> nuke whole family!
            logger.warning(
                "Refresh token reuse detected for user_id=%s family=%s",
                current.user_id,
                current.token_family_id,
            )
            await self.revoke_family(
                family_id=current.token_family_id,
                reason="refresh_token_reuse_detected",
            )
            await record_audit_event(
                self.session,
                organization_id=None,
                actor_user_id=current.user_id,
                event_type="session_reuse_detected",
                target_type="auth_session",
                target_id=str(current.token_family_id),
                outcome="denied",
                details={"reason": "revoked_refresh_token_replayed"},
                ip_address=ip_address,
            )
            await self.session.commit()
            raise AuthenticationError("Session token reuse detected; all linked sessions revoked")

        if current.expires_at <= now:
            current.revoked_at = now
            current.revoke_reason = "expired"
            await self.session.commit()
            raise AuthenticationError("Refresh token has expired")

        # Mark current session rotated/revoked & invalidate old access jti
        current.revoked_at = now
        current.last_rotated_at = now
        current.revoke_reason = "rotated"
        if current.access_jti:
            await revoke_access_token(
                jti=current.access_jti,
                exp_timestamp=int(
                    (now + timedelta(minutes=self.settings.access_token_expire_minutes)).timestamp()
                ),
                redis_client=self.redis_client,
            )

        extra = {"email": email} if email else None
        new_access = create_access_token(current.user_id, extra_claims=extra)
        new_record, new_refresh, new_csrf = await self.create_session(
            user_id=current.user_id,
            access_token=new_access,
            auth_method=current.auth_method,
            ip_address=ip_address,
            user_agent=user_agent or current.user_agent,
            token_family_id=current.token_family_id,
        )
        return new_record, new_access, new_refresh, new_csrf, current.user_id

    async def revoke_by_refresh_token(
        self, raw_refresh_token: str | None, *, reason: str = "logout"
    ) -> None:
        if not raw_refresh_token:
            return
        token_hash = hash_refresh_token(raw_refresh_token)
        rec = (
            await self.session.execute(
                select(AuthSession).where(AuthSession.refresh_token_hash == token_hash)
            )
        ).scalar_one_or_none()
        if rec is None:
            return
        now = datetime.now(UTC)
        rec.revoked_at = rec.revoked_at or now
        rec.revoke_reason = reason
        if rec.access_jti:
            await revoke_access_token(
                jti=rec.access_jti,
                exp_timestamp=int(rec.expires_at.timestamp()),
                redis_client=self.redis_client,
            )
        await self.session.commit()

    async def revoke_family(self, *, family_id: UUID, reason: str) -> int:
        now = datetime.now(UTC)
        rows = list(
            (
                await self.session.execute(
                    select(AuthSession).where(
                        AuthSession.token_family_id == family_id,
                        AuthSession.revoked_at.is_(None),
                    )
                )
            )
            .scalars()
            .all()
        )
        for row in rows:
            row.revoked_at = now
            row.revoke_reason = reason
            if row.access_jti:
                await revoke_access_token(
                    jti=row.access_jti,
                    exp_timestamp=int(row.expires_at.timestamp()),
                    redis_client=self.redis_client,
                )
        await self.session.flush()
        return len(rows)

    async def revoke_all_for_user(
        self, user_id: UUID, *, reason: str = "logout_all", ip_address: str | None = None
    ) -> int:
        now = datetime.now(UTC)
        rows = list(
            (
                await self.session.execute(
                    select(AuthSession).where(
                        AuthSession.user_id == user_id,
                        AuthSession.revoked_at.is_(None),
                    )
                )
            )
            .scalars()
            .all()
        )
        for row in rows:
            row.revoked_at = now
            row.revoke_reason = reason
            if row.access_jti:
                await revoke_access_token(
                    jti=row.access_jti,
                    exp_timestamp=int(row.expires_at.timestamp()),
                    redis_client=self.redis_client,
                )
        await self.session.execute(
            update(AuthSession)
            .where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None))
            .values(revoked_at=now, revoke_reason=reason)
        )
        await record_audit_event(
            self.session,
            organization_id=None,
            actor_user_id=user_id,
            event_type="logout_all",
            target_type="user",
            target_id=str(user_id),
            outcome="success",
            details={"sessions_revoked": len(rows)},
            ip_address=ip_address,
        )
        await self.session.commit()
        return len(rows)

    async def list_active_sessions(self, user_id: UUID) -> list[AuthSession]:
        now = datetime.now(UTC)
        return list(
            (
                await self.session.execute(
                    select(AuthSession)
                    .where(
                        AuthSession.user_id == user_id,
                        AuthSession.revoked_at.is_(None),
                        AuthSession.expires_at > now,
                    )
                    .order_by(AuthSession.created_at.desc())
                )
            )
            .scalars()
            .all()
        )

    async def revoke_session_by_id(self, *, user_id: UUID, session_id: UUID) -> bool:
        now = datetime.now(UTC)
        rec = (
            await self.session.execute(
                select(AuthSession).where(
                    AuthSession.id == session_id,
                    AuthSession.user_id == user_id,
                )
            )
        ).scalar_one_or_none()
        if rec is None:
            return False
        rec.revoked_at = rec.revoked_at or now
        rec.revoke_reason = "user_revoked"
        if rec.access_jti:
            await revoke_access_token(
                jti=rec.access_jti,
                exp_timestamp=int(rec.expires_at.timestamp()),
                redis_client=self.redis_client,
            )
        await record_audit_event(
            self.session,
            organization_id=None,
            actor_user_id=user_id,
            event_type="session_revoked",
            target_type="auth_session",
            target_id=str(session_id),
            outcome="success",
        )
        await self.session.commit()
        return True
