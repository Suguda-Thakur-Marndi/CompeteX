"""Phase 10 Stage 4: Autonomous Multi-Agent Research & Decision Engine."""

from app.autonomous_research.agent_registry import (
    AGENT_REGISTRY,
    DOMAIN_AGENT_KEYS,
    MANDATORY_AGENT_KEYS,
    PARALLEL_RESEARCH_AGENT_KEYS,
    PHASE10_WORKFLOW_VERSION,
    AgentSpec,
    validate_selected_agents,
)
from app.autonomous_research.approvals import (
    ApprovalGovernanceService,
    run_approval_expiration_tick,
    sanitize_approval_payload,
)
from app.autonomous_research.checkpoint import (
    ThreadBridgedPostgresSaver,
    extract_checkpoint_progress,
    inspect_thread_checkpoint,
)
from app.autonomous_research.exceptions import (
    AgentTimeoutError,
    AgentToolPermissionError,
    ApprovalGovernanceError,
    AutonomousResearchError,
    BudgetExceededError,
    EvidenceValidationError,
    ResearchCancelledError,
    UnsupportedObjectiveError,
)
from app.autonomous_research.execution_budget import (
    AUTONOMOUS_DEPTH_PRESETS,
    BudgetTracker,
    ExecutionBudget,
    resolve_autonomous_budget,
)
from app.autonomous_research.graph import build_autonomous_research_graph
from app.autonomous_research.runtime import AutonomousAgentRuntime
from app.autonomous_research.service import AutonomousResearchService
from app.autonomous_research.state import AutonomousResearchState
from app.autonomous_research.tool_registry import AGENT_TOOL_ALLOWLIST, AgentToolRegistry
from app.autonomous_research.workspace import AutonomousWorkspaceService

__all__ = [
    "AGENT_REGISTRY",
    "AGENT_TOOL_ALLOWLIST",
    "AUTONOMOUS_DEPTH_PRESETS",
    "DOMAIN_AGENT_KEYS",
    "MANDATORY_AGENT_KEYS",
    "PARALLEL_RESEARCH_AGENT_KEYS",
    "PHASE10_WORKFLOW_VERSION",
    "AgentSpec",
    "AgentTimeoutError",
    "AgentToolPermissionError",
    "AgentToolRegistry",
    "ApprovalGovernanceError",
    "ApprovalGovernanceService",
    "AutonomousAgentRuntime",
    "AutonomousResearchError",
    "AutonomousResearchService",
    "AutonomousResearchState",
    "AutonomousWorkspaceService",
    "BudgetExceededError",
    "BudgetTracker",
    "EvidenceValidationError",
    "ExecutionBudget",
    "ResearchCancelledError",
    "ThreadBridgedPostgresSaver",
    "UnsupportedObjectiveError",
    "build_autonomous_research_graph",
    "extract_checkpoint_progress",
    "inspect_thread_checkpoint",
    "resolve_autonomous_budget",
    "run_approval_expiration_tick",
    "sanitize_approval_payload",
    "validate_selected_agents",
]
