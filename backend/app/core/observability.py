"""Production observability registry: Prometheus metrics, tracing & sanitized error tracking."""

from __future__ import annotations

import math
import os
import re
import threading
import time
import uuid
from collections import Counter, defaultdict, deque
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.core.logging import redact_sensitive_text

_HISTOGRAM_BUCKETS: tuple[float, ...] = (0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0)
_UUID_RE = re.compile(
    r"/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}(?=/|$)",
    re.IGNORECASE,
)
_NUMERIC_SEG_RE = re.compile(r"/\d+(?=/|$)")
_TRACEPARENT_RE = re.compile(r"^00-([0-9a-f]{32})-([0-9a-f]{16})-[0-9a-f]{2}$", re.IGNORECASE)


def normalize_route_label(path: str) -> str:
    """Collapse dynamic UUID/numeric path segments to avoid unbounded metric cardinality."""
    norm = _UUID_RE.sub("/{id}", path)
    norm = _NUMERIC_SEG_RE.sub("/{n}", norm)
    return norm[:120]


def parse_or_create_trace_context(
    traceparent: str | None,
    x_trace_id: str | None,
) -> tuple[str, str]:
    """Extract W3C traceparent or X-Trace-ID, or mint fresh identifiers cleanly."""
    if traceparent:
        match = _TRACEPARENT_RE.match(traceparent.strip())
        if match:
            return match.group(1).lower(), uuid.uuid4().hex[:16]
    if x_trace_id and x_trace_id.strip():
        clean = re.sub(r"[^A-Za-z0-9\-]", "", x_trace_id.strip())[:64]
        if clean:
            return clean, uuid.uuid4().hex[:16]
    return uuid.uuid4().hex, uuid.uuid4().hex[:16]


def get_process_memory_bytes() -> int:
    """Return approximate resident memory bytes without optional psutil dependency."""
    statm = Path("/proc/self/statm")
    if statm.exists():
        try:
            parts = statm.read_text(encoding="ascii").split()
            rss_pages = int(parts[1])
            page_size = os.sysconf("SC_PAGE_SIZE")
            return rss_pages * page_size
        except (OSError, ValueError, IndexError):
            pass
    try:
        import resource

        rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return int(rss * 1024)
    except Exception:
        return 0


def _esc_label(value: str) -> str:
    return value.replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, math.ceil((pct / 100.0) * len(ordered)) - 1))
    return round(ordered[idx], 2)


