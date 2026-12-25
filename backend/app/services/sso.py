"""Enterprise SSO service: OIDC, OAuth 2.0 (PKCE S256), SAML 2.0, Entra ID & Google Workspace."""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import secrets
import time
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlencode
from uuid import UUID

import httpx
import jwt
from jwt.algorithms import RSAAlgorithm
from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.connectors.security import SecretVault, validate_external_url
from app.core.config import Settings
from app.core.exceptions import (
    AppError,
    AuthenticationError,
    AuthorizationError,
    ConflictError,
    NotFoundError,
)
from app.core.observability import get_observability
from app.core.security import hash_password
from app.models.enterprise import OrganizationSSOConfig, UserExternalIdentity
from app.models.membership import OrganizationMembership, OrganizationRole
from app.models.organization import Organization
from app.models.user import User
from app.schemas.enterprise import SSOConfigRead, SSOConfigUpdate
from app.services.sessions import record_audit_event

logger = logging.getLogger(__name__)
_LOCAL_SSO_STATES: dict[str, tuple[dict[str, Any], float]] = {}
_LOCAL_SAML_ASSERTIONS: dict[str, float] = {}

SSO_PRESET_DISCOVERY: dict[str, str] = {
    "google_workspace": "https://accounts.google.com/.well-known/openid-configuration",
    "entra_id": "https://login.microsoftonline.com/common/v2.0/.well-known/openid-configuration",
}


def resolve_sso_callback_base_url(settings: Settings) -> str:
    """Resolve SSO callback base URL, failing closed in staging/production without HTTPS."""
    raw = (settings.sso_callback_base_url or "").strip().rstrip("/")
    is_strict = settings.environment in ("staging", "production")
    if not raw:
        if is_strict:
            raise AppError(
                "SSO_CALLBACK_BASE_URL must be configured with https:// in staging/production",
                code="SSO_MISCONFIGURED",
                status_code=500,
            )
        return "http://localhost:8000/api/v1"
    if is_strict and (
        not raw.lower().startswith("https://") or "localhost" in raw.lower() or "127.0.0.1" in raw
    ):
        raise AppError(
            "SSO_CALLBACK_BASE_URL must use a non-localhost https:// origin in staging/production",
            code="SSO_MISCONFIGURED",
            status_code=500,
        )
    return raw


def _validate_sso_redirect_url(url: str | None, field_name: str, settings: Settings) -> None:
    if not url:
        return
    lower = url.strip().lower()
    if not lower.startswith(("https://", "http://")):
        raise AppError(
            f"{field_name} must use http:// or https:// scheme",
            code="SSO_INVALID_URL",
            status_code=422,
        )
    if settings.environment in ("staging", "production") and not lower.startswith("https://"):
        raise AppError(
            f"{field_name} must use https:// in staging/production",
            code="SSO_INSECURE_ENDPOINT",
            status_code=422,
        )


def generate_pkce_pair() -> tuple[str, str]:
    """Generate RFC 7636 PKCE verifier and S256 code challenge."""
    verifier = secrets.token_urlsafe(48)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


def _to_sso_read(cfg: OrganizationSSOConfig) -> SSOConfigRead:
    return SSOConfigRead(
        id=cfg.id,
        organization_id=cfg.organization_id,
        provider_type=cfg.provider_type,
        provider_preset=cfg.provider_preset,
        display_name=cfg.display_name,
        issuer_url=cfg.issuer_url,
        discovery_url=cfg.discovery_url,
        authorization_endpoint=cfg.authorization_endpoint,
        token_endpoint=cfg.token_endpoint,
        jwks_uri=cfg.jwks_uri,
        userinfo_endpoint=cfg.userinfo_endpoint,
        client_id=cfg.client_id,
        has_client_secret=bool(cfg.encrypted_client_secret),
        secret_hint=cfg.secret_hint,
        scopes=cfg.scopes,
        saml_entity_id=cfg.saml_entity_id,
        saml_sso_url=cfg.saml_sso_url,
        has_saml_certificate=bool(cfg.saml_idp_certificate_pem),
        saml_sp_entity_id=cfg.saml_sp_entity_id,
        allowed_domains=list(cfg.allowed_domains or []),
        auto_provision_users=cfg.auto_provision_users,
        default_role=cfg.default_role,
        is_enabled=cfg.is_enabled,
        is_enforced=cfg.is_enforced,
        last_discovery_at=cfg.last_discovery_at,
        last_error=cfg.last_error,
        updated_at=cfg.updated_at,
    )


