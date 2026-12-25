"""Enterprise SSO, organization security policy, role management & audit trail endpoints."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Query, Request, Response
from fastapi.responses import RedirectResponse

from app.api.deps import CurrentUser, DbSession, RedisClient
from app.core.config import get_settings
from app.core.exceptions import AppError, AuthenticationError
from app.core.security import create_access_token
from app.core.security_middleware import _resolve_client_ip
from app.models.enterprise import OrganizationSecurityPolicy, OrganizationSSOConfig
from app.models.organization import Organization
from app.schemas.enterprise import (
    EnterpriseAuditPage,
    MemberRoleUpdate,
    SecurityPolicyRead,
    SecurityPolicyUpdate,
    SSOConfigRead,
    SSOConfigUpdate,
    SSOInitiateRequest,
    SSOInitiateResponse,
    SSOProviderLookupResponse,
)
from app.services.governance import EnterpriseGovernanceService
from app.services.sessions import SessionService, set_auth_cookies
from app.services.sso import (
    EnterpriseSSOService,
    resolve_sso_callback_base_url,
    verify_oidc_id_token,
)

sso_router = APIRouter(prefix="/auth/sso", tags=["Enterprise SSO"])
governance_router = APIRouter(prefix="/organizations", tags=["Enterprise Governance"])


def _get_settings(request: Request):
    return getattr(request.app.state, "settings", None) or get_settings()


@sso_router.get(
    "/providers",
    response_model=SSOProviderLookupResponse,
    summary="Check whether an email domain has Enterprise SSO enabled",
)
async def lookup_sso_provider(
    request: Request,
    session: DbSession,
    redis_client: RedisClient,
    email: str = Query(..., min_length=3, max_length=255),
) -> SSOProviderLookupResponse:
    svc = EnterpriseSSOService(session, settings=_get_settings(request), redis_client=redis_client)
    return SSOProviderLookupResponse(**(await svc.lookup_by_email(email)))


@sso_router.post(
    "/{org_slug}/initiate",
    response_model=SSOInitiateResponse,
    summary="Initiate OIDC/OAuth2 PKCE or SAML 2.0 SSO login",
)
async def initiate_sso(
    org_slug: str,
    payload: SSOInitiateRequest,
    request: Request,
    session: DbSession,
    redis_client: RedisClient,
) -> SSOInitiateResponse:
    svc = EnterpriseSSOService(session, settings=_get_settings(request), redis_client=redis_client)
    res = await svc.initiate_login(org_slug, redirect_after_login=payload.redirect_after_login)
    return SSOInitiateResponse(**res)


@sso_router.get(
    "/{org_slug}/callback",
    summary="OIDC/OAuth2 SSO callback with state, nonce, PKCE & JWKS validation",
)
async def sso_callback(
    org_slug: str,
    request: Request,
    session: DbSession,
    redis_client: RedisClient,
    code: str = Query(..., min_length=1),
    state: str = Query(..., min_length=1),
) -> Response:
    import httpx
    from sqlalchemy import select

    settings = _get_settings(request)
    svc = EnterpriseSSOService(session, settings=settings, redis_client=redis_client)
    state_data = await svc.consume_state(state, expected_org_slug=org_slug)

    org = (
        await session.execute(select(Organization).where(Organization.slug == org_slug))
    ).scalar_one_or_none()
    if org is None:
        raise AuthenticationError("Organization not found")
    cfg = (
        await session.execute(
            select(OrganizationSSOConfig).where(OrganizationSSOConfig.organization_id == org.id)
        )
    ).scalar_one_or_none()
    if cfg is None or not cfg.is_enabled or not cfg.token_endpoint or not cfg.jwks_uri:
        raise AppError("SSO configuration incomplete", code="SSO_INCOMPLETE", status_code=400)

    creds = svc.vault.decrypt_credentials(cfg.encrypted_client_secret)
    base_cb = resolve_sso_callback_base_url(settings)
    callback_url = f"{base_cb}/auth/sso/{org.slug}/callback"

    from app.connectors.security import validate_external_url

    await validate_external_url(cfg.token_endpoint)
    await validate_external_url(cfg.jwks_uri)

    try:
        async with httpx.AsyncClient(timeout=15.0, follow_redirects=False) as client:
            tok_resp = await client.post(
                cfg.token_endpoint,
                data={
                    "grant_type": "authorization_code",
                    "code": code,
                    "redirect_uri": callback_url,
                    "client_id": cfg.client_id or "",
                    "client_secret": creds.get("client_secret", ""),
                    "code_verifier": state_data["code_verifier"],
                },
            )
            tok_resp.raise_for_status()
            tok_json = tok_resp.json()
            jwks_resp = await client.get(cfg.jwks_uri)
            jwks_resp.raise_for_status()
            jwks_doc = jwks_resp.json()
    except Exception as exc:
        raise AppError(
            f"SSO token exchange failed: {type(exc).__name__}",
            code="SSO_TOKEN_EXCHANGE_FAILED",
            status_code=502,
        ) from exc

    id_token = tok_json.get("id_token")
    if not id_token:
        raise AuthenticationError("Identity provider did not return an id_token")

    policy = (
        await session.execute(
            select(OrganizationSecurityPolicy).where(
                OrganizationSecurityPolicy.organization_id == org.id
            )
        )
    ).scalar_one_or_none()
    claims = verify_oidc_id_token(
        id_token=id_token,
        jwks_dict=jwks_doc,
        expected_issuer=cfg.issuer_url or "",
        expected_audience=cfg.client_id or "",
        expected_nonce=state_data["nonce"],
        require_mfa_claim=bool(policy and policy.require_mfa_claim),
    )

    user = await svc.link_or_provision_user(
        org=org,
        cfg=cfg,
        issuer=str(claims["iss"]),
        subject=str(claims["sub"]),
        email=str(claims.get("email") or ""),
        email_verified=bool(claims.get("email_verified", False)),
        full_name=claims.get("name"),
    )
    access_token = create_access_token(
        user.id, extra_claims={"email": user.email, "amr": claims.get("amr")}
    )
    sess_svc = SessionService(session, settings=settings, redis_client=redis_client)
    _, refresh_tok, csrf_tok = await sess_svc.create_session(
        user_id=user.id,
        access_token=access_token,
        auth_method=cfg.provider_type,
        ip_address=_resolve_client_ip(
            request.scope, trusted_proxy_hops=settings.trusted_proxy_hops
        ),
        user_agent=request.headers.get("user-agent"),
    )
    redirect_to = state_data.get("redirect_after_login") or "/"
    resp = RedirectResponse(url=redirect_to, status_code=302)
    set_auth_cookies(
        resp,
        settings=settings,
        access_token=access_token,
        refresh_token=refresh_tok,
        csrf_token=csrf_tok,
    )
    return resp


@sso_router.get(
    "/{org_slug}/saml/metadata",
    summary="Download SAML 2.0 Service Provider EntityDescriptor XML",
)
async def saml_metadata(
    org_slug: str,
    request: Request,
    session: DbSession,
    redis_client: RedisClient,
) -> Response:
    svc = EnterpriseSSOService(session, settings=_get_settings(request), redis_client=redis_client)
    xml = svc.build_saml_sp_metadata(org_slug)
    return Response(content=xml, media_type="application/samlmetadata+xml")


@sso_router.post(
    "/{org_slug}/saml/acs",
    summary="SAML 2.0 Assertion Consumer Service endpoint (XXE-defused)",
)
async def saml_acs(
    org_slug: str,
    request: Request,
    session: DbSession,
    redis_client: RedisClient,
) -> Response:
    from urllib.parse import parse_qs

    from sqlalchemy import select

    raw_body = (await request.body()).decode("utf-8", errors="ignore")
    form_data = parse_qs(raw_body)
    saml_response_vals = form_data.get("SAMLResponse") or []
    if not saml_response_vals or not saml_response_vals[0].strip():
        raise AuthenticationError("Missing SAMLResponse form field")
    SAMLResponse = saml_response_vals[0].strip()
    RelayState = (form_data.get("RelayState") or [""])[0].strip()

    settings = _get_settings(request)
    svc = EnterpriseSSOService(session, settings=settings, redis_client=redis_client)
    if RelayState:
        await svc.consume_state(RelayState, expected_org_slug=org_slug)
    org = (
        await session.execute(select(Organization).where(Organization.slug == org_slug))
    ).scalar_one_or_none()
    if org is None:
        raise AuthenticationError("Organization not found")
    cfg = (
        await session.execute(
            select(OrganizationSSOConfig).where(OrganizationSSOConfig.organization_id == org.id)
        )
    ).scalar_one_or_none()
    if cfg is None or not cfg.is_enabled or not cfg.saml_entity_id:
        raise AppError("SAML SSO is not configured", code="SAML_INCOMPLETE", status_code=400)
    base_cb = resolve_sso_callback_base_url(settings)
    expected_audience = cfg.saml_sp_entity_id or f"{base_cb}/auth/sso/{org_slug}/saml/metadata"
    expected_recipient = f"{base_cb}/auth/sso/{org_slug}/saml/acs"
    require_sig = settings.environment in ("staging", "production")
    parsed = svc.parse_and_validate_saml_response(
        saml_response_b64=SAMLResponse,
        expected_issuer=cfg.saml_entity_id,
        expected_audience=expected_audience,
        expected_recipient=expected_recipient,
        expected_destination=expected_recipient,
        verify_signature=require_sig,
        idp_certificate_pem=cfg.saml_idp_certificate_pem,
    )
    await svc.consume_saml_assertion_id(org_id=org.id, assertion_id=parsed["assertion_id"])
    user = await svc.link_or_provision_user(
        org=org,
        cfg=cfg,
        issuer=parsed["issuer"],
        subject=parsed["email"],
        email=parsed["email"],
        email_verified=True,
        full_name=None,
    )
    access_token = create_access_token(user.id, extra_claims={"email": user.email})
    sess_svc = SessionService(session, settings=settings, redis_client=redis_client)
    _, refresh_tok, csrf_tok = await sess_svc.create_session(
        user_id=user.id,
        access_token=access_token,
        auth_method="saml",
        ip_address=_resolve_client_ip(
            request.scope, trusted_proxy_hops=settings.trusted_proxy_hops
        ),
        user_agent=request.headers.get("user-agent"),
    )
    resp = RedirectResponse(url="/", status_code=302)
    set_auth_cookies(
        resp,
        settings=settings,
        access_token=access_token,
        refresh_token=refresh_tok,
        csrf_token=csrf_tok,
    )
    return resp


@governance_router.get(
    "/{organization_id}/sso",
    response_model=SSOConfigRead | None,
    summary="Read organization SSO configuration (secrets masked)",
)
async def get_org_sso(
    organization_id: UUID,
    request: Request,
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
) -> SSOConfigRead | None:
    svc = EnterpriseSSOService(session, settings=_get_settings(request), redis_client=redis_client)
    return await svc.get_config(current_user, organization_id)


@governance_router.put(
    "/{organization_id}/sso",
    response_model=SSOConfigRead,
    summary="Create or update organization SSO configuration",
)
async def update_org_sso(
    organization_id: UUID,
    payload: SSOConfigUpdate,
    request: Request,
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
) -> SSOConfigRead:
    svc = EnterpriseSSOService(session, settings=_get_settings(request), redis_client=redis_client)
    return await svc.upsert_config(current_user, organization_id, payload)


@governance_router.post(
    "/{organization_id}/sso/discover",
    response_model=SSOConfigRead,
    summary="Fetch OIDC discovery metadata via SSRF firewall",
)
async def discover_org_sso(
    organization_id: UUID,
    request: Request,
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
) -> SSOConfigRead:
    svc = EnterpriseSSOService(session, settings=_get_settings(request), redis_client=redis_client)
    return await svc.run_discovery(current_user, organization_id)


@governance_router.get(
    "/{organization_id}/security-policy",
    response_model=SecurityPolicyRead,
    summary="Get organization enterprise security & governance policy",
)
async def get_security_policy(
    organization_id: UUID,
    request: Request,
    current_user: CurrentUser,
    session: DbSession,
) -> SecurityPolicyRead:
    return await EnterpriseGovernanceService(
        session, settings=_get_settings(request)
    ).get_security_policy(current_user, organization_id)


@governance_router.put(
    "/{organization_id}/security-policy",
    response_model=SecurityPolicyRead,
    summary="Update organization enterprise security & governance policy",
)
async def update_security_policy(
    organization_id: UUID,
    payload: SecurityPolicyUpdate,
    request: Request,
    current_user: CurrentUser,
    session: DbSession,
) -> SecurityPolicyRead:
    settings = _get_settings(request)
    return await EnterpriseGovernanceService(session, settings=settings).update_security_policy(
        current_user,
        organization_id,
        payload,
        ip_address=_resolve_client_ip(
            request.scope, trusted_proxy_hops=settings.trusted_proxy_hops
        ),
    )


@governance_router.patch(
    "/{organization_id}/members/{member_id}/role",
    summary="Update an organization member's enterprise RBAC role",
)
async def update_member_role(
    organization_id: UUID,
    member_id: UUID,
    payload: MemberRoleUpdate,
    request: Request,
    current_user: CurrentUser,
    session: DbSession,
) -> dict[str, str]:
    settings = _get_settings(request)
    return await EnterpriseGovernanceService(session, settings=settings).update_member_role(
        current_user,
        organization_id,
        member_id,
        payload,
        ip_address=_resolve_client_ip(
            request.scope, trusted_proxy_hops=settings.trusted_proxy_hops
        ),
    )


@governance_router.get(
    "/{organization_id}/audit-events",
    response_model=EnterpriseAuditPage,
    summary="List paginated enterprise administrative & security audit events",
)
async def list_audit_events(
    organization_id: UUID,
    request: Request,
    current_user: CurrentUser,
    session: DbSession,
    event_type: str | None = Query(default=None),
    outcome: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> EnterpriseAuditPage:
    return await EnterpriseGovernanceService(
        session, settings=_get_settings(request)
    ).list_audit_events(
        current_user,
        organization_id,
        event_type=event_type,
        outcome=outcome,
        limit=limit,
        offset=offset,
    )
