"""Password hashing (Argon2id) and JWT token helpers."""

import logging
import time
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from jwt.exceptions import InvalidTokenError
from redis.exceptions import RedisError

from app.core.config import get_settings
from app.core.exceptions import AuthenticationError

logger = logging.getLogger(__name__)
_REVOKED_JTIS: dict[str, float] = {}

_password_hasher = PasswordHasher()


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return _password_hasher.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plaintext password against a stored Argon2 hash."""
    try:
        return _password_hasher.verify(password_hash, plain_password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def password_needs_rehash(password_hash: str) -> bool:
    """Return True if the stored Argon2 parameters are outdated."""
    return _password_hasher.check_needs_rehash(password_hash)


def create_access_token(
    subject: UUID | str,
    *,
    expires_delta: timedelta | None = None,
    extra_claims: dict[str, Any] | None = None,
) -> str:
    """Issue a signed JWT access token."""
    settings = get_settings()
    now = datetime.now(UTC)
    expire = now + (
        expires_delta
        if expires_delta is not None
        else timedelta(minutes=settings.access_token_expire_minutes)
    )
    payload: dict[str, Any] = {
        "sub": str(subject),
        "jti": uuid4().hex,
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
        "type": "access",
    }
    if extra_claims:
        payload.update(extra_claims)
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict[str, Any]:
    """Decode and validate a JWT access token."""
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["sub", "exp", "iat"]},
        )
    except InvalidTokenError as exc:
        raise AuthenticationError("Invalid or expired access token") from exc

    if payload.get("type") != "access" or not payload.get("sub"):
        raise AuthenticationError("Invalid token payload")

    return payload


async def revoke_access_token(
    *,
    jti: str | None,
    exp_timestamp: int | None,
    redis_client: Any = None,
) -> None:
    """Revoke a JWT ID cleanly in Redis and bounded local fallback cache."""
    if not jti:
        return
    now_ts = time.time()
    ttl = max(60, int((exp_timestamp or now_ts + 3600) - now_ts))
    _prune_local_revocations(now_ts)
    _REVOKED_JTIS[jti] = now_ts + ttl
    if redis_client is not None:
        try:
            await redis_client.setex(f"competex:jwt_revoked:{jti}", ttl, "1")
        except (RedisError, OSError) as exc:
            logger.warning("Unable to persist token revocation in Redis cleanly: %s", exc)


async def is_token_revoked(jti: str | None, redis_client: Any = None) -> bool:
    """Return True if a token JTI was explicitly revoked before expiration."""
    if not jti:
        return False
    now_ts = time.time()
    _prune_local_revocations(now_ts)
    local_exp = _REVOKED_JTIS.get(jti)
    if local_exp is not None and local_exp > now_ts:
        return True
    if redis_client is not None:
        try:
            val = await redis_client.get(f"competex:jwt_revoked:{jti}")
            return bool(val)
        except (RedisError, OSError):
            return False
    return False


def _prune_local_revocations(now_ts: float) -> None:
    if len(_REVOKED_JTIS) > 4096:
        expired = [k for k, exp in list(_REVOKED_JTIS.items()) if exp <= now_ts]
        for k in expired:
            _REVOKED_JTIS.pop(k, None)
