"""Phase 13 automated tests: IaC, TLS probe, DB/Redis TLS, secrets, SSO replay, monitoring & DR."""

from __future__ import annotations

import base64
import importlib.util
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
import yaml
from app.api.v1.observability import _collect_backup_and_tls_status
from app.core.config import Settings, validate_runtime_configuration
from app.core.exceptions import AppError, AuthenticationError
from app.core.secrets import (
    audit_and_load_runtime_secrets,
    get_secret_provider_status,
    validate_required_secrets,
)
from app.database.session import (
    build_asyncpg_connect_args,
    build_redis_connection_kwargs,
    normalize_asyncpg_url,
)
from app.ops.offsite_storage import ship_backup_to_s3, write_backup_status_file
from app.services.sso import EnterpriseSSOService, verify_saml_xml_signature

REPO_ROOT = Path(__file__).resolve().parents[2]


def _load_script_module(rel_path: str, name: str):
    spec = importlib.util.spec_from_file_location(name, REPO_ROOT / rel_path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_phase13_terraform_bootstrap_oidc_ecr_frontend_and_alarms() -> None:
    """Validate Phase 13 Terraform additions: state locking, OIDC, ECR, frontend ECS & alarms."""
    bootstrap_tf = (
        REPO_ROOT / "infrastructure" / "cloud" / "terraform" / "bootstrap" / "main.tf"
    ).read_text(encoding="utf-8")
    assert bootstrap_tf.count("{") == bootstrap_tf.count("}")
    assert "aws_dynamodb_table" in bootstrap_tf
    assert "prevent_destroy = true" in bootstrap_tf
    assert "aws:SecureTransport" in bootstrap_tf

    mod_dir = REPO_ROOT / "infrastructure" / "cloud" / "terraform" / "modules" / "competex_stack"
    mod_main = (mod_dir / "main.tf").read_text(encoding="utf-8")
    assert mod_main.count("{") == mod_main.count("}")
    assert 'image_tag_mutability = "IMMUTABLE"' in mod_main
    assert "scan_on_push = true" in mod_main
    assert 'resource "aws_ecs_service" "frontend"' in mod_main
    assert 'resource "aws_ecs_task_definition" "migrate"' in mod_main
    assert '"DB_SSL_MODE", value = "require"' in mod_main
    assert '"RUN_MIGRATIONS_ON_STARTUP", value = "false"' in mod_main
    assert "aws_s3_bucket_policy" in mod_main
    assert "aws_cloudwatch_metric_alarm" in mod_main
    assert "aws_route53_record" in mod_main

    oidc_tf = (mod_dir / "github_oidc.tf").read_text(encoding="utf-8")
    assert oidc_tf.count("{") == oidc_tf.count("}")
    assert "sts:AssumeRoleWithWebIdentity" in oidc_tf
    assert "token.actions.githubusercontent.com:sub" in oidc_tf

    preflight = _load_script_module("infrastructure/cloud/aws_preflight.py", "aws_preflight")
    est_staging = preflight.estimate_monthly_cost("staging")
    est_prod = preflight.estimate_monthly_cost("production")
    assert est_staging["estimated_monthly_total_usd"] > 0
    assert est_prod["estimated_monthly_total_usd"] > est_staging["estimated_monthly_total_usd"]


def test_phase13_db_redis_tls_config_and_secrets_validation() -> None:
    """Verify asyncpg sslmode stripping, TLS SSLContext creation, Redis TLS & secret auditing."""
    clean_url, extracted = normalize_asyncpg_url(
        "postgresql+asyncpg://u:p@rds.example.com:5432/competex?sslmode=verify-full&application_name=api"
    )
    assert "sslmode=" not in clean_url
    assert "application_name=api" in clean_url
    assert extracted == "verify-full"

    base = Settings(
        _env_file=None,
        environment="production",
        jwt_secret_key="xK9#pL2$mQ7!rT5^zW8*vB3&nN6@cV4(",
        connector_secret_encryption_key="aZ8!kM3$pR9@tY2^wX5*cB7&nL4#qJ6)",
        database_url="postgresql+asyncpg://prod:strong_pass@rds:5432/competex",
        redis_url="rediss://redis:6379/0",
        cors_origins="https://app.competex.example.com",
        cookie_secure=True,
        csrf_protection_enabled=True,
        db_ssl_mode="verify-full",
    )
    ca_args = build_asyncpg_connect_args(base)
    assert ca_args["ssl"].check_hostname is True
    assert build_asyncpg_connect_args(base.model_copy(update={"db_ssl_mode": "disable"}))[
        "ssl"
    ] is (False)
    assert (
        build_asyncpg_connect_args(base.model_copy(update={"db_ssl_mode": "require"}))[
            "ssl"
        ].check_hostname
        is False
    )

    redis_kwargs = build_redis_connection_kwargs(base)
    assert redis_kwargs["ssl_cert_reqs"] == "required"
    assert redis_kwargs["retry_on_timeout"] is True

    warnings = validate_runtime_configuration(
        base.model_copy(update={"db_ssl_mode": "disable", "redis_url": "redis://plain:6379/0"})
    )
    assert any("DB_SSL_MODE" in w for w in warnings)
    assert any("rediss://" in w for w in warnings)

    status = get_secret_provider_status(base)
    assert status["db_ssl_mode"] == "verify-full"
    assert status["redis_tls_enabled"] is True

    audit = audit_and_load_runtime_secrets(base)
    assert "JWT_SECRET_KEY" in audit["present_keys"]
    assert audit["missing_required"] == []
    assert "xK9#pL2" not in json.dumps(audit)
    assert (
        validate_required_secrets(
            base, __import__("app.core.secrets", fromlist=["EnvSecretProvider"]).EnvSecretProvider()
        )["missing_required"]
        == []
    )


@pytest.mark.asyncio
async def test_phase13_saml_audience_recipient_replay_and_xmlsec_guard() -> None:
    """Verify SAML Audience, Recipient, NotBefore, atomic replay rejection & xmlsec1 fail-closed."""
    settings = Settings(
        _env_file=None,
        environment="test",
        jwt_secret_key="xK9#pL2$mQ7!rT5^zW8*vB3&nN6@cV4(",
        database_url="postgresql+asyncpg://u:p@localhost:5432/test",
        redis_url="redis://localhost:6379/0",
    )
    svc = EnterpriseSSOService(session=None, settings=settings, redis_client=None)  # type: ignore[arg-type]

    not_before = (datetime.now(UTC) - timedelta(minutes=2)).isoformat().replace("+00:00", "Z")
    not_after = (datetime.now(UTC) + timedelta(minutes=10)).isoformat().replace("+00:00", "Z")
    assertion_id = f"_assert_{uuid4().hex}"

    def _build_saml(audience: str, recipient: str) -> str:
        xml = (
            f'<samlp:Response xmlns:samlp="urn:oasis:names:tc:SAML:2.0:protocol" '
            f'xmlns:saml="urn:oasis:names:tc:SAML:2.0:assertion" ID="_resp_1">'
            f"<saml:Issuer>https://idp.example.com</saml:Issuer>"
            f'<saml:Assertion ID="{assertion_id}">'
            f"<saml:Issuer>https://idp.example.com</saml:Issuer>"
            f"<saml:Subject><saml:NameID>alice@example.com</saml:NameID>"
            f"<saml:SubjectConfirmation><saml:SubjectConfirmationData "
            f'Recipient="{recipient}"/></saml:SubjectConfirmation></saml:Subject>'
            f'<saml:Conditions NotBefore="{not_before}" NotOnOrAfter="{not_after}">'
            f"<saml:AudienceRestriction><saml:Audience>{audience}</saml:Audience>"
            f"</saml:AudienceRestriction></saml:Conditions>"
            f"</saml:Assertion></samlp:Response>"
        )
        return base64.b64encode(xml.encode("utf-8")).decode("ascii")

    good_b64 = _build_saml("https://sp.example.com/meta", "https://sp.example.com/acs")
    parsed = svc.parse_and_validate_saml_response(
        saml_response_b64=good_b64,
        expected_issuer="https://idp.example.com",
        expected_audience="https://sp.example.com/meta",
        expected_recipient="https://sp.example.com/acs",
    )
    assert parsed["assertion_id"] == assertion_id
    assert parsed["email"] == "alice@example.com"

    with pytest.raises(AuthenticationError, match="Audience"):
        svc.parse_and_validate_saml_response(
            saml_response_b64=good_b64,
            expected_issuer="https://idp.example.com",
            expected_audience="https://wrong-sp.example.com/meta",
        )
    with pytest.raises(AuthenticationError, match="Recipient"):
        svc.parse_and_validate_saml_response(
            saml_response_b64=good_b64,
            expected_issuer="https://idp.example.com",
            expected_recipient="https://wrong-sp.example.com/acs",
        )

    # First assertion consumption succeeds; replay is rejected
    org_id = uuid4()
    await svc.consume_saml_assertion_id(org_id=org_id, assertion_id=assertion_id)
    with pytest.raises(AuthenticationError, match="replay"):
        await svc.consume_saml_assertion_id(org_id=org_id, assertion_id=assertion_id)

    # When xmlsec1 binary is absent in test env, fails closed with 501 SAML_XMLSEC_REQUIRED
    with pytest.raises(AppError) as exc_info:
        verify_saml_xml_signature(
            b"<Response/>", "-----BEGIN CERTIFICATE-----\nabc\n-----END CERTIFICATE-----"
        )
    assert exc_info.value.code == "SAML_XMLSEC_REQUIRED" or exc_info.value.status_code in (401, 501)


def test_phase13_monitoring_gauges_alerts_offsite_status_and_cicd(tmp_path: Path) -> None:
    """Validate backup/TLS Prometheus gauges, 15 alert rules, 9 panels & OIDC CI/CD workflows."""
    tls_file = tmp_path / "tls.json"
    tls_file.write_text(
        json.dumps({"tls": {"days_remaining": 42.5, "tls_version": "TLSv1.3"}}),
        encoding="utf-8",
    )
    backup_dir = tmp_path / "backups"
    status_path = write_backup_status_file(
        backup_dir,
        {
            "created_at": datetime.now(UTC).isoformat(),
            "source_database": "competex",
            "size_bytes": 123456,
            "encrypted": True,
            "offsite_backend": "s3",
        },
    )
    assert status_path.exists()

    settings = Settings(
        _env_file=None,
        environment="test",
        jwt_secret_key="xK9#pL2$mQ7!rT5^zW8*vB3&nN6@cV4(",
        database_url="postgresql+asyncpg://u:p@localhost:5432/test",
        redis_url="redis://localhost:6379/0",
        backup_dir=str(backup_dir),
        tls_probe_status_file=str(tls_file),
    )
    bak_info, tls_info, gauges = _collect_backup_and_tls_status(settings)
    assert bak_info["size_bytes"] == 123456
    assert tls_info["days_remaining"] == 42.5
    assert gauges["competex_last_backup_success_timestamp_seconds"] > 0
    assert gauges["competex_tls_cert_expiry_days"] == 42.5

    alerts = yaml.safe_load(
        (REPO_ROOT / "infrastructure" / "monitoring" / "alerts.yml").read_text(encoding="utf-8")
    )
    rule_names = {r["alert"] for r in alerts["groups"][0]["rules"]}
    assert len(rule_names) == 15
    assert {
        "CompeteXApplicationDown",
        "CompeteXDbPoolExhaustion",
        "CompeteXCertificateExpiringSoon",
        "CompeteXSuspiciousSsoActivity",
    }.issubset(rule_names)

    dash = json.loads(
        (REPO_ROOT / "infrastructure" / "monitoring" / "grafana-dashboard.json").read_text(
            encoding="utf-8"
        )
    )
    assert len(dash["panels"]) == 9

    bak = tmp_path / "dummy.dump.enc"
    bak.write_bytes(b"cipher")
    s3_res = ship_backup_to_s3(
        backup_path=bak, manifest_path=None, bucket="", kms_key_id="alias/test"
    )
    assert s3_res["uploaded"] is False

    ci_yml = yaml.safe_load((REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text("utf-8"))
    assert "trivy" in json.dumps(ci_yml).lower()
    assert "terraform fmt" in json.dumps(ci_yml).lower()
    assert "20261219_0014" in json.dumps(ci_yml)

    deploy_yml = yaml.safe_load(
        (REPO_ROOT / ".github" / "workflows" / "deploy.yml").read_text("utf-8")
    )
    assert deploy_yml["permissions"]["id-token"] == "write"
    assert deploy_yml["jobs"]["deploy-production"]["environment"]["name"] == "production"
    assert "run-task" in json.dumps(deploy_yml)
    assert "prev_api" in json.dumps(deploy_yml)
    assert "tls_probe.py" in json.dumps(deploy_yml)

    tls_probe = _load_script_module("infrastructure/cloud/tls_probe.py", "tls_probe")
    with pytest.raises(ValueError, match="https://"):
        tls_probe.probe_staging_endpoint("http://insecure.example.com")
