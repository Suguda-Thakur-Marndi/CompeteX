"""Domain exceptions for Phase 10 Autonomous Research & Decision Agents."""

from __future__ import annotations

from app.agents.nodes.base import BudgetExceededError, ResearchCancelledError
from app.core.exceptions import AppError

__all__ = [
    "AgentTimeoutError",
    "AgentToolPermissionError",
    "ApprovalGovernanceError",
    "AutonomousResearchError",
    "BudgetExceededError",
    "EvidenceValidationError",
    "ResearchCancelledError",
    "UnsupportedObjectiveError",
]


class AutonomousResearchError(AppError):
    """Base error for Phase 10 autonomous research orchestration."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "AUTONOMOUS_RESEARCH_ERROR",
        status_code: int = 400,
        details: dict | None = None,
    ) -> None:
        super().__init__(message, code=code, status_code=status_code, details=details)


class ApprovalGovernanceError(AutonomousResearchError):
    """Raised when HITL approval state, authorization, or anti-replay rules fail."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "APPROVAL_GOVERNANCE_ERROR",
        status_code: int = 409,
        details: dict | None = None,
    ) -> None:
        super().__init__(message, code=code, status_code=status_code, details=details)


class AgentToolPermissionError(AutonomousResearchError):
    """Raised when an agent attempts to call a tool outside its explicit allowlist."""

    def __init__(self, agent_key: str, tool_name: str) -> None:
        super().__init__(
            f"Agent '{agent_key}' is not permitted to invoke tool '{tool_name}'.",
            code="AGENT_TOOL_PERMISSION_DENIED",
            status_code=403,
            details={"agent_key": agent_key, "tool_name": tool_name},
        )
        self.agent_key = agent_key
        self.tool_name = tool_name


class AgentTimeoutError(AutonomousResearchError):
    """Raised when an individual logical agent exceeds its allocated timeout."""

    def __init__(self, agent_key: str, timeout_seconds: float) -> None:
        super().__init__(
            f"Agent '{agent_key}' exceeded timeout of {timeout_seconds:.1f}s.",
            code="AGENT_EXECUTION_TIMEOUT",
            status_code=504,
            details={"agent_key": agent_key, "timeout_seconds": timeout_seconds},
        )
        self.agent_key = agent_key
        self.timeout_seconds = timeout_seconds


class UnsupportedObjectiveError(AutonomousResearchError):
    """Raised when a research objective cannot be executed cleanly."""

    def __init__(self, message: str, *, details: dict | None = None) -> None:
        super().__init__(
            message,
            code="UNSUPPORTED_RESEARCH_OBJECTIVE",
            status_code=422,
            details=details,
        )


class EvidenceValidationError(AutonomousResearchError):
    """Raised when findings or recommendations fail grounding/provenance invariants."""

    def __init__(self, message: str, *, details: dict | None = None) -> None:
        super().__init__(
            message,
            code="EVIDENCE_VALIDATION_FAILED",
            status_code=422,
            details=details,
        )
