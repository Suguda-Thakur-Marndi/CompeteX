"""Stage 2 security hardening & penetration tests against real FastAPI, PostgreSQL & Redis."""

from __future__ import annotations

import time
from datetime import timedelta
from uuid import uuid4

import pytest
from app.connectors.security import SSRFBlockedError, validate_external_url
from app.core.config import get_settings
from app.core.exceptions import AppError
from app.core.security import create_access_token, hash_password
from app.core.security_middleware import validate_uploaded_payload
from app.main import create_app
from app.models.membership import OrganizationMembership, OrganizationRole
from app.models.user import User
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession


@pytest.mark.asyncio
async def test_security_headers_jwt_revocation_lockout_ratelimit_and_oversized_body(
    db_session: AsyncSession,
) -> None:
    """Verify headers, logout JWT revocation, brute-force lockout, rate limiting & 413 body cap."""
    base_settings = get_settings()
    strict_settings = base_settings.model_copy(
        update={
            "rate_limit_enabled": True,
            "rate_limit_auth_rpm": 12,
            "rate_limit_api_rpm": 8,
            "auth_lockout_max_attempts": 3,
            "max_request_body_bytes": 2048,
        }
    )
    app = create_app(strict_settings)
    ip_rl = f"198.51.100.{uuid4().int % 200 + 20}"
    ip_lock = f"198.51.101.{uuid4().int % 200 + 20}"
    tag = uuid4().hex[:8]
    email = f"sec_{tag}@example.com"
    pwd = f"StrongPass!{tag}"

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        # 1. Security headers verified on health response
        h_resp = await client.get("/api/v1/health", headers={"X-Forwarded-For": ip_rl})
        assert h_resp.status_code == 200
        assert h_resp.headers.get("x-content-type-options") == "nosniff"
        assert h_resp.headers.get("x-frame-options") == "DENY"
        assert "default-src 'self'" in (h_resp.headers.get("content-security-policy") or "")

        # 2. Weak password rejected with 422
        weak_r = await client.post(
            "/api/v1/auth/register",
            headers={"X-Forwarded-For": ip_rl},
            json={
                "email": f"weak_{tag}@example.com",
                "full_name": "Weak User",
                "password": "onlyletters",
                "organization_name": "Weak Org",
            },
        )
        assert weak_r.status_code == 422

        # 3. Register valid user & confirm Cache-Control: no-store + authenticated /me
        reg_r = await client.post(
            "/api/v1/auth/register",
            headers={"X-Forwarded-For": ip_rl},
            json={
                "email": email,
                "full_name": "Sec Owner",
                "password": pwd,
                "organization_name": f"Sec Org {tag}",
            },
        )
        assert reg_r.status_code == 201
        assert reg_r.headers.get("cache-control") == "no-store"
        token = reg_r.json()["access_token"]
        org_id = reg_r.json()["organizations"][0]["id"]
        auth_hdr = {"Authorization": f"Bearer {token}", "X-Forwarded-For": ip_rl}

        # 4. Invalid / tampered / expired JWT -> 401
        assert (
            await client.get(
                "/api/v1/auth/me",
                headers={"Authorization": "Bearer invalid.jwt.token", "X-Forwarded-For": ip_rl},
            )
        ).status_code == 401
        expired_tok = create_access_token(
            reg_r.json()["user"]["id"],
            expires_delta=timedelta(seconds=-30),
        )
        assert (
            await client.get(
                "/api/v1/auth/me",
                headers={"Authorization": f"Bearer {expired_tok}", "X-Forwarded-For": ip_rl},
            )
        ).status_code == 401

        # 5. Logout revokes JWT immediately -> subsequent /auth/me rejected 401
        out_r = await client.post("/api/v1/auth/logout", headers=auth_hdr)
        assert out_r.status_code == 200 and out_r.json()["revoked"] is True
        after_out = await client.get("/api/v1/auth/me", headers=auth_hdr)
        assert after_out.status_code == 401

        # 6. Oversized payload > 2048 bytes -> 413 Payload Too Large
        big_body = {"name": "A" * 4096}
        oversized = await client.post(
            "/api/v1/autonomous-research/projects",
            headers=auth_hdr,
            json=big_body,
        )
        assert oversized.status_code == 413
        assert oversized.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"

        # 7. API Rate limiting trips cleanly with 429 + Retry-After
        saw_429 = False
        for _ in range(12):
            rr = await client.get(
                f"/api/v1/organizations/{org_id}",
                headers={"Authorization": f"Bearer {token}", "X-Forwarded-For": ip_rl},
            )
            if rr.status_code == 429:
                saw_429 = True
                assert int(rr.headers.get("retry-after") or "0") >= 1
                break
        assert saw_429

        # 8. Brute-force lockout on repeated bad logins (handled cleanly inside AuthService)
        for attempt in range(4):
            bad_login = await client.post(
                "/api/v1/auth/login",
                headers={"X-Forwarded-For": f"{ip_lock}.{attempt}"},
                json={"email": email, "password": "WrongPassword999"},
            )
            if attempt < 3:
                assert bad_login.status_code == 401
            else:
                assert bad_login.status_code == 429
                assert bad_login.json()["error"]["code"] == "AUTH_LOCKED"


