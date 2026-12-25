"""Stage 6 tests: CI/CD workflow integrity, quality gates & production approval enforcement."""

from __future__ import annotations

from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_ci_workflow_contains_all_required_quality_gates() -> None:
    """Verify CI validates backend, frontend, security audits, Docker builds & artifacts."""
    ci_path = REPO_ROOT / ".github" / "workflows" / "ci.yml"
    assert ci_path.exists()
    data = yaml.safe_load(ci_path.read_text(encoding="utf-8"))
    raw = ci_path.read_text(encoding="utf-8")

    jobs = data["jobs"]
    assert {"backend", "frontend", "infrastructure"}.issubset(jobs.keys())
    assert "ruff format --check" in raw
    assert "ruff check" in raw
    assert "pip-audit" in raw
    assert "alembic downgrade 20261217_0012" in raw
    assert "pytest" in raw
    assert "npm run typecheck" in raw
    assert "npm run lint" in raw
    assert "npm audit" in raw
    assert "npm test" in raw
    assert "npm run build" in raw
    assert "docker-compose.prod.yml config -q" in raw
    assert "frontend/Dockerfile.prod" in raw
    assert "actions/upload-artifact" in raw


def test_deploy_workflow_enforces_manual_production_approval_and_rollback() -> None:
    """Verify production deploy enforces env gate, backup check, health probes & rollback."""
    dep_path = REPO_ROOT / ".github" / "workflows" / "deploy.yml"
    assert dep_path.exists()
    data = yaml.safe_load(dep_path.read_text(encoding="utf-8"))
    raw = dep_path.read_text(encoding="utf-8")

    # Never triggers automatically on push
    assert "push" not in data[True] if True in data else "push" not in data.get("on", {})
    prod_job = data["jobs"]["deploy-production"]
    assert prod_job["environment"]["name"] == "production"
    assert data["jobs"]["deploy-staging"]["environment"]["name"] == "staging"
    assert "backup" in raw.lower()
    assert "rollback" in raw.lower()
    assert "infrastructure/cloud/tls_probe.py" in raw
    probe_raw = (REPO_ROOT / "infrastructure" / "cloud" / "tls_probe.py").read_text(
        encoding="utf-8"
    )
    assert "/api/v1/health/database" in probe_raw
    assert "/api/v1/health/redis" in probe_raw
