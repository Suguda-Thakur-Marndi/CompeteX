"""AWS & Terraform pre-flight readiness validator and rough monthly cost estimator.

Runs safely with zero billable actions (read-only CLI / env inspection only).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from typing import Any

# Indicative AWS us-east-1 on-demand monthly USD estimates (verify in AWS Pricing Calculator).
MONTHLY_COST_ESTIMATES_USD: dict[str, dict[str, float]] = {
    "staging": {
        "nat_gateway_and_data": 38.0,
        "alb": 22.0,
        "ecs_fargate_api_1x_1vcpu_2gb": 36.0,
        "ecs_fargate_worker_1x_1vcpu_2gb": 36.0,
        "ecs_fargate_frontend_1x_0.25vcpu_0.5gb": 9.0,
        "rds_postgres_db_t4g_small_50gb_single_az": 32.0,
        "elasticache_redis_cache_t4g_micro_1node": 13.0,
        "s3_kms_ecr_cloudwatch": 12.0,
    },
    "production": {
        "nat_gateway_and_data": 48.0,
        "alb": 28.0,
        "ecs_fargate_api_2x_2vcpu_4gb": 144.0,
        "ecs_fargate_worker_2x_2vcpu_4gb": 144.0,
        "ecs_fargate_frontend_2x_0.25vcpu_0.5gb": 18.0,
        "rds_postgres_db_r6g_large_200gb_multi_az": 395.0,
        "elasticache_redis_cache_r6g_large_2nodes": 270.0,
        "s3_kms_ecr_cloudwatch": 35.0,
    },
}


def estimate_monthly_cost(environment: str) -> dict[str, Any]:
    """Return itemized indicative AWS monthly cost breakdown."""
    env = environment.lower()
    items = MONTHLY_COST_ESTIMATES_USD.get(env, MONTHLY_COST_ESTIMATES_USD["staging"])
    return {
        "environment": env,
        "region_basis": "us-east-1 (on-demand indicative, excluding LLM API usage & Route 53)",
        "line_items_usd": items,
        "estimated_monthly_total_usd": round(sum(items.values()), 2),
    }


def check_local_prerequisites() -> dict[str, Any]:
    """Inspect local CLIs, credential env vars (presence only), and STS identity safely."""
    tools = {
        name: shutil.which(name)
        for name in ("aws", "terraform", "tofu", "docker", "docker-compose", "trivy", "xmlsec1")
    }
    env_presence = {
        key: bool(os.getenv(key))
        for key in (
            "AWS_ACCESS_KEY_ID",
            "AWS_SECRET_ACCESS_KEY",
            "AWS_SESSION_TOKEN",
            "AWS_PROFILE",
            "AWS_REGION",
            "AWS_DEFAULT_REGION",
            "SENTRY_DSN",
        )
    }

    sts_identity: dict[str, Any] = {"authenticated": False, "status": "NOT CHECKED"}
    if tools["aws"]:
        try:
            proc = subprocess.run(
                ["aws", "sts", "get-caller-identity", "--output", "json"],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            if proc.returncode == 0:
                raw = json.loads(proc.stdout)
                acct = str(raw.get("Account", ""))
                sts_identity = {
                    "authenticated": True,
                    "status": "AUTHENTICATED",
                    "account_masked": f"****{acct[-4:]}" if len(acct) >= 4 else "masked",
                    "arn_type": "role" if ":assumed-role/" in str(raw.get("Arn", "")) else "user",
                }
            else:
                sts_identity = {"authenticated": False, "status": "UNAUTHENTICATED"}
        except Exception:
            sts_identity = {"authenticated": False, "status": "PROBE_FAILED"}
    else:
        sts_identity = {"authenticated": False, "status": "AWS_CLI_MISSING"}

    blockers: list[str] = []
    if not tools["aws"]:
        blockers.append("aws CLI not installed")
    if not tools["terraform"] and not tools["tofu"]:
        blockers.append("terraform/tofu CLI not installed")
    if not sts_identity["authenticated"]:
        blockers.append("No active AWS STS/IAM session configured")

    return {
        "ready_for_aws_plan": len(blockers) == 0,
        "tools": {k: bool(v) for k, v in tools.items()},
        "env_var_presence": env_presence,
        "aws_identity": sts_identity,
        "blockers": blockers,
        "cost_estimates": {
            "staging": estimate_monthly_cost("staging"),
            "production": estimate_monthly_cost("production"),
        },
    }


def main() -> int:
    report = check_local_prerequisites()
    print(json.dumps(report, indent=2))
    return 0 if report["ready_for_aws_plan"] else 2


if __name__ == "__main__":
    sys.exit(main())
