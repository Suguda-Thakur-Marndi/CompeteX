"""Centralized, immutable-cap execution budgets and concurrency-safe budget ledger."""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from app.autonomous_research.exceptions import BudgetExceededError
from app.core.config import Settings
from app.models.agent_research import ResearchDepth

HARD_MAX_AGENT_EXECUTIONS = 18
HARD_MAX_TOOL_CALLS = 60
HARD_MAX_RETRIES = 3
HARD_MAX_DURATION_SECONDS = 900
HARD_MAX_PER_AGENT_TIMEOUT_SECONDS = 180.0
HARD_MAX_CONCURRENT_AGENTS = 4
HARD_MAX_EVIDENCE_RECORDS = 250
HARD_MAX_TOKENS = 500_000


@dataclass(frozen=True, slots=True)
class AutonomousDepthPreset:
    """Default operational caps mapped to quick/standard/deep research scopes."""

    max_agent_executions: int
    max_tool_calls: int
    max_retries: int
    max_duration_seconds: int
    per_agent_timeout_seconds: float
    max_concurrent_agents: int
    max_evidence_records: int
    max_tokens: int


AUTONOMOUS_DEPTH_PRESETS: dict[ResearchDepth, AutonomousDepthPreset] = {
    ResearchDepth.QUICK: AutonomousDepthPreset(
        max_agent_executions=9,
        max_tool_calls=20,
        max_retries=1,
        max_duration_seconds=180,
        per_agent_timeout_seconds=35.0,
        max_concurrent_agents=3,
        max_evidence_records=60,
        max_tokens=60_000,
    ),
    ResearchDepth.STANDARD: AutonomousDepthPreset(
        max_agent_executions=12,
        max_tool_calls=36,
        max_retries=2,
        max_duration_seconds=300,
        per_agent_timeout_seconds=60.0,
        max_concurrent_agents=4,
        max_evidence_records=120,
        max_tokens=120_000,
    ),
    ResearchDepth.DEEP: AutonomousDepthPreset(
        max_agent_executions=16,
        max_tool_calls=54,
        max_retries=2,
        max_duration_seconds=600,
        per_agent_timeout_seconds=90.0,
        max_concurrent_agents=4,
        max_evidence_records=200,
        max_tokens=250_000,
    ),
}


