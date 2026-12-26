"""Stage 7 regression tests: Redis IAM RBAC, Sentry scrubbing/init & digest-pinned CI/CD."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml
from app.core.config import Settings, validate_runtime_configuration
from app.core.error_tracking import (
    capture_exception_safe,
    init_error_tracking,
    reset_error_tracking_for_tests,
    scrub_sentry_event,
)
from app.database.session import (
    ElastiCacheIamCredentialProvider,
    build_redis_connection_kwargs,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_advisory_a_redis_iam_rbac_terraform_and_runtime_validation() -> None:
    """Verify least-privilege Redis IAM RBAC has zero passwords in TF & validates strictly."""
    mod_dir = REPO_ROOT / "infrastructure" / "cloud" / "terraform" / "modules" / "competex_stack"
    main_tf = (mod_dir / "main.tf").read_text(encoding="utf-8")
    vars_tf = (mod_dir / "variables.tf").read_text(encoding="utf-8")
    outputs_tf = (mod_dir / "outputs.tf").read_text(encoding="utf-8")

    # Zero password literals in ElastiCache RBAC; default user disabled; IAM auth enabled
    assert 'resource "aws_elasticache_user" "default_disabled"' in main_tf
    assert 'access_string = "off ~* -@all"' in main_tf
    assert 'resource "aws_elasticache_user" "app"' in main_tf
    assert 'type = "iam"' in main_tf
    assert "~competex:*" in main_tf
    assert "~forecast:cancel:*" in main_tf
    assert "&competex:research_events:*" in main_tf
    assert "+eval" in main_tf
    assert "-@dangerous" in main_tf
    assert "auth_token" not in main_tf.split("aws_elasticache_replication_group")[1][:900]
    assert "user_group_ids" in main_tf
    assert "elasticache:Connect" in main_tf
    assert "enable_redis_iam_rbac" in vars_tf
    assert 'output "redis_user_group_id"' in outputs_tf
    assert 'output "redis_app_username"' in outputs_tf

    base = Settings(
        _env_file=None,
        environment="staging",
        jwt_secret_key="xK9#pL2$mQ7!rT5^zW8*vB3&nN6@cV4(",
        connector_secret_encryption_key="aZ8!kM3$pR9@tY2^wX5*cB7&nL4#qJ6)",
        database_url="postgresql+asyncpg://u:p@rds.internal:5432/competex",
        redis_url="rediss://redis.internal:6379/0",
        cors_origins="https://staging.example.com",
        cookie_secure=True,
        redis_auth_mode="aws_iam",
        redis_username="competex_app",
        redis_iam_replication_group_id="competex-staging-redis",
    )
    validate_runtime_configuration(base)
    kwargs = build_redis_connection_kwargs(base)
    assert isinstance(kwargs["credential_provider"], ElastiCacheIamCredentialProvider)
    assert kwargs["ssl_cert_reqs"] == "required"

    with pytest.raises(ValueError, match="rediss://"):
        validate_runtime_configuration(
            base.model_copy(update={"redis_url": "redis://plain.internal:6379/0"})
        )
    with pytest.raises(ValueError, match="non-default"):
        validate_runtime_configuration(base.model_copy(update={"redis_username": "default"}))
    with pytest.raises(ValueError, match="REDIS_IAM_REPLICATION_GROUP_ID"):
        validate_runtime_configuration(
            base.model_copy(update={"redis_iam_replication_group_id": None})
        )


def test_advisory_b_sentry_safe_init_scrubbing_and_capture(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify Sentry handles missing DSN, scrubs PII/secrets, tags env/release & captures."""
    reset_error_tracking_for_tests()
    base = Settings(
        _env_file=None,
        environment="staging",
        jwt_secret_key="xK9#pL2$mQ7!rT5^zW8*vB3&nN6@cV4(",
        database_url="postgresql+asyncpg://u:p@rds.internal:5432/competex",
        redis_url="rediss://redis.internal:6379/0",
        sentry_dsn=None,
    )
    res_unset = init_error_tracking(base)
    assert res_unset["configured"] is False and res_unset["active"] is False
    assert capture_exception_safe(RuntimeError("ignored")) is False

    captured: list[tuple[str, dict]] = []

    class _FakeScope:
        def __init__(self) -> None:
            self.tags: dict[str, str] = {}

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def set_tag(self, k: str, v: str) -> None:
            self.tags[k] = v

    scope_obj = _FakeScope()
    fake_sentry = SimpleNamespace(
        init=lambda **kw: captured.append(("init", kw)),
        push_scope=lambda: scope_obj,
        capture_exception=lambda exc: captured.append(("exc", {"type": type(exc).__name__})),
    )
    monkeypatch.setitem(__import__("sys").modules, "sentry_sdk", fake_sentry)
    try:
        res_on = init_error_tracking(
            base.model_copy(update={"sentry_dsn": "https://public@example.invalid/12345"})
        )
        assert res_on["active"] is True
        assert res_on["environment"] == "staging"
        assert res_on["release"].startswith("competex-ai@")
        init_kwargs = dict(captured[0][1])
        assert init_kwargs["send_default_pii"] is False
        assert capture_exception_safe(ValueError("boom"), tags={"tenant": "org-1"}) is True
        assert scope_obj.tags["tenant"] == "org-1"
    finally:
        reset_error_tracking_for_tests()

    scrubbed = scrub_sentry_event(
        {
            "message": "Fail token=AIzaSySecretKey1234567890",
            "user": {"id": "u-1", "email": "alice@secret.example", "ip_address": "1.2.3.4"},
            "extra": {"nested": {"client_secret": "shhh", "safe_key": "ok"}},
            "breadcrumbs": {
                "values": [
                    {
                        "message": "Bearer secret_jwt_value",
                        "data": {"api_key": "raw-key", "step": 2},
                    }
                ]
            },
            "request": {
                "headers": {"Authorization": "Bearer abc", "Set-Cookie": "s=1"},
                "cookies": {"competex_access_token": "jwt"},
                "query_string": "api_key=AIzaSySecretKey1234567890",
                "data": {"password": "pw", "name": "demo"},
            },
        }
    )
    dumped = json.dumps(scrubbed)
    for leak in ("AIzaSySecretKey", "alice@secret.example", "1.2.3.4", "shhh", "raw-key", "pw"):
        assert leak not in dumped
    assert scrubbed["user"] == {"id": "u-1"}
    assert "cookies" not in scrubbed["request"]
    assert scrubbed["request"]["headers"]["Set-Cookie"] == "***REDACTED***"

    main_tf = (
        REPO_ROOT
        / "infrastructure"
        / "cloud"
        / "terraform"
        / "modules"
        / "competex_stack"
        / "main.tf"
    ).read_text(encoding="utf-8")
    assert "enable_sentry_dsn_secret" in main_tf
    assert main_tf.count('name = "SENTRY_DSN"') == 2


def test_advisory_c_deploy_workflow_pins_immutable_digests_and_updates_migrate() -> None:
    """Verify deploy.yml rejects mutable tags, scans digests, migrates new digest & rolls back."""
    deploy_raw = (REPO_ROOT / ".github" / "workflows" / "deploy.yml").read_text(encoding="utf-8")
    parsed = yaml.safe_load(deploy_raw)
    assert parsed["permissions"]["id-token"] == "write"
    assert "--force-new-deployment" not in deploy_raw
    assert "latest|main|develop|dev|staging|production" in deploy_raw
    assert "^sha256:[0-9a-f]{64}$" in deploy_raw
    assert "steps.images.outputs.backend_digest_uri" in deploy_raw
    assert "steps.images.outputs.frontend_digest_uri" in deploy_raw
    assert 'NEW_MIGRATE="$(aws ecs register-task-definition' in deploy_raw
    assert '--task-definition "$NEW_MIGRATE"' in deploy_raw
    assert "PREV_API" in deploy_raw and "PREV_WORKER" in deploy_raw and "PREV_WEB" in deploy_raw
