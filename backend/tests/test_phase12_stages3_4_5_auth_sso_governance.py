"""Phase 12 tests for Stages 3, 4, 5: HttpOnly cookies, CSRF, rotation, reuse, SSO & governance."""

from __future__ import annotations

import base64
import json
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import jwt
import pytest
from app.core.config import get_settings
from app.core.exceptions import AppError, AuthenticationError, AuthorizationError
from app.main import create_app
from app.services.sso import EnterpriseSSOService, generate_pkce_pair, verify_oidc_id_token
from cryptography.hazmat.primitives.asymmetric import rsa
from httpx import ASGITransport, AsyncClient
from jwt.algorithms import RSAAlgorithm
from sqlalchemy.ext.asyncio import AsyncSession


@pytest.mark.asyncio
async def test_httponly_cookie_csrf_rotation_reuse_detection_and_logout_all(
    db_session: AsyncSession,
) -> None:
    """Verify cookie session auth, CSRF enforcement, rotation, family reuse revoke & logout-all."""
    settings = get_settings().model_copy(
        update={
            "rate_limit_enabled": False,
            "csrf_protection_enabled": True,
            "cookie_secure": False,
        }
    )
    app = create_app(settings)
    tag = uuid4().hex[:8]
    email = f"sess_{tag}@example.com"
    pwd = f"SessPass!{tag}"

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as c:
        reg = await c.post(
            "/api/v1/auth/register",
            json={
                "email": email,
                "full_name": "Cookie Owner",
                "password": pwd,
                "organization_name": f"Cookie Org {tag}",
            },
        )
        assert reg.status_code == 201
        set_cookie_headers = reg.headers.get_list("set-cookie")
        joined_cookies = "\n".join(set_cookie_headers).lower()
        assert "competex_access_token=" in joined_cookies and "httponly" in joined_cookies
        assert "competex_refresh_token=" in joined_cookies
        assert "competex_csrf_token=" in joined_cookies

        csrf_tok = c.cookies.get("competex_csrf_token")
        old_refresh = c.cookies.get("competex_refresh_token")
        assert csrf_tok and old_refresh

        # Cookie-authenticated GET /auth/me works with zero Authorization header
        me = await c.get("/api/v1/auth/me")
        assert me.status_code == 200 and me.json()["user"]["email"] == email

        # Cookie-authenticated mutation WITHOUT X-CSRF-Token must be blocked (403)
        bad_csrf = await c.patch("/api/v1/auth/me", json={"full_name": "Blocked CSRF"})
        assert bad_csrf.status_code == 403
        assert bad_csrf.json()["error"]["code"] == "CSRF_VALIDATION_FAILED"

        # Cookie-authenticated mutation WITH matching X-CSRF-Token succeeds
        good_csrf = await c.patch(
            "/api/v1/auth/me",
            headers={"X-CSRF-Token": csrf_tok},
            json={"full_name": "Updated Owner"},
        )
        assert good_csrf.status_code == 200 and good_csrf.json()["full_name"] == "Updated Owner"

        # Rotate refresh token cleanly
        rot = await c.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": csrf_tok})
        assert rot.status_code == 200
        new_refresh = c.cookies.get("competex_refresh_token")
        new_csrf = c.cookies.get("competex_csrf_token")
        assert new_refresh and new_refresh != old_refresh and new_csrf

        # Replay OLD rotated refresh token -> REUSE DETECTED -> entire family revoked (401)!
        c.cookies.set("competex_refresh_token", old_refresh, path="/api/v1/auth")
        replay = await c.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": new_csrf})
        assert replay.status_code == 401
        assert "reuse" in replay.json()["error"]["message"].lower()

        # Login again -> list sessions -> logout-all revokes everything
        login2 = await c.post("/api/v1/auth/login", json={"email": email, "password": pwd})
        assert login2.status_code == 200
        csrf2 = c.cookies.get("competex_csrf_token")
        sessions = await c.get("/api/v1/auth/sessions")
        assert sessions.status_code == 200 and len(sessions.json()) >= 1
        assert "refresh_token_hash" not in json.dumps(sessions.json())

        out_all = await c.post("/api/v1/auth/logout-all", headers={"X-CSRF-Token": csrf2})
        assert out_all.status_code == 200 and out_all.json()["revoked_sessions"] >= 1
        assert (await c.get("/api/v1/auth/me")).status_code == 401