def _validate_saml_xml_safe(xml_bytes: bytes) -> ET.Element:
    """Reject DTD/ENTITY/XXE constructs strictly before parsing SAML XML."""
    head = xml_bytes.decode("utf-8", errors="ignore").lower()
    if "<!doctype" in head or "<!entity" in head:
        get_observability().record_security_event("saml_xxe_rejected")
        raise AppError(
            "Unsafe XML DTD/ENTITY declaration rejected in SAML response",
            code="UNSAFE_SAML_XML",
            status_code=422,
        )
    try:
        return ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        raise AuthenticationError("Malformed SAML XML payload") from exc


def verify_saml_xml_signature(xml_bytes: bytes, idp_certificate_pem: str) -> None:
    """Verify SAML XML-DSig signature via xmlsec1 CLI with strict no-network flags.

    Raises 501 SAML_XMLSEC_REQUIRED when xmlsec1 is unavailable, or AuthenticationError
    when the signature or certificate verification fails.
    """
    import shutil
    import subprocess
    import tempfile
    from pathlib import Path

    xmlsec_bin = shutil.which("xmlsec1")
    if not xmlsec_bin:
        raise AppError(
            "Signed SAML assertion XML-DSig verification requires xmlsec1 binary.",
            code="SAML_XMLSEC_REQUIRED",
            status_code=501,
        )
    if not idp_certificate_pem or "BEGIN CERTIFICATE" not in idp_certificate_pem:
        raise AuthenticationError("IdP X.509 certificate PEM is required for SAML verification")

    with tempfile.TemporaryDirectory(prefix="competex-saml-") as tmp:
        xml_path = Path(tmp) / "response.xml"
        cert_path = Path(tmp) / "idp.pem"
        xml_path.write_bytes(xml_bytes)
        cert_path.write_text(idp_certificate_pem.strip() + "\n", encoding="utf-8")
        proc = subprocess.run(
            [
                xmlsec_bin,
                "--verify",
                "--enabled-reference-uris",
                "empty,same-doc",
                "--id-attr:ID",
                "urn:oasis:names:tc:SAML:2.0:assertion:Assertion",
                "--id-attr:ID",
                "urn:oasis:names:tc:SAML:2.0:protocol:Response",
                "--pubkey-cert-pem",
                str(cert_path),
                str(xml_path),
            ],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        if proc.returncode != 0:
            get_observability().record_security_event("saml_signature_invalid")
            raise AuthenticationError("SAML XML-DSig signature verification failed")


def verify_oidc_id_token(
    *,
    id_token: str,
    jwks_dict: dict[str, Any],
    expected_issuer: str,
    expected_audience: str,
    expected_nonce: str,
    require_mfa_claim: bool = False,
) -> dict[str, Any]:
    """Cryptographically validate OIDC ID token signature, issuer, aud, exp, nonce & MFA."""
    try:
        unverified_hdr = jwt.get_unverified_header(id_token)
    except jwt.InvalidTokenError as exc:
        raise AuthenticationError("Malformed OIDC ID token header") from exc

    kid = unverified_hdr.get("kid")
    keys = jwks_dict.get("keys") or []
    jwk_match = next((k for k in keys if not kid or k.get("kid") == kid), None)
    if jwk_match is None:
        raise AuthenticationError("Signing key (kid) not found in IdP JWKS")

    try:
        public_key = RSAAlgorithm.from_jwk(json.dumps(jwk_match))
        claims = jwt.decode(
            id_token,
            public_key,
            algorithms=["RS256", "RS384", "RS512"],
            issuer=expected_issuer,
            audience=expected_audience,
            options={"require": ["sub", "exp", "iat", "iss", "aud"]},
        )
    except Exception as exc:
        raise AuthenticationError(f"OIDC ID token verification failed: {exc}") from exc

    if claims.get("nonce") != expected_nonce:
        raise AuthenticationError("OIDC nonce mismatch — possible replay attack")

    if require_mfa_claim:
        amr = claims.get("amr") or []
        amr_norm = {str(x).lower() for x in amr} if isinstance(amr, list) else set()
        if not amr_norm.intersection({"mfa", "otp", "hwk", "swk", "sms", "fido"}):
            raise AuthorizationError(
                "Organization security policy requires MFA authentication claim"
            )

    return claims


class EnterpriseSSOService:
    """Manages per-org SSO configs, discovery, PKCE flows, SAML validation & account linking."""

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
        self.vault = SecretVault(settings)

    async def _require_org_admin(self, user: User, org_id: UUID) -> Organization:
        org = (
            await self.session.execute(select(Organization).where(Organization.id == org_id))
        ).scalar_one_or_none()
        if org is None:
            raise NotFoundError("Organization not found")
        membership = (
            await self.session.execute(
                select(OrganizationMembership).where(
                    OrganizationMembership.organization_id == org_id,
                    OrganizationMembership.user_id == user.id,
                )
            )
        ).scalar_one_or_none()
        if membership is None or membership.role not in (
            OrganizationRole.OWNER.value,
            OrganizationRole.ADMIN.value,
        ):
            raise AuthorizationError("Admin or owner role required to manage enterprise SSO")
        return org

    async def get_config(self, user: User, org_id: UUID) -> SSOConfigRead | None:
        await self._require_org_admin(user, org_id)
        cfg = (
            await self.session.execute(
                select(OrganizationSSOConfig).where(OrganizationSSOConfig.organization_id == org_id)
            )
        ).scalar_one_or_none()
        return _to_sso_read(cfg) if cfg else None

    async def upsert_config(
        self, user: User, org_id: UUID, payload: SSOConfigUpdate
    ) -> SSOConfigRead:
        await self._require_org_admin(user, org_id)
        cfg = (
            await self.session.execute(
                select(OrganizationSSOConfig).where(OrganizationSSOConfig.organization_id == org_id)
            )
        ).scalar_one_or_none()

        if cfg is None:
            cfg = OrganizationSSOConfig(
                organization_id=org_id,
                display_name=payload.display_name,
            )
            self.session.add(cfg)

        cfg.provider_type = payload.provider_type
        cfg.provider_preset = payload.provider_preset
        cfg.display_name = payload.display_name
        cfg.issuer_url = payload.issuer_url
        cfg.discovery_url = payload.discovery_url or SSO_PRESET_DISCOVERY.get(
            payload.provider_preset
        )
        _validate_sso_redirect_url(
            payload.authorization_endpoint, "authorization_endpoint", self.settings
        )
        _validate_sso_redirect_url(payload.saml_sso_url, "saml_sso_url", self.settings)
        cfg.authorization_endpoint = payload.authorization_endpoint
        cfg.token_endpoint = payload.token_endpoint
        cfg.jwks_uri = payload.jwks_uri
        cfg.userinfo_endpoint = payload.userinfo_endpoint
        cfg.client_id = payload.client_id
        cfg.scopes = payload.scopes
        cfg.saml_entity_id = payload.saml_entity_id
        cfg.saml_sso_url = payload.saml_sso_url
        cfg.saml_idp_certificate_pem = payload.saml_idp_certificate_pem
        cfg.saml_sp_entity_id = payload.saml_sp_entity_id
        cfg.allowed_domains = payload.allowed_domains
        cfg.auto_provision_users = payload.auto_provision_users
        cfg.default_role = payload.default_role
        cfg.is_enabled = payload.is_enabled
        cfg.is_enforced = payload.is_enforced

        if payload.client_secret:
            secret_dict = {"client_secret": payload.client_secret.strip()}
            cfg.encrypted_client_secret = self.vault.encrypt_credentials(secret_dict)
            cfg.secret_hint = SecretVault.build_hint(secret_dict)

        await record_audit_event(
            self.session,
            organization_id=org_id,
            actor_user_id=user.id,
            event_type="sso_config_updated",
            target_type="organization_sso_config",
            target_id=str(org_id),
            outcome="success",
            details={
                "provider_type": cfg.provider_type,
                "provider_preset": cfg.provider_preset,
                "is_enabled": cfg.is_enabled,
                "is_enforced": cfg.is_enforced,
                "allowed_domains": cfg.allowed_domains,
            },
        )
        await self.session.commit()
        await self.session.refresh(cfg)
        return _to_sso_read(cfg)

    async def run_discovery(self, user: User, org_id: UUID) -> SSOConfigRead:
        """Fetch OIDC discovery document through SSRF firewall and persist endpoints."""
        await self._require_org_admin(user, org_id)
        cfg = (
            await self.session.execute(
                select(OrganizationSSOConfig).where(OrganizationSSOConfig.organization_id == org_id)
            )
        ).scalar_one_or_none()
        if cfg is None or not cfg.discovery_url:
            raise AppError(
                "Discovery URL is not configured", code="SSO_DISCOVERY_MISSING", status_code=400
            )

        await validate_external_url(cfg.discovery_url)
        try:
            async with httpx.AsyncClient(timeout=10.0, follow_redirects=False) as client:
                resp = await client.get(cfg.discovery_url)
                resp.raise_for_status()
                doc = resp.json()
        except Exception as exc:
            cfg.last_error = f"Discovery failed: {type(exc).__name__}"
            await self.session.commit()
            raise AppError(
                f"OIDC discovery fetch failed: {type(exc).__name__}",
                code="SSO_DISCOVERY_FAILED",
                status_code=502,
            ) from exc

        cfg.issuer_url = doc.get("issuer") or cfg.issuer_url
        for field_name in ("authorization_endpoint", "token_endpoint", "jwks_uri"):
            ep = doc.get(field_name)
            if (
                ep
                and self.settings.environment in ("staging", "production")
                and not str(ep).lower().startswith("https://")
            ):
                raise AppError(
                    f"OIDC discovered {field_name} must use https:// in staging/production",
                    code="SSO_INSECURE_ENDPOINT",
                    status_code=502,
                )
        cfg.authorization_endpoint = doc.get("authorization_endpoint")
        cfg.token_endpoint = doc.get("token_endpoint")
        cfg.jwks_uri = doc.get("jwks_uri")
        cfg.userinfo_endpoint = doc.get("userinfo_endpoint")
        cfg.last_discovery_at = datetime.now(UTC)
        cfg.last_error = None
        await self.session.commit()
        await self.session.refresh(cfg)
        return _to_sso_read(cfg)

    async def lookup_by_email(self, email: str) -> dict[str, Any]:
        """Find enabled SSO config matching an email domain (public, non-secret metadata only)."""
        norm = email.strip().lower()
        if "@" not in norm:
            return {"sso_available": False}
        domain = norm.split("@", 1)[1]
        rows = (
            await self.session.execute(
                select(OrganizationSSOConfig, Organization)
                .join(Organization, Organization.id == OrganizationSSOConfig.organization_id)
                .where(OrganizationSSOConfig.is_enabled.is_(True))
            )
        ).all()
        for cfg, org in rows:
            domains = [d.lower() for d in (cfg.allowed_domains or [])]
            if domain in domains:
                return {
                    "sso_available": True,
                    "sso_enforced": cfg.is_enforced,
                    "organization_slug": org.slug,
                    "organization_name": org.name,
                    "provider_type": cfg.provider_type,
                    "provider_preset": cfg.provider_preset,
                    "display_name": cfg.display_name,
                }
        return {"sso_available": False}

    async def initiate_login(
        self, org_slug: str, *, redirect_after_login: str = "/"
    ) -> dict[str, Any]:
        """Build OIDC/OAuth2 PKCE or SAML initiation URL and store single-use state + nonce."""
        org_row = (
            await self.session.execute(
                select(Organization, OrganizationSSOConfig)
                .join(
                    OrganizationSSOConfig,
                    OrganizationSSOConfig.organization_id == Organization.id,
                )
                .where(Organization.slug == org_slug)
            )
        ).first()
        if org_row is None:
            raise NotFoundError("SSO provider not configured for this organization")
        org, cfg = org_row
        if not cfg.is_enabled:
            raise AppError(
                "SSO is currently disabled for this organization",
                code="SSO_DISABLED",
                status_code=403,
            )

        state = secrets.token_urlsafe(32)
        nonce = secrets.token_urlsafe(32)
        verifier, challenge = generate_pkce_pair()
        base_cb = resolve_sso_callback_base_url(self.settings)
        callback_url = f"{base_cb}/auth/sso/{org.slug}/callback"

        state_record = {
            "org_id": str(org.id),
            "org_slug": org.slug,
            "nonce": nonce,
            "code_verifier": verifier,
            "redirect_after_login": redirect_after_login
            if redirect_after_login.startswith("/")
            else "/",
            "created_at": time.time(),
        }
        await self._save_state(state, state_record)

        if cfg.provider_type == "saml":
            if not cfg.saml_sso_url:
                raise AppError(
                    "SAML SSO URL not configured", code="SAML_INCOMPLETE", status_code=400
                )
            return {
                "authorization_url": cfg.saml_sso_url,
                "state": state,
                "provider_type": "saml",
                "pkce_enabled": False,
            }

        if not cfg.authorization_endpoint or not cfg.client_id:
            raise AppError(
                "OIDC authorization_endpoint and client_id must be configured",
                code="SSO_INCOMPLETE",
                status_code=400,
            )
        params = {
            "response_type": "code",
            "client_id": cfg.client_id,
            "redirect_uri": callback_url,
            "scope": cfg.scopes or "openid email profile",
            "state": state,
            "nonce": nonce,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
        return {
            "authorization_url": f"{cfg.authorization_endpoint}?{urlencode(params)}",
            "state": state,
            "provider_type": cfg.provider_type,
            "pkce_enabled": True,
        }

    async def consume_state(self, state: str, *, expected_org_slug: str) -> dict[str, Any]:
        """Atomically fetch and delete single-use SSO state to block CSRF and replay attacks."""
        key = f"competex:sso_state:{state}"
        raw: str | None = None
        if self.redis_client is not None:
            try:
                if hasattr(self.redis_client, "getdel"):
                    raw = await self.redis_client.getdel(key)
                else:
                    raw = await self.redis_client.get(key)
                    if raw is not None:
                        await self.redis_client.delete(key)
            except (RedisError, OSError):
                raw = None
        if raw is not None:
            data = json.loads(raw)
        else:
            rec = _LOCAL_SSO_STATES.pop(state, None)
            if rec is None or rec[1] < time.time():
                raise AuthenticationError("Invalid or expired SSO state parameter")
            data = rec[0]

        if data.get("org_slug") != expected_org_slug:
            raise AuthenticationError("SSO state organization mismatch")
        return data

    async def link_or_provision_user(
        self,
        *,
        org: Organization,
        cfg: OrganizationSSOConfig,
        issuer: str,
        subject: str,
        email: str,
        email_verified: bool,
        full_name: str | None,
    ) -> User:
        """Enforce verified email & domain restrictions, then safely link or provision account."""
        if not email_verified:
            get_observability().record_security_event("sso_login_failed")
            await record_audit_event(
                self.session,
                organization_id=org.id,
                actor_user_id=None,
                event_type="sso_login_failed",
                outcome="denied",
                details={"reason": "unverified_email_claim"},
            )
            await self.session.commit()
            raise AuthenticationError("Identity provider did not verify user email")

        norm_email = email.strip().lower()
        domain = norm_email.split("@", 1)[-1]
        allowed = [d.lower() for d in (cfg.allowed_domains or [])]
        if allowed and domain not in allowed:
            get_observability().record_security_event("sso_login_failed")
            await record_audit_event(
                self.session,
                organization_id=org.id,
                actor_user_id=None,
                event_type="sso_login_failed",
                outcome="denied",
                details={"reason": "domain_not_allowed", "domain": domain},
            )
            await self.session.commit()
            raise AuthorizationError(
                f"Email domain '{domain}' is not permitted for this SSO tenant"
            )

        existing_link = (
            await self.session.execute(
                select(UserExternalIdentity).where(
                    UserExternalIdentity.issuer == issuer,
                    UserExternalIdentity.subject == subject,
                )
            )
        ).scalar_one_or_none()
        if existing_link is not None:
            if existing_link.organization_id != org.id:
                raise ConflictError(
                    "External identity is already bound to a different organization"
                )
            user = (
                await self.session.execute(select(User).where(User.id == existing_link.user_id))
            ).scalar_one()
            existing_link.last_login_at = datetime.now(UTC)
            await record_audit_event(
                self.session,
                organization_id=org.id,
                actor_user_id=user.id,
                event_type="sso_login_succeeded",
                outcome="success",
                details={"provider_type": cfg.provider_type, "linked": True},
            )
            await self.session.commit()
            return user

        user = (
            await self.session.execute(select(User).where(User.email == norm_email))
        ).scalar_one_or_none()
        if user is not None and not allowed:
            get_observability().record_security_event("sso_login_failed")
            await record_audit_event(
                self.session,
                organization_id=org.id,
                actor_user_id=None,
                event_type="sso_login_failed",
                outcome="denied",
                details={"reason": "empty_allowed_domains_existing_account"},
            )
            await self.session.commit()
            raise AuthorizationError(
                "Allowed email domains must be set before linking an existing account via SSO"
            )
        if user is None:
            if not cfg.auto_provision_users:
                raise AuthorizationError("SSO auto-provisioning is disabled for this organization")
            user = User(
                email=norm_email,
                full_name=(full_name or norm_email.split("@", 1)[0])[:255],
                # Unusable random Argon2 hash for SSO-only accounts
                password_hash=hash_password(secrets.token_urlsafe(32)),
                is_active=True,
            )
            self.session.add(user)
            await self.session.flush()

        mem = (
            await self.session.execute(
                select(OrganizationMembership).where(
                    OrganizationMembership.organization_id == org.id,
                    OrganizationMembership.user_id == user.id,
                )
            )
        ).scalar_one_or_none()
        if mem is None:
            self.session.add(
                OrganizationMembership(
                    organization_id=org.id,
                    user_id=user.id,
                    role=cfg.default_role,
                )
            )

        self.session.add(
            UserExternalIdentity(
                user_id=user.id,
                organization_id=org.id,
                provider_type=cfg.provider_type,
                issuer=issuer,
                subject=subject,
                email=norm_email,
                last_login_at=datetime.now(UTC),
            )
        )
        await record_audit_event(
            self.session,
            organization_id=org.id,
            actor_user_id=user.id,
            event_type="sso_login_succeeded",
            outcome="success",
            details={"provider_type": cfg.provider_type, "linked": False},
        )
        await self.session.commit()
        await self.session.refresh(user)
        return user

    def build_saml_sp_metadata(self, org_slug: str) -> str:
        """Emit standards-compliant SAML 2.0 Service Provider EntityDescriptor XML."""
        base_cb = resolve_sso_callback_base_url(self.settings)
        entity_id = f"{base_cb}/auth/sso/{org_slug}/saml/metadata"
        acs_url = f"{base_cb}/auth/sso/{org_slug}/saml/acs"
        return (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<md:EntityDescriptor xmlns:md="urn:oasis:names:tc:SAML:2.0:metadata" '
            f'entityID="{entity_id}">'
            '<md:SPSSODescriptor protocolSupportEnumeration="urn:oasis:names:tc:SAML:2.0:protocol">'
            "<md:NameIDFormat>"
            "urn:oasis:names:tc:SAML:1.1:nameid-format:emailAddress"
            "</md:NameIDFormat>"
            "<md:AssertionConsumerService "
            'Binding="urn:oasis:names:tc:SAML:2.0:bindings:HTTP-POST" '
            f'Location="{acs_url}" index="1" isDefault="true"/>'
            "</md:SPSSODescriptor></md:EntityDescriptor>"
        )

    def parse_and_validate_saml_response(
        self,
        *,
        saml_response_b64: str,
        expected_issuer: str,
        expected_audience: str | None = None,
        expected_recipient: str | None = None,
        expected_destination: str | None = None,
        verify_signature: bool = False,
        idp_certificate_pem: str | None = None,
    ) -> dict[str, str]:
        """Defused XML validator checking XXE, XML-DSig, Issuer, Destination & Recipient."""
        try:
            xml_bytes = base64.b64decode(saml_response_b64, validate=True)
        except Exception as exc:
            raise AuthenticationError("Invalid base64 SAMLResponse encoding") from exc
        root = _validate_saml_xml_safe(xml_bytes)
        if verify_signature:
            verify_saml_xml_signature(xml_bytes, idp_certificate_pem or "")
        ns = {
            "saml": "urn:oasis:names:tc:SAML:2.0:assertion",
            "samlp": "urn:oasis:names:tc:SAML:2.0:protocol",
            "ds": "http://www.w3.org/2000/09/xmldsig#",
        }
        # XML Signature Wrapping (XSW) defense: require strictly one direct-child Assertion
        all_assertions = root.findall(".//saml:Assertion", ns)
        direct_assertions = root.findall("saml:Assertion", ns)
        if len(all_assertions) != 1 or len(direct_assertions) != 1:
            get_observability().record_security_event("saml_xsw_rejected")
            raise AuthenticationError(
                "SAML response must contain exactly one direct-child Assertion"
            )
        assertion_el = direct_assertions[0]
        all_sigs = root.findall(".//ds:Signature", ns)
        if len(all_sigs) > 1:
            get_observability().record_security_event("saml_xsw_rejected")
            raise AuthenticationError("SAML response contains multiple Signature elements")
        if verify_signature:
            expected_refs = {
                f"#{v}" for v in (assertion_el.attrib.get("ID"), root.attrib.get("ID")) if v
            }
            ref_uris = {
                (el.attrib.get("URI") or "").strip() for el in root.findall(".//ds:Reference", ns)
            }
            if not ref_uris or not ref_uris.intersection(expected_refs):
                get_observability().record_security_event("saml_xsw_rejected")
                raise AuthenticationError(
                    "SAML XML-DSig Reference URI does not bind Assertion or Response ID"
                )
        status_el = root.find("samlp:Status", ns)
        if status_el is not None:
            status_code_el = status_el.find("samlp:StatusCode", ns)
            status_val = (
                (status_code_el.attrib.get("Value") or "").strip()
                if status_code_el is not None
                else ""
            )
            if status_val != "urn:oasis:names:tc:SAML:2.0:status:Success":
                get_observability().record_security_event("sso_login_failed")
                raise AuthenticationError("SAML authentication status was not Success")
        if expected_destination:
            dest = (root.attrib.get("Destination") or "").strip()
            if verify_signature and not dest:
                get_observability().record_security_event("sso_login_failed")
                raise AuthenticationError("SAML Destination attribute is required")
            if dest and dest != expected_destination:
                get_observability().record_security_event("sso_login_failed")
                raise AuthenticationError("SAML Destination mismatch")
        issuer_el = assertion_el.find("saml:Issuer", ns)
        if issuer_el is None:
            issuer_el = root.find("saml:Issuer", ns)
        if issuer_el is None or (issuer_el.text or "").strip() != expected_issuer:
            get_observability().record_security_event("sso_login_failed")
            raise AuthenticationError("SAML Issuer mismatch")
        assertion_id = (
            assertion_el.attrib.get("ID")
            or root.attrib.get("ID")
            or hashlib.sha256(xml_bytes).hexdigest()[:40]
        )
        cond_el = assertion_el.find("saml:Conditions", ns)
        if verify_signature and cond_el is None:
            get_observability().record_security_event("sso_login_failed")
            raise AuthenticationError("SAML Conditions element is required")
        if cond_el is not None:
            not_after = cond_el.attrib.get("NotOnOrAfter")
            if verify_signature and not not_after:
                get_observability().record_security_event("sso_login_failed")
                raise AuthenticationError("SAML NotOnOrAfter condition is required")
            if not_after:
                parsed = datetime.fromisoformat(not_after.replace("Z", "+00:00"))
                if parsed <= datetime.now(UTC):
                    get_observability().record_security_event("sso_login_failed")
                    raise AuthenticationError("SAML assertion has expired")
            not_before = cond_el.attrib.get("NotBefore")
            if not_before:
                parsed_nb = datetime.fromisoformat(not_before.replace("Z", "+00:00"))
                if parsed_nb > datetime.now(UTC):
                    raise AuthenticationError("SAML assertion is not yet valid")
            if expected_audience:
                audiences = [
                    (el.text or "").strip()
                    for el in cond_el.findall("saml:AudienceRestriction/saml:Audience", ns)
                ]
                if verify_signature and not audiences:
                    get_observability().record_security_event("sso_login_failed")
                    raise AuthenticationError("SAML Audience restriction is required")
                if audiences and expected_audience not in audiences:
                    get_observability().record_security_event("sso_login_failed")
                    raise AuthenticationError("SAML Audience restriction mismatch")
        if expected_recipient:
            scd_el = assertion_el.find(
                "saml:Subject/saml:SubjectConfirmation/saml:SubjectConfirmationData", ns
            )
            if verify_signature and scd_el is None:
                get_observability().record_security_event("sso_login_failed")
                raise AuthenticationError("SAML SubjectConfirmationData is required")
            if scd_el is not None:
                recipient = (scd_el.attrib.get("Recipient") or "").strip()
                if verify_signature and not recipient:
                    get_observability().record_security_event("sso_login_failed")
                    raise AuthenticationError("SAML Recipient attribute is required")
                if recipient and recipient != expected_recipient:
                    get_observability().record_security_event("sso_login_failed")
                    raise AuthenticationError("SAML Recipient mismatch")
        name_els = assertion_el.findall("saml:Subject/saml:NameID", ns)
        if len(name_els) != 1 or len(name_els[0]) != 0 or not (name_els[0].text or "").strip():
            raise AuthenticationError("SAML assertion must contain exactly one NameID")
        return {
            "issuer": expected_issuer,
            "email": (name_els[0].text or "").strip().lower(),
            "assertion_id": assertion_id,
        }

    async def consume_saml_assertion_id(
        self,
        *,
        org_id: UUID,
        assertion_id: str,
        ttl_seconds: int = 900,
    ) -> None:
        """Atomically record SAML assertion ID and reject replays strictly."""
        key = f"competex:saml_replay:{org_id}:{hashlib.sha256(assertion_id.encode()).hexdigest()}"
        ttl = max(60, int(ttl_seconds))
        if self.redis_client is not None:
            try:
                stored = await self.redis_client.set(key, "1", ex=ttl, nx=True)
                if not stored:
                    get_observability().record_security_event("saml_replay_rejected")
                    raise AuthenticationError("SAML assertion replay detected and rejected")
                return
            except (RedisError, OSError):
                pass
        now = time.time()
        if len(_LOCAL_SAML_ASSERTIONS) > 4096:
            expired = [k for k, exp in list(_LOCAL_SAML_ASSERTIONS.items()) if exp < now]
            for k in expired:
                _LOCAL_SAML_ASSERTIONS.pop(k, None)
        existing_exp = _LOCAL_SAML_ASSERTIONS.get(key)
        if existing_exp is not None and existing_exp > now:
            get_observability().record_security_event("saml_replay_rejected")
            raise AuthenticationError("SAML assertion replay detected and rejected")
        _LOCAL_SAML_ASSERTIONS[key] = now + ttl

    async def _save_state(self, state: str, payload: dict[str, Any]) -> None:
        ttl = max(60, int(self.settings.sso_state_ttl_seconds))
        key = f"competex:sso_state:{state}"
        if self.redis_client is not None:
            try:
                await self.redis_client.setex(key, ttl, json.dumps(payload))
                return
            except (RedisError, OSError):
                pass
        now = time.time()
        if len(_LOCAL_SSO_STATES) > 2048:
            expired = [k for k, (_, exp) in list(_LOCAL_SSO_STATES.items()) if exp < now]
            for k in expired:
                _LOCAL_SSO_STATES.pop(k, None)
        _LOCAL_SSO_STATES[state] = (payload, now + ttl)
