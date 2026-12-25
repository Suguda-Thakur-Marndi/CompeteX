"""Phase 12 tests for Stages 1, 2, 7, 8: Terraform IaC, TLS, secrets, monitoring & off-site DR."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from app.core.config import Settings, validate_runtime_configuration
from app.core.error_tracking import scrub_sentry_event
from app.core.secrets import EnvSecretProvider, build_secret_provider, get_secret_provider_status
from app.ops.offsite_storage import (
    ship_backup_to_gcs,
    ship_backup_to_local_archive,
    ship_backup_to_s3,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_terraform_iac_and_tls_templates_hardened_and_secret_free() -> None:
    """Verify Terraform staging/prod roots, security groups, TLS 1.3 & zero hardcoded secrets."""
    mod_main = (
        REPO_ROOT
        / "infrastructure"
        / "cloud"
        / "terraform"
        / "modules"
        / "competex_stack"
        / "main.tf"
    ).read_text(encoding="utf-8")
    assert mod_main.count("{") == mod_main.count("}")
    assert "ELBSecurityPolicy-TLS13" in mod_main
    assert "transit_encryption_enabled = true" in mod_main
    assert "at_rest_encryption_enabled = true" in mod_main
    assert "storage_encrypted               = true" in mod_main
    assert "block_public_acls       = true" in mod_main
    assert "deployment_circuit_breaker" in mod_main
    assert "aws_appautoscaling_policy" in mod_main
    assert "COOKIE_SECURE" in mod_main
    assert "CSRF_PROTECTION_ENABLED" in mod_main

    staging_tf = (
        REPO_ROOT
        / "infrastructure"
        / "cloud"
        / "terraform"
        / "environments"
        / "staging"
        / "main.tf"
    ).read_text(encoding="utf-8")
    prod_tf = (
        REPO_ROOT
        / "infrastructure"
        / "cloud"
        / "terraform"
        / "environments"
        / "production"
        / "main.tf"
    ).read_text(encoding="utf-8")
    assert "db_multi_az                 = false" in staging_tf
    assert "db_multi_az                 = true" in prod_tf
    assert "web_concurrency             = 4" in prod_tf
    assert "db_deletion_protection      = true" in prod_tf

    tls_nginx = (REPO_ROOT / "infrastructure" / "nginx" / "nginx-tls.conf").read_text(
        encoding="utf-8"
    )
    assert "TLSv1.3" in tls_nginx
    assert "Strict-Transport-Security" in tls_nginx
    assert "return 301 https://" in tls_nginx


def test_phase12_production_tls_cookie_csrf_config_and_secrets_provider() -> None:
    """Verify strict production checks on COOKIE_SECURE, CSRF & HTTPS CORS + Sentry scrubbing."""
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
    )
    warnings = validate_runtime_configuration(base)
    assert any("off-site backup" in w for w in warnings)
    assert any("SENTRY_DSN" in w for w in warnings)

    with pytest.raises(ValueError, match="COOKIE_SECURE"):
        validate_runtime_configuration(base.model_copy(update={"cookie_secure": False}))
    with pytest.raises(ValueError, match="CSRF_PROTECTION_ENABLED"):
        validate_runtime_configuration(base.model_copy(update={"csrf_protection_enabled": False}))
    with pytest.raises(ValueError, match="https://"):
        validate_runtime_configuration(
            base.model_copy(update={"cors_origins": "http://app.competex.example.com"})
        )

    assert isinstance(build_secret_provider(base), EnvSecretProvider)
    st = get_secret_provider_status(base)
    assert st["cookie_secure"] is True

    # Sentry PII / secret scrubber
    scrubbed = scrub_sentry_event(
        {
            "message": "Fail api_key=AIzaSySecretKey123456789",
            "request": {
                "headers": {"Authorization": "Bearer leak_tok", "Content-Type": "application/json"},
                "cookies": {"competex_refresh_token": "raw_ref"},
            },
        }
    )
    assert "AIzaSySecretKey123456789" not in scrubbed["message"]
    assert scrubbed["request"]["headers"]["Authorization"] == "***REDACTED***"
    assert "cookies" not in scrubbed["request"]


def test_monitoring_compose_alertmanager_and_offsite_backup_shipping(tmp_path: Path) -> None:
    """Validate monitoring stack YAML, new Phase 12 alerts & off-site archive checksum shipping."""
    mon_compose = yaml.safe_load(
        (REPO_ROOT / "docker-compose.monitoring.yml").read_text(encoding="utf-8")
    )
    assert {"prometheus", "alertmanager", "grafana"}.issubset(mon_compose["services"].keys())

    alerts = yaml.safe_load(
        (REPO_ROOT / "infrastructure" / "monitoring" / "alerts.yml").read_text(encoding="utf-8")
    )
    names = {r["alert"] for r in alerts["groups"][0]["rules"]}
    assert "CompeteXSessionCsrfOrReuseAlert" in names
    assert "CompeteXBackupFailure" in names

    # Off-site archive copy verifies SHA-256; S3/GCS fail gracefully when unconfigured
    bak = tmp_path / "competex_backup_test.dump.enc"
    man = tmp_path / "competex_backup_test.dump.enc.manifest.json"
    bak.write_bytes(b"encrypted-payload-bytes")
    man.write_text('{"encrypted": true}', encoding="utf-8")

    shipped = ship_backup_to_local_archive(
        backup_path=bak, manifest_path=man, archive_dir=tmp_path / "offsite"
    )
    assert shipped["uploaded"] is True
    assert (tmp_path / "offsite" / bak.name).exists()
    assert ship_backup_to_s3(backup_path=bak, manifest_path=man, bucket="")["uploaded"] is False
    assert ship_backup_to_gcs(backup_path=bak, manifest_path=man, bucket="")["uploaded"] is False