@dataclass(frozen=True, slots=True)
class ExecutionBudget:
    """Immutable execution limits enforced throughout an autonomous workflow run."""

    max_agent_executions: int
    max_tool_calls: int
    max_retries: int
    max_duration_seconds: int
    per_agent_timeout_seconds: float
    max_concurrent_agents: int
    max_evidence_records: int
    max_tokens: int
    max_cost_usd: Decimal | None
    stale_observation_days: int

    def to_dict(self) -> dict[str, Any]:
        """Serialize budget cleanly for persisted plans and LangGraph checkpoints."""
        return {
            "max_agent_executions": self.max_agent_executions,
            "max_tool_calls": self.max_tool_calls,
            "max_retries": self.max_retries,
            "max_duration_seconds": self.max_duration_seconds,
            "per_agent_timeout_seconds": self.per_agent_timeout_seconds,
            "max_concurrent_agents": self.max_concurrent_agents,
            "max_evidence_records": self.max_evidence_records,
            "max_tokens": self.max_tokens,
            "max_cost_usd": str(self.max_cost_usd) if self.max_cost_usd is not None else None,
            "stale_observation_days": self.stale_observation_days,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> ExecutionBudget:
        """Rehydrate immutable budget clamped strictly to platform hard caps."""
        raw_cost = raw.get("max_cost_usd")
        cost_val = Decimal(str(raw_cost)) if raw_cost not in (None, "") else None
        return cls(
            max_agent_executions=min(
                HARD_MAX_AGENT_EXECUTIONS, max(1, int(raw.get("max_agent_executions") or 12))
            ),
            max_tool_calls=min(HARD_MAX_TOOL_CALLS, max(1, int(raw.get("max_tool_calls") or 36))),
            max_retries=min(HARD_MAX_RETRIES, max(0, int(raw.get("max_retries") or 2))),
            max_duration_seconds=min(
                HARD_MAX_DURATION_SECONDS, max(5, int(raw.get("max_duration_seconds") or 300))
            ),
            per_agent_timeout_seconds=min(
                HARD_MAX_PER_AGENT_TIMEOUT_SECONDS,
                max(0.5, float(raw.get("per_agent_timeout_seconds") or 60.0)),
            ),
            max_concurrent_agents=min(
                HARD_MAX_CONCURRENT_AGENTS, max(1, int(raw.get("max_concurrent_agents") or 4))
            ),
            max_evidence_records=min(
                HARD_MAX_EVIDENCE_RECORDS, max(1, int(raw.get("max_evidence_records") or 120))
            ),
            max_tokens=min(HARD_MAX_TOKENS, max(100, int(raw.get("max_tokens") or 120_000))),
            max_cost_usd=cost_val,
            stale_observation_days=max(1, int(raw.get("stale_observation_days") or 30)),
        )


def resolve_autonomous_budget(
    *,
    depth: ResearchDepth,
    settings: Settings,
    overrides: dict[str, Any] | None = None,
) -> ExecutionBudget:
    """Resolve and clamp execution bounds; callers or agents cannot bypass hard limits."""
    preset = AUTONOMOUS_DEPTH_PRESETS[depth]
    ov = dict(overrides or {})

    raw_cost = ov.get("max_cost_usd")
    if raw_cost is None and settings.agent_default_max_cost_usd is not None:
        raw_cost = settings.agent_default_max_cost_usd
    max_cost = Decimal(str(raw_cost)) if raw_cost not in (None, "") else None
    if max_cost is not None and max_cost <= Decimal("0"):
        max_cost = Decimal("0.01")

    return ExecutionBudget(
        max_agent_executions=min(
            HARD_MAX_AGENT_EXECUTIONS,
            max(1, int(ov.get("max_agent_executions") or preset.max_agent_executions)),
        ),
        max_tool_calls=min(
            HARD_MAX_TOOL_CALLS,
            max(1, int(ov.get("max_tool_calls") or preset.max_tool_calls)),
        ),
        max_retries=min(
            HARD_MAX_RETRIES,
            max(
                0,
                preset.max_retries if ov.get("max_retries") is None else int(ov["max_retries"]),
            ),
        ),
        max_duration_seconds=min(
            HARD_MAX_DURATION_SECONDS,
            max(5, int(ov.get("max_duration_seconds") or preset.max_duration_seconds)),
        ),
        per_agent_timeout_seconds=min(
            HARD_MAX_PER_AGENT_TIMEOUT_SECONDS,
            max(
                0.5, float(ov.get("per_agent_timeout_seconds") or preset.per_agent_timeout_seconds)
            ),
        ),
        max_concurrent_agents=min(
            HARD_MAX_CONCURRENT_AGENTS,
            max(1, int(ov.get("max_concurrent_agents") or preset.max_concurrent_agents)),
        ),
        max_evidence_records=min(
            HARD_MAX_EVIDENCE_RECORDS,
            max(1, int(ov.get("max_evidence_records") or preset.max_evidence_records)),
        ),
        max_tokens=min(
            HARD_MAX_TOKENS,
            max(
                100,
                int(
                    ov.get("max_tokens")
                    or min(preset.max_tokens, settings.agent_default_max_tokens)
                ),
            ),
        ),
        max_cost_usd=max_cost,
        stale_observation_days=max(1, settings.agent_stale_observation_days),
    )


class BudgetTracker:
    """Async-safe runtime ledger enforcing immutable ExecutionBudget constraints."""

    def __init__(
        self,
        budget: ExecutionBudget,
        *,
        started_at_epoch: float | None = None,
        agent_executions: int = 0,
        tool_calls: int = 0,
        retries: int = 0,
        evidence_records: int = 0,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
        total_tokens: int = 0,
        total_cost_usd: Decimal = Decimal("0"),
    ) -> None:
        self._budget = budget
        self._started_at_epoch = (
            started_at_epoch if started_at_epoch is not None else time.monotonic()
        )
        self._lock = asyncio.Lock()
        self.agent_executions = agent_executions
        self.tool_calls = tool_calls
        self.retries = retries
        self.evidence_records = evidence_records
        self.prompt_tokens = prompt_tokens
        self.completion_tokens = completion_tokens
        self.total_tokens = total_tokens
        self.total_cost_usd = total_cost_usd

    @property
    def budget(self) -> ExecutionBudget:
        return self._budget

    def reset_start_clock(self) -> None:
        """Refresh duration baseline strictly upon authorized checkpoint resume."""
        self._started_at_epoch = time.monotonic()

    def remaining_duration_seconds(self) -> float:
        elapsed = time.monotonic() - self._started_at_epoch
        return float(self._budget.max_duration_seconds) - elapsed

    def check_duration(self) -> None:
        elapsed = time.monotonic() - self._started_at_epoch
        if elapsed > self._budget.max_duration_seconds:
            raise BudgetExceededError(
                "max_duration_seconds",
                f"Elapsed {elapsed:.1f}s exceeded limit {self._budget.max_duration_seconds}s",
            )

    async def reserve_agent_execution(self, agent_key: str) -> int:
        async with self._lock:
            self.check_duration()
            if self.agent_executions >= self._budget.max_agent_executions:
                raise BudgetExceededError(
                    "max_agent_executions",
                    (
                        f"Agent execution count {self.agent_executions} reached limit "
                        f"{self._budget.max_agent_executions} (blocked '{agent_key}')"
                    ),
                )
            self.agent_executions += 1
            return self.agent_executions

    async def consume_tool_call(self, agent_key: str, tool_name: str) -> int:
        async with self._lock:
            self.check_duration()
            if self.tool_calls >= self._budget.max_tool_calls:
                raise BudgetExceededError(
                    "max_tool_calls",
                    (
                        f"Tool calls {self.tool_calls} reached limit "
                        f"{self._budget.max_tool_calls} on '{agent_key}.{tool_name}'"
                    ),
                )
            self.tool_calls += 1
            return self.tool_calls

    async def check_model_budget(self) -> None:
        async with self._lock:
            self.check_duration()
            if self.total_tokens >= self._budget.max_tokens:
                raise BudgetExceededError(
                    "max_tokens",
                    f"Tokens {self.total_tokens} reached limit {self._budget.max_tokens}",
                )
            if (
                self._budget.max_cost_usd is not None
                and self.total_cost_usd >= self._budget.max_cost_usd
            ):
                raise BudgetExceededError(
                    "max_cost_usd",
                    f"Cost ${self.total_cost_usd} reached limit ${self._budget.max_cost_usd}",
                )

    async def record_model_usage(
        self,
        *,
        prompt_tokens: int,
        completion_tokens: int,
        total_tokens: int,
        estimated_cost_usd: Decimal | None,
    ) -> None:
        async with self._lock:
            self.prompt_tokens += max(0, prompt_tokens)
            self.completion_tokens += max(0, completion_tokens)
            self.total_tokens += max(0, total_tokens)
            if estimated_cost_usd is not None:
                self.total_cost_usd += estimated_cost_usd
            if self.total_tokens > self._budget.max_tokens:
                raise BudgetExceededError(
                    "max_tokens",
                    f"Tokens {self.total_tokens} exceeded limit {self._budget.max_tokens}",
                )
            if (
                self._budget.max_cost_usd is not None
                and self.total_cost_usd > self._budget.max_cost_usd
            ):
                raise BudgetExceededError(
                    "max_cost_usd",
                    f"Cost ${self.total_cost_usd} exceeded limit ${self._budget.max_cost_usd}",
                )

    async def reserve_evidence_capacity(self, count: int) -> int:
        """Clamp or track collected evidence records within max_evidence_records."""
        async with self._lock:
            remaining = max(0, self._budget.max_evidence_records - self.evidence_records)
            accepted = min(max(0, count), remaining)
            self.evidence_records += accepted
            return accepted

    async def consume_retry(self) -> int:
        async with self._lock:
            self.check_duration()
            if self.retries >= self._budget.max_retries:
                raise BudgetExceededError(
                    "max_retries",
                    f"Retry count {self.retries} reached limit {self._budget.max_retries}",
                )
            self.retries += 1
            return self.retries

    def snapshot(self) -> dict[str, Any]:
        return {
            "agent_executions": self.agent_executions,
            "tool_calls": self.tool_calls,
            "retries": self.retries,
            "evidence_records": self.evidence_records,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.total_tokens,
            "total_cost_usd": str(self.total_cost_usd),
        }