class ObservabilityRegistry:
    """Thread-safe in-process registry for HTTP, AI, security, and error telemetry."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._started_at = time.time()
        self._http_requests: Counter[tuple[str, str, str]] = Counter()
        self._http_errors: Counter[tuple[str, str, str]] = Counter()
        self._http_latency_sum: defaultdict[tuple[str, str], float] = defaultdict(float)
        self._http_latency_count: Counter[tuple[str, str]] = Counter()
        self._http_buckets: defaultdict[tuple[str, str], list[int]] = defaultdict(
            lambda: [0] * (len(_HISTOGRAM_BUCKETS) + 1)
        )
        self._recent_latencies_ms: deque[float] = deque(maxlen=2048)

        self._security_events: Counter[str] = Counter()
        self._ai_calls: Counter[tuple[str, str, str]] = Counter()
        self._ai_tokens: Counter[tuple[str, str, str]] = Counter()
        self._ai_latency_sum_ms: defaultdict[tuple[str, str], float] = defaultdict(float)
        self._ai_latency_count: Counter[tuple[str, str]] = Counter()

        self._recent_errors: deque[dict[str, Any]] = deque(maxlen=100)

    @property
    def uptime_seconds(self) -> float:
        return max(0.0, round(time.time() - self._started_at, 2))

    def record_http_request(
        self,
        *,
        method: str,
        path: str,
        status_code: int,
        duration_seconds: float,
    ) -> None:
        route = normalize_route_label(path)
        method_up = method.upper()[:10]
        status_class = f"{status_code // 100}xx"
        dur = max(0.0, float(duration_seconds))
        with self._lock:
            self._http_requests[(method_up, route, status_class)] += 1
            if status_code >= 400:
                self._http_errors[(method_up, route, status_class)] += 1
            key = (method_up, route)
            self._http_latency_sum[key] += dur
            self._http_latency_count[key] += 1
            buckets = self._http_buckets[key]
            for idx, bound in enumerate(_HISTOGRAM_BUCKETS):
                if dur <= bound:
                    buckets[idx] += 1
            buckets[-1] += 1
            self._recent_latencies_ms.append(dur * 1000.0)

    def record_security_event(self, kind: str, detail: str = "") -> None:
        del detail  # Avoid high-cardinality labels in counters
        clean_kind = re.sub(r"[^a-zA-Z0-9_]", "_", kind)[:48] or "unknown"
        with self._lock:
            self._security_events[clean_kind] += 1

    def record_ai_call(
        self,
        *,
        provider: str,
        model: str,
        status: str,
        latency_ms: float = 0.0,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
    ) -> None:
        p = (provider or "unknown")[:32].lower()
        m = (model or "unknown")[:64]
        s = (status or "unknown")[:32].lower()
        with self._lock:
            self._ai_calls[(p, m, s)] += 1
            self._ai_latency_sum_ms[(p, m)] += max(0.0, float(latency_ms))
            self._ai_latency_count[(p, m)] += 1
            if prompt_tokens > 0:
                self._ai_tokens[(p, m, "prompt")] += int(prompt_tokens)
            if completion_tokens > 0:
                self._ai_tokens[(p, m, "completion")] += int(completion_tokens)

    def record_error(
        self,
        *,
        exc_type: str,
        message: str,
        route: str,
        request_id: str,
        trace_id: str,
        status_code: int = 500,
    ) -> None:
        entry = {
            "timestamp": datetime.now(UTC).isoformat(),
            "exception_type": exc_type[:80],
            "message": redact_sensitive_text(message)[:400],
            "route": normalize_route_label(route),
            "request_id": request_id[:64],
            "trace_id": trace_id[:64],
            "status_code": status_code,
        }
        with self._lock:
            self._recent_errors.append(entry)

    def snapshot(self) -> dict[str, Any]:
        """Return a structured JSON observability summary suitable for /health/details."""
        with self._lock:
            lats = list(self._recent_latencies_ms)
            total_reqs = sum(self._http_requests.values())
            total_4xx = sum(cnt for (_, _, sc), cnt in self._http_errors.items() if sc == "4xx")
            total_5xx = sum(cnt for (_, _, sc), cnt in self._http_errors.items() if sc == "5xx")
            ai_summary: dict[str, dict[str, Any]] = {}
            for (prov, model, status), count in self._ai_calls.items():
                key = f"{prov}:{model}"
                bucket = ai_summary.setdefault(
                    key,
                    {
                        "provider": prov,
                        "model": model,
                        "calls": {},
                        "prompt_tokens": 0,
                        "completion_tokens": 0,
                        "avg_latency_ms": 0.0,
                    },
                )
                bucket["calls"][status] = count
            for (prov, model, t_type), tok in self._ai_tokens.items():
                key = f"{prov}:{model}"
                if key in ai_summary:
                    ai_summary[key][f"{t_type}_tokens"] = tok
            for (prov, model), cnt in self._ai_latency_count.items():
                key = f"{prov}:{model}"
                if key in ai_summary and cnt > 0:
                    ai_summary[key]["avg_latency_ms"] = round(
                        self._ai_latency_sum_ms[(prov, model)] / cnt, 2
                    )
            return {
                "uptime_seconds": self.uptime_seconds,
                "process_rss_bytes": get_process_memory_bytes(),
                "http": {
                    "total_requests": total_reqs,
                    "errors_4xx": total_4xx,
                    "errors_5xx": total_5xx,
                    "error_rate_5xx_pct": round((total_5xx / max(1, total_reqs)) * 100.0, 2),
                    "p50_ms": _percentile(lats, 50),
                    "p95_ms": _percentile(lats, 95),
                    "p99_ms": _percentile(lats, 99),
                    "sample_size": len(lats),
                },
                "security_events": dict(self._security_events),
                "ai_providers": list(ai_summary.values()),
                "recent_errors_count": len(self._recent_errors),
                "recent_errors": list(self._recent_errors)[-10:],
            }

    def render_prometheus(self, *, extra_gauges: dict[str, float | int] | None = None) -> str:
        """Render all registered counters, histograms, and gauges in Prometheus 0.0.4 format."""
        lines: list[str] = [
            "# HELP competex_uptime_seconds Process uptime in seconds.",
            "# TYPE competex_uptime_seconds gauge",
            f"competex_uptime_seconds {self.uptime_seconds}",
            "# HELP competex_process_resident_memory_bytes Process resident memory in bytes.",
            "# TYPE competex_process_resident_memory_bytes gauge",
            f"competex_process_resident_memory_bytes {get_process_memory_bytes()}",
        ]
        with self._lock:
            lines.append("# HELP competex_http_requests_total Total HTTP requests handled.")
            lines.append("# TYPE competex_http_requests_total counter")
            for (method, route, sc), count in sorted(self._http_requests.items()):
                lines.append(
                    f'competex_http_requests_total{{method="{_esc_label(method)}",'
                    f'route="{_esc_label(route)}",status_class="{_esc_label(sc)}"}} {count}'
                )

            lines.append("# HELP competex_http_errors_total Total HTTP 4xx/5xx error responses.")
            lines.append("# TYPE competex_http_errors_total counter")
            for (method, route, sc), count in sorted(self._http_errors.items()):
                lines.append(
                    f'competex_http_errors_total{{method="{_esc_label(method)}",'
                    f'route="{_esc_label(route)}",status_class="{_esc_label(sc)}"}} {count}'
                )

            lines.append(
                "# HELP competex_http_request_duration_seconds HTTP request latency histogram."
            )
            lines.append("# TYPE competex_http_request_duration_seconds histogram")
            for (method, route), buckets in sorted(self._http_buckets.items()):
                lbl = f'method="{_esc_label(method)}",route="{_esc_label(route)}"'
                for idx, bound in enumerate(_HISTOGRAM_BUCKETS):
                    lines.append(
                        f'competex_http_request_duration_seconds_bucket{{{lbl},le="{bound}"}} '
                        f"{buckets[idx]}"
                    )
                lines.append(
                    f'competex_http_request_duration_seconds_bucket{{{lbl},le="+Inf"}} '
                    f"{buckets[-1]}"
                )
                lines.append(
                    f"competex_http_request_duration_seconds_sum{{{lbl}}} "
                    f"{round(self._http_latency_sum[(method, route)], 6)}"
                )
                lines.append(
                    f"competex_http_request_duration_seconds_count{{{lbl}}} "
                    f"{self._http_latency_count[(method, route)]}"
                )

            lines.append("# HELP competex_security_events_total Security enforcement event count.")
            lines.append("# TYPE competex_security_events_total counter")
            for kind, count in sorted(self._security_events.items()):
                lines.append(f'competex_security_events_total{{kind="{_esc_label(kind)}"}} {count}')

            lines.append("# HELP competex_ai_calls_total AI provider invocations by outcome.")
            lines.append("# TYPE competex_ai_calls_total counter")
            for (prov, model, status), count in sorted(self._ai_calls.items()):
                lines.append(
                    f'competex_ai_calls_total{{provider="{_esc_label(prov)}",'
                    f'model="{_esc_label(model)}",status="{_esc_label(status)}"}} {count}'
                )

            lines.append("# HELP competex_ai_tokens_total AI tokens consumed by provider/model.")
            lines.append("# TYPE competex_ai_tokens_total counter")
            for (prov, model, tok_type), count in sorted(self._ai_tokens.items()):
                lines.append(
                    f'competex_ai_tokens_total{{provider="{_esc_label(prov)}",'
                    f'model="{_esc_label(model)}",type="{_esc_label(tok_type)}"}} {count}'
                )

        if extra_gauges:
            for metric_name, val in sorted(extra_gauges.items()):
                lines.append(f"# TYPE {metric_name} gauge")
                lines.append(f"{metric_name} {val}")

        return "\n".join(lines) + "\n"


_observability = ObservabilityRegistry()


def get_observability() -> ObservabilityRegistry:
    """Return the process-wide observability registry."""
    return _observability


def reset_observability() -> None:
    """Reset the registry (intended solely for isolated tests)."""
    global _observability
    _observability = ObservabilityRegistry()
