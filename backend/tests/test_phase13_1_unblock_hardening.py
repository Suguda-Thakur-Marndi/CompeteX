"""Phase 13.1 tests: ECS execution IAM, immutable rollout, SAML Destination & preflight JSON."""

from __future__ import annotations

import base64
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import yaml
from app.core.config import Settings, validate_runtime_configuration
from app.core.exceptions import AppError, AuthenticationError
from app.services.sso import EnterpriseSSOService, resolve_sso_callback_base_url

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_phase13_1_ecs_execution_secrets_iam_and_immutable_deploy_rollout() -> None:
    """Verify ECS execution role pulls secrets & deploy.yml registers immutable task defs."""
    main_tf = (
        REPO_ROOT
        / "infrastructure"
        / "cloud"
        / "terraform"
        / "modules"
        / "competex_stack"
        / "main.tf"
    ).read_text(encoding="utf-8")
    assert main_tf.count("{") == main_tf.count("}")
    assert 'resource "aws_iam_role_policy" "ecs_execution_secrets"' in main_tf
    assert "role = aws_iam_role.ecs_execution.id" in main_tf
    assert "secretsmanager:GetSecretValue" in main_tf

    deploy_yml = (REPO_ROOT / ".github" / "workflows" / "deploy.yml").read_text(encoding="utf-8")
    parsed_deploy = yaml.safe_load(deploy_yml)
    assert parsed_deploy["permissions"]["id-token"] == "write"
    assert "register-task-definition" in deploy_yml
    assert ".containerDefinitions[0].image = $IMG" in deploy_yml
    assert '--task-definition "$NEW_API"' in deploy_yml
    assert '--task-definition "$NEW_WORKER"' in deploy_yml
    assert '--task-definition "$NEW_WEB"' in deploy_yml


def test_phase13_1_saml_destination_validation() -> None:
    """Reject SAML Responses whose Destination attribute does not match our ACS URL."""
    settings = Settings(
        _env_file=None,
        environment="test",
        jwt_secret_key="xK9#pL2$mQ7!rT5^zW8*vB3&nN6@cV4(",
        database_url="postgresql+asyncpg://u:p@localhost:5432/test",
        redis_url="redis://localhost:6379/0",
    )
    svc = EnterpriseSSOService(session=None, settings=settings, redis_client=None)  # type: ignore[arg-type]
    now = datetime.now(UTC)
    nb = (now - timedelta(minutes=2)).isoformat().replace("+00:00", "Z")
    na = (now + timedelta(minutes=10)).isoformat().replace("+00:00", "Z")
    acs = "https://staging.example.com/api/v1/auth/sso/acme/saml/acs"

    def make_b64(destination: str) -> str:
        xml = (
            f'<samlp:Response xmlns:samlp="urn:oasis:names:tc:SAML:2.0:protocol" '
            f'xmlns:saml="urn:oasis:names:tc:SAML:2.0:assertion" '
            f'ID="_r1" Destination="{destination}">'
            f"<saml:Issuer>https://idp.example.com</saml:Issuer>"
            f'<saml:Assertion ID="_a1"><saml:Issuer>https://idp.example.com</saml:Issuer>'
            f"<saml:Subject><saml:NameID>user@acme.com</saml:NameID></saml:Subject>"
            f'<saml:Conditions NotBefore="{nb}" NotOnOrAfter="{na}"/>'
            f"</saml:Assertion></samlp:Response>"
        )
        return base64.b64encode(xml.encode("utf-8")).decode("ascii")

    ok = svc.parse_and_validate_saml_response(
        saml_response_b64=make_b64(acs),
        expected_issuer="https://idp.example.com",
        expected_destination=acs,
    )
    assert ok["email"] == "user@acme.com"

    with pytest.raises(AuthenticationError, match="Destination"):
        svc.parse_and_validate_saml_response(
            saml_response_b64=make_b64("https://evil.example.com/saml/acs"),
            expected_issuer="https://idp.example.com",
            expected_destination=acs,
        )


def test_phase13_1_preflight_json_and_cost_estimate_valid() -> None:
    """Validate machine-readable Phase 13.1 preflight report & staging cost estimate."""
    pf_path = REPO_ROOT / "infrastructure" / "cloud" / "phase13_1_preflight.json"
    cost_path = REPO_ROOT / "infrastructure" / "cloud" / "staging_cost_estimate.md"
    assert pf_path.exists()
    assert cost_path.exists()

    data = json.loads(pf_path.read_text(encoding="utf-8"))
    allowed_statuses = {"READY", "MISSING", "INVALID", "BLOCKED"}
    assert data["phase"] == "13.1"
    assert len(data["prerequisites"]) >= 15
    for item in data["prerequisites"]:
        assert item["status"] in allowed_statuses
    assert data["summary"]["live_staging_unblocked"] is False
    cost_text = cost_path.read_text(encoding="utf-8")
    assert "198.00" in cost_text
    assert "terraform destroy" in cost_text


