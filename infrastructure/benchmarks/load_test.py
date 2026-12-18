"""Controlled Stage 3 high-concurrency load benchmark against live CompeteX API."""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import statistics
import time
from collections import Counter
from pathlib import Path
from uuid import uuid4

import httpx


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, max(0, math.ceil((pct / 100.0) * len(sorted_vals)) - 1))
    return round(sorted_vals[idx], 2)


async def _run_tier(
    *,
    base_url: str,
    token: str,
    org_id: str,
    concurrency: int,
    requests_per_user: int,
) -> dict:
    endpoints = [
        ("GET", "/health"),
        ("GET", "/health/database"),
        ("GET", f"/autonomous-research/dashboard?organization_id={org_id}"),
        ("GET", f"/autonomous-research/projects?organization_id={org_id}&limit=20&offset=0"),
        ("GET", f"/autonomous-research/executions?organization_id={org_id}&limit=20&offset=0"),
    ]
    latencies: list[float] = []
    status_counts: Counter[int | str] = Counter()

    async with httpx.AsyncClient(
        base_url=base_url,
        timeout=30.0,
        limits=httpx.Limits(max_connections=concurrency + 10, max_keepalive_connections=concurrency),
    ) as client:

        async def _worker(worker_id: int) -> None:
            # Spread worker test IP cleanly inside 198.51.100.0/24 so rate limits reflect per-client load
            client_ip = f"198.51.{(worker_id // 250) + 10}.{(worker_id % 250) + 1}"
            hdrs = {"Authorization": f"Bearer {token}", "X-Forwarded-For": client_ip}
            for step in range(requests_per_user):
                method, path = endpoints[(worker_id + step) % len(endpoints)]
                t0 = time.perf_counter()
                try:
                    resp = await client.request(method, path, headers=hdrs)
                    latencies.append((time.perf_counter() - t0) * 1000.0)
                    status_counts[resp.status_code] += 1
                except Exception as exc:
                    latencies.append((time.perf_counter() - t0) * 1000.0)
                    status_counts[type(exc).__name__] += 1

        t_start = time.perf_counter()
        await asyncio.gather(*[_worker(i) for i in range(concurrency)])
        total_s = max(0.001, time.perf_counter() - t_start)

    lat_sorted = sorted(latencies)
    total_reqs = len(lat_sorted)
    err_cnt = sum(cnt for st, cnt in status_counts.items() if isinstance(st, str) or int(st) >= 400)
    return {
        "concurrency": concurrency,
        "requests_per_user": requests_per_user,
        "total_requests": total_reqs,
        "duration_seconds": round(total_s, 3),
        "rps": round(total_reqs / total_s, 2),
        "p50_ms": _percentile(lat_sorted, 50),
        "p95_ms": _percentile(lat_sorted, 95),
        "p99_ms": _percentile(lat_sorted, 99),
        "mean_ms": round(statistics.fmean(lat_sorted), 2) if lat_sorted else 0.0,
        "max_ms": round(max(lat_sorted), 2) if lat_sorted else 0.0,
        "error_count": err_cnt,
        "error_rate_pct": round((err_cnt / max(1, total_reqs)) * 100.0, 2),
        "status_counts": {str(k): v for k, v in sorted(status_counts.items(), key=lambda x: str(x[0]))},
    }


async def main_async(base_url: str, tiers: list[int], reqs_per_user: int, out_path: str | None) -> None:
    tag = uuid4().hex[:8]
    async with httpx.AsyncClient(base_url=base_url, timeout=20.0) as c:
        reg = await c.post(
            "/auth/register",
            headers={"X-Forwarded-For": f"198.51.1.{uuid4().int % 200 + 10}"},
            json={
                "email": f"load_{tag}@example.com",
                "full_name": "Stage3 Benchmark User",
                "password": f"LoadPass!{tag}",
                "organization_name": f"Load Org {tag}",
            },
        )
        reg.raise_for_status()
        data = reg.json()
        token = data["access_token"]
        org_id = data["organizations"][0]["id"]

    results = []
    for c_level in tiers:
        tier_res = await _run_tier(
            base_url=base_url,
            token=token,
            org_id=org_id,
            concurrency=c_level,
            requests_per_user=reqs_per_user,
        )
        results.append(tier_res)

    payload = {"base_url": base_url, "tiers": results}
    text = json.dumps(payload, indent=2)
    if out_path:
        Path(out_path).parent.mkdir(parents=True, exist_ok=True)
        Path(out_path).write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="CompeteX Stage 3 Controlled Load Benchmark")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000/api/v1")
    parser.add_argument("--tiers", default="10,25,50,100")
    parser.add_argument("--requests-per-user", type=int, default=6)
    parser.add_argument("--out", default=None)
    args = parser.parse_args()
    tier_list = [int(x.strip()) for x in args.tiers.split(",") if x.strip()]
    asyncio.run(main_async(args.base_url, tier_list, args.requests_per_user, args.out))