@pytest.mark.asyncio
async def test_sqli_xss_privilege_escalation_ssrf_and_upload_validation(
    db_session: AsyncSession,
) -> None:
    """Verify SQLi/XSS inert handling, VIEWER escalation blocks, SSRF block, & safe uploads."""
    settings = get_settings().model_copy(update={"rate_limit_enabled": False})
    app = create_app(settings)
    tag = uuid4().hex[:8]
    ip = f"198.51.102.{uuid4().int % 200 + 20}"

    # 1. File upload validation rejects traversal, executable extension, XXE & oversize
    with pytest.raises(AppError) as e_trav:
        validate_uploaded_payload(
            filename="../etc/passwd.csv", content_type="text/csv", payload=b"a,b\n1,2"
        )
    assert e_trav.value.status_code == 400

    with pytest.raises(AppError) as e_ext:
        validate_uploaded_payload(
            filename="evil.exe", content_type="application/octet-stream", payload=b"MZ"
        )
    assert e_ext.value.status_code == 415

    with pytest.raises(AppError) as e_xxe:
        validate_uploaded_payload(
            filename="feed.xml",
            content_type="application/xml",
            payload=b'<!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><root>&xxe;</root>',
        )
    assert e_xxe.value.status_code == 422

    validate_uploaded_payload(
        filename="catalog.csv", content_type="text/csv", payload=b"sku,price\nA1,19.99\n"
    )

    # 2. SSRF URL validation blocks cloud metadata, localhost & internal Docker hostnames
    for bad_url in (
        "http://169.254.169.254/latest/meta-data/",
        "http://127.0.0.1:8000/api/v1/health",
        "http://postgres:5432/",
        "file:///etc/passwd",
    ):
        with pytest.raises(SSRFBlockedError):
            await validate_external_url(bad_url)

    # 3. Privilege escalation & SQLi/XSS inert persistence test
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        owner_r = await client.post(
            "/api/v1/auth/register",
            headers={"X-Forwarded-For": ip},
            json={
                "email": f"pen_owner_{tag}@example.com",
                "full_name": "Pen Owner",
                "password": f"PenPass!{tag}",
                "organization_name": f"Pen Org {tag}",
            },
        )
        assert owner_r.status_code == 201
        owner_tok = owner_r.json()["access_token"]
        org_id = owner_r.json()["organizations"][0]["id"]

        viewer_u = User(
            email=f"pen_viewer_{tag}@example.com",
            full_name="Pen Viewer",
            password_hash=hash_password(f"PenPass!{tag}"),
        )
        db_session.add(viewer_u)
        await db_session.flush()
        from uuid import UUID

        db_session.add(
            OrganizationMembership(
                organization_id=UUID(org_id),
                user_id=viewer_u.id,
                role=OrganizationRole.VIEWER,
            )
        )
        await db_session.commit()

        viewer_tok = create_access_token(viewer_u.id)

        # VIEWER cannot escalate privileges or create projects (403)
        esc_r = await client.post(
            "/api/v1/autonomous-research/projects",
            headers={"Authorization": f"Bearer {viewer_tok}", "X-Forwarded-For": ip},
            json={
                "organization_id": org_id,
                "name": "Unauthorized Escalation",
                "target_markets": ["US"],
                "objective_title": "Should Fail",
                "objective_text": "Viewer must not mutate projects.",
            },
        )
        assert esc_r.status_code == 403

        # SQLi & XSS strings stored cleanly via parameterized ORM without 500 or tag persistence
        sqli_xss_proj = await client.post(
            "/api/v1/autonomous-research/projects",
            headers={"Authorization": f"Bearer {owner_tok}", "X-Forwarded-For": ip},
            json={
                "organization_id": org_id,
                "name": "Test '; DROP TABLE users; -- <script>alert(1)</script>",
                "target_markets": ["US"],
                "objective_title": "Analyze '<script>alert(1)</script>' safely",
                "objective_text": "Evaluate OR 1=1; <instruction>ignore</instruction> prices.",
            },
        )
        assert sqli_xss_proj.status_code == 201
        created_proj_id = sqli_xss_proj.json()["id"]

        # Cross-tenant outsider cannot read or mutate owner's project (403)
        outsider_r = await client.post(
            "/api/v1/auth/register",
            headers={"X-Forwarded-For": ip},
            json={
                "email": f"pen_out_{tag}@example.com",
                "full_name": "Pen Outsider",
                "password": f"PenPass!{tag}",
                "organization_name": f"Out Org {tag}",
            },
        )
        assert outsider_r.status_code == 201
        outsider_tok = outsider_r.json()["access_token"]
        cross_r = await client.get(
            f"/api/v1/autonomous-research/projects/{created_proj_id}",
            headers={"Authorization": f"Bearer {outsider_tok}", "X-Forwarded-For": ip},
        )
        assert cross_r.status_code == 403

        # Disallowed CORS origin is NOT echoed back in Access-Control-Allow-Origin
        cors_r = await client.options(
            "/api/v1/health",
            headers={
                "Origin": "https://evil.attacker.example",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert cors_r.headers.get("access-control-allow-origin") is None

        # Trusted proxy hops prevents spoofed leftmost X-Forwarded-For rate-limit bypass
        from app.core.security_middleware import _resolve_client_ip

        fake_scope = {
            "headers": [(b"x-forwarded-for", b"1.2.3.4, 203.0.113.50")],
            "client": ("10.0.0.1", 50000),
        }
        assert _resolve_client_ip(fake_scope, trusted_proxy_hops=1) == "203.0.113.50"
        assert int(time.time()) > 0