def test_phase13_activation_aws_budgets_guardrail_opt_in() -> None:
    """Verify optional AWS Budgets defines $250 cap at 50/80/100% with no fake email."""
    budgets_tf = (
        REPO_ROOT
        / "infrastructure"
        / "cloud"
        / "terraform"
        / "modules"
        / "competex_stack"
        / "budgets.tf"
    ).read_text(encoding="utf-8")
    assert budgets_tf.count("{") == budgets_tf.count("}")
    assert 'var.budget_alert_email != ""' in budgets_tf
    assert "@" not in budgets_tf
    assert 'format("user:Environment$%s", var.environment)' in budgets_tf
    for pct in ("threshold                  = 50", "threshold                  = 80"):
        assert pct in budgets_tf
    assert "threshold                  = 100" in budgets_tf
    staging_tf = (
        REPO_ROOT
        / "infrastructure"
        / "cloud"
        / "terraform"
        / "environments"
        / "staging"
        / "main.tf"
    ).read_text(encoding="utf-8")
    assert "monthly_budget_limit_usd    = 250" in staging_tf
    prod_tf = (
        REPO_ROOT
        / "infrastructure"
        / "cloud"
        / "terraform"
        / "environments"
        / "production"
        / "main.tf"
    ).read_text(encoding="utf-8")
    assert "monthly_budget_limit_usd    = 1200" in prod_tf


def test_phase13_complete_saml_xsw_rejects_duplicate_assertion() -> None:
    """Reject XML Signature Wrapping payloads containing duplicate Assertions or wrapped Nodes."""
    settings = Settings(
        _env_file=None,
        environment="test",
        jwt_secret_key="xK9#pL2$mQ7!rT5^zW8*vB3&nN6@cV4(",
        database_url="postgresql+asyncpg://u:p@localhost:5432/test",
        redis_url="redis://localhost:6379/0",
    )
    svc = EnterpriseSSOService(session=None, settings=settings, redis_client=None)  # type: ignore[arg-type]
    now = datetime.now(UTC)
    na = (now + timedelta(minutes=10)).isoformat().replace("+00:00", "Z")
    xsw_xml = (
        '<samlp:Response xmlns:samlp="urn:oasis:names:tc:SAML:2.0:protocol" '
        'xmlns:saml="urn:oasis:names:tc:SAML:2.0:assertion" ID="_r1">'
        "<saml:Issuer>https://idp.example.com</saml:Issuer>"
        '<saml:Assertion ID="_evil"><saml:Issuer>https://idp.example.com</saml:Issuer>'
        "<saml:Subject><saml:NameID>attacker@evil.com</saml:NameID></saml:Subject>"
        f'<saml:Conditions NotOnOrAfter="{na}"/></saml:Assertion>'
        '<saml:Assertion ID="_real"><saml:Issuer>https://idp.example.com</saml:Issuer>'
        "<saml:Subject><saml:NameID>user@acme.com</saml:NameID></saml:Subject>"
        f'<saml:Conditions NotOnOrAfter="{na}"/></saml:Assertion>'
        "</samlp:Response>"
    )
    with pytest.raises(AuthenticationError, match="exactly one direct-child Assertion"):
        svc.parse_and_validate_saml_response(
            saml_response_b64=base64.b64encode(xsw_xml.encode("utf-8")).decode("ascii"),
            expected_issuer="https://idp.example.com",
        )


def test_phase13_final_nginx_hsts_terraform_validations_and_ci_monitoring() -> None:
    """Verify conditional HSTS in Nginx, Terraform validations/outputs & CI monitoring compose."""
    nginx_conf = (REPO_ROOT / "infrastructure" / "nginx" / "nginx.conf").read_text(encoding="utf-8")
    assert "map $http_x_forwarded_proto $competex_hsts_header" in nginx_conf
    assert "add_header Strict-Transport-Security $competex_hsts_header always;" in nginx_conf

    vars_tf = (
        REPO_ROOT
        / "infrastructure"
        / "cloud"
        / "terraform"
        / "modules"
        / "competex_stack"
        / "variables.tf"
    ).read_text(encoding="utf-8")
    assert vars_tf.count("{") == vars_tf.count("}")
    assert "var.monthly_budget_limit_usd > 0" in vars_tf
    assert 'var.budget_alert_email == ""' in vars_tf

    staging_tf = (
        REPO_ROOT
        / "infrastructure"
        / "cloud"
        / "terraform"
        / "environments"
        / "staging"
        / "main.tf"
    ).read_text(encoding="utf-8")
    for var_name in (
        "route53_zone_id",
        "github_repository",
        "create_github_oidc_provider",
        "github_oidc_provider_arn",
        "alert_sns_topic_arn",
    ):
        assert var_name in staging_tf

    outputs_tf = (
        REPO_ROOT
        / "infrastructure"
        / "cloud"
        / "terraform"
        / "modules"
        / "competex_stack"
        / "outputs.tf"
    ).read_text(encoding="utf-8")
    assert 'output "budget_configured"' in outputs_tf
    assert 'output "budget_name"' in outputs_tf

    mod_main = (
        REPO_ROOT
        / "infrastructure"
        / "cloud"
        / "terraform"
        / "modules"
        / "competex_stack"
        / "main.tf"
    ).read_text(encoding="utf-8")
    assert "filter {}" in mod_main

    ci_raw = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "docker-compose.monitoring.yml config -q" in ci_raw