@pytest.mark.asyncio
async def test_enterprise_sso_oidc_pkce_saml_and_governance_policies(
    db_session: AsyncSession,
) -> None:
    """Verify OIDC PKCE/JWKS/nonce/MFA, SAML XXE defense, SSO policy enforcement & audit trail."""
    # 1. PKCE S256 & cryptographic OIDC ID token verification (RSA-2048 JWKS)
    verifier, challenge = generate_pkce_pair()
    assert len(verifier) >= 43 and len(challenge) >= 43 and verifier != challenge

    priv_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pub_jwk = json.loads(RSAAlgorithm.to_jwk(priv_key.public_key()))
    pub_jwk["kid"] = "k1"
    jwks = {"keys": [pub_jwk]}
    now = datetime.now(UTC)
    id_tok = jwt.encode(
        {
            "iss": "https://login.microsoftonline.com/tenant/v2.0",
            "aud": "client-123",
            "sub": "entra-user-abc",
            "email": "alice@acme-enterprise.example",
            "email_verified": True,
            "nonce": "nonce-xyz",
            "amr": ["pwd", "mfa"],
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(minutes=5)).timestamp()),
        },
        priv_key,
        algorithm="RS256",
        headers={"kid": "k1"},
    )
    claims = verify_oidc_id_token(
        id_token=id_tok,
        jwks_dict=jwks,
        expected_issuer="https://login.microsoftonline.com/tenant/v2.0",
        expected_audience="client-123",
        expected_nonce="nonce-xyz",
        require_mfa_claim=True,
    )
    assert claims["sub"] == "entra-user-abc"

    with pytest.raises(AuthenticationError, match="nonce mismatch"):
        verify_oidc_id_token(
            id_token=id_tok,
            jwks_dict=jwks,
            expected_issuer="https://login.microsoftonline.com/tenant/v2.0",
            expected_audience="client-123",
            expected_nonce="wrong-nonce",
        )

    # Missing MFA claim rejected when org policy requires MFA
    no_mfa_tok = jwt.encode(
        {
            "iss": "https://login.microsoftonline.com/tenant/v2.0",
            "aud": "client-123",
            "sub": "entra-user-abc",
            "nonce": "nonce-xyz",
            "amr": ["pwd"],
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(minutes=5)).timestamp()),
        },
        priv_key,
        algorithm="RS256",
        headers={"kid": "k1"},
    )
    with pytest.raises(AuthorizationError, match="MFA"):
        verify_oidc_id_token(
            id_token=no_mfa_tok,
            jwks_dict=jwks,
            expected_issuer="https://login.microsoftonline.com/tenant/v2.0",
            expected_audience="client-123",
            expected_nonce="nonce-xyz",
            require_mfa_claim=True,
        )

    # 2. SAML XML XXE defense & metadata emission
    svc_helper = EnterpriseSSOService(db_session, settings=get_settings())
    meta_xml = svc_helper.build_saml_sp_metadata("acme-corp")
    assert "AssertionConsumerService" in meta_xml and "acme-corp" in meta_xml

    evil_saml = base64.b64encode(
        b'<!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><Response/>'
    ).decode("ascii")
    with pytest.raises(AppError) as exc_xxe:
        svc_helper.parse_and_validate_saml_response(
            saml_response_b64=evil_saml, expected_issuer="https://idp.example"
        )
    assert exc_xxe.value.status_code == 422

    # 3. Full API flow: configure SSO -> initiate PKCE -> policy blocks password -> audit trail
    app = create_app(get_settings().model_copy(update={"rate_limit_enabled": False}))
    tag = uuid4().hex[:8]
    owner_email = f"gov_{tag}@acme-{tag}.example"
    owner_pwd = f"GovPass!{tag}"
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as c:
        reg = await c.post(
            "/api/v1/auth/register",
            json={
                "email": owner_email,
                "full_name": "Gov Owner",
                "password": owner_pwd,
                "organization_name": f"Acme {tag}",
            },
        )
        assert reg.status_code == 201
        tok = reg.json()["access_token"]
        org_id = reg.json()["organizations"][0]["id"]
        org_slug = reg.json()["organizations"][0]["slug"]
        hdrs = {"Authorization": f"Bearer {tok}"}

        # Configure Entra ID OIDC SSO (secret encrypted at rest, never echoed)
        sso_put = await c.put(
            f"/api/v1/organizations/{org_id}/sso",
            headers=hdrs,
            json={
                "provider_type": "oidc",
                "provider_preset": "entra_id",
                "display_name": "Acme Entra ID",
                "authorization_endpoint": "https://login.microsoftonline.com/t1/oauth2/v2.0/authorize",
                "client_id": "entra-client-1",
                "client_secret": "super-secret-idp-value-9999",
                "allowed_domains": [f"acme-{tag}.example"],
                "is_enabled": True,
            },
        )
        assert sso_put.status_code == 200
        assert "super-secret-idp-value-9999" not in sso_put.text
        assert sso_put.json()["has_client_secret"] is True

        # Public email domain lookup & PKCE initiation
        lookup = await c.get(f"/api/v1/auth/sso/providers?email={owner_email}")
        assert lookup.status_code == 200 and lookup.json()["sso_available"] is True
        init_r = await c.post(f"/api/v1/auth/sso/{org_slug}/initiate", json={})
        assert init_r.status_code == 200 and init_r.json()["pkce_enabled"] is True
        assert "code_challenge_method=S256" in init_r.json()["authorization_url"]

        # Policy update: enforce SSO with NO password fallback + encrypted org AI key
        pol_put = await c.put(
            f"/api/v1/organizations/{org_id}/security-policy",
            headers=hdrs,
            json={
                "enforce_sso": True,
                "allow_password_fallback": False,
                "require_mfa_claim": True,
                "require_separation_of_duties": True,
                "org_ai_provider": "gemini",
                "org_ai_api_key": "AIzaSyOrgEncryptedKey1234567890",
            },
        )
        assert pol_put.status_code == 200
        assert "AIzaSyOrgEncryptedKey1234567890" not in pol_put.text
        assert pol_put.json()["has_org_ai_key"] is True

        # Password login must now be BLOCKED (403 SSO_REQUIRED)
        blocked = await c.post(
            "/api/v1/auth/login", json={"email": owner_email, "password": owner_pwd}
        )
        assert blocked.status_code == 403 and blocked.json()["error"]["code"] == "SSO_REQUIRED"

        # Last-owner demotion guard
        members = await c.get(f"/api/v1/organizations/{org_id}/members", headers=hdrs)
        owner_mem_id = members.json()[0]["id"]
        demote = await c.patch(
            f"/api/v1/organizations/{org_id}/members/{owner_mem_id}/role",
            headers=hdrs,
            json={"role": "viewer"},
        )
        assert demote.status_code == 409

        # Audit trail captures SSO config, policy update & blocked password login
        audit = await c.get(f"/api/v1/organizations/{org_id}/audit-events", headers=hdrs)
        assert audit.status_code == 200
        types = {ev["event_type"] for ev in audit.json()["items"]}
        assert {
            "sso_config_updated",
            "policy_updated",
            "password_login_blocked_by_sso_policy",
        }.issubset(types)
        assert UUID(org_id)