@pytest.mark.asyncio
async def test_phase13_final_sso_callback_fail_closed_atomic_state_and_saml_status() -> None:
    """Verify no localhost SSO fallback in strict envs, atomic getdel & SAML StatusCode check."""
    base = Settings(
        _env_file=None,
        environment="staging",
        jwt_secret_key="xK9#pL2$mQ7!rT5^zW8*vB3&nN6@cV4(",
        database_url="postgresql+asyncpg://u:p@rds.internal:5432/competex",
        redis_url="rediss://redis.internal:6379/0",
        cors_origins="https://staging.example.com",
        cookie_secure=True,
        sso_callback_base_url=None,
    )
    with pytest.raises(AppError) as exc_missing:
        resolve_sso_callback_base_url(base)
    assert exc_missing.value.code == "SSO_MISCONFIGURED"

    for bad_url in ("http://staging.example.com/api/v1", "https://localhost:8000/api/v1"):
        with pytest.raises(AppError) as exc_bad:
            resolve_sso_callback_base_url(
                base.model_copy(update={"sso_callback_base_url": bad_url})
            )
        assert exc_bad.value.code == "SSO_MISCONFIGURED"

    assert (
        resolve_sso_callback_base_url(
            base.model_copy(update={"sso_callback_base_url": "https://staging.example.com/api/v1/"})
        )
        == "https://staging.example.com/api/v1"
    )
    warnings = validate_runtime_configuration(base)
    assert any("SSO_CALLBACK_BASE_URL" in w for w in warnings)

    # Atomic GETDEL on Redis prevents concurrent OAuth/OIDC state replay
    class _FakeAtomicRedis:
        def __init__(self) -> None:
            self.store = {"competex:sso_state:st1": json.dumps({"org_slug": "acme", "nonce": "n1"})}
            self.getdel_called = False

        async def getdel(self, key: str) -> str | None:
            self.getdel_called = True
            return self.store.pop(key, None)

    fake_rc = _FakeAtomicRedis()
    svc = EnterpriseSSOService(session=None, settings=base, redis_client=fake_rc)  # type: ignore[arg-type]
    data = await svc.consume_state("st1", expected_org_slug="acme")
    assert fake_rc.getdel_called is True and data["nonce"] == "n1"
    with pytest.raises(AuthenticationError, match="Invalid or expired"):
        await svc.consume_state("st1", expected_org_slug="acme")

    # SAML StatusCode != Success rejected
    now = datetime.now(UTC)
    na = (now + timedelta(minutes=10)).isoformat().replace("+00:00", "Z")
    fail_xml = (
        '<samlp:Response xmlns:samlp="urn:oasis:names:tc:SAML:2.0:protocol" '
        'xmlns:saml="urn:oasis:names:tc:SAML:2.0:assertion" ID="_r1">'
        "<saml:Issuer>https://idp.example.com</saml:Issuer>"
        "<samlp:Status>"
        '<samlp:StatusCode Value="urn:oasis:names:tc:SAML:2.0:status:AuthnFailed"/>'
        "</samlp:Status>"
        '<saml:Assertion ID="_a1"><saml:Issuer>https://idp.example.com</saml:Issuer>'
        "<saml:Subject><saml:NameID>user@acme.com</saml:NameID></saml:Subject>"
        f'<saml:Conditions NotOnOrAfter="{na}"/></saml:Assertion></samlp:Response>'
    )
    with pytest.raises(AuthenticationError, match="not Success"):
        svc.parse_and_validate_saml_response(
            saml_response_b64=base64.b64encode(fail_xml.encode("utf-8")).decode("ascii"),
            expected_issuer="https://idp.example.com",
        )

    # Nested XML inside NameID rejected
    nested_xml = (
        '<samlp:Response xmlns:samlp="urn:oasis:names:tc:SAML:2.0:protocol" '
        'xmlns:saml="urn:oasis:names:tc:SAML:2.0:assertion" ID="_r2">'
        "<saml:Issuer>https://idp.example.com</saml:Issuer>"
        '<saml:Assertion ID="_a2"><saml:Issuer>https://idp.example.com</saml:Issuer>'
        "<saml:Subject><saml:NameID>admin<x/>@acme.com</saml:NameID></saml:Subject>"
        f'<saml:Conditions NotOnOrAfter="{na}"/></saml:Assertion></samlp:Response>'
    )
    with pytest.raises(AuthenticationError, match="exactly one NameID"):
        svc.parse_and_validate_saml_response(
            saml_response_b64=base64.b64encode(nested_xml.encode("utf-8")).decode("ascii"),
            expected_issuer="https://idp.example.com",
        )
