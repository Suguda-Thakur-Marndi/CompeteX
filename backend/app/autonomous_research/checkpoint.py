"""PostgreSQL checkpoint helpers reusing Phase 3 ThreadBridgedPostgresSaver infrastructure."""

from __future__ import annotations

from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver, CheckpointTuple

from app.agents.checkpoint import ThreadBridgedPostgresSaver

__all__ = [
    "ThreadBridgedPostgresSaver",
    "extract_checkpoint_progress",
    "inspect_thread_checkpoint",
]


async def inspect_thread_checkpoint(
    checkpointer: BaseCheckpointSaver,
    thread_id: str,
    *,
    checkpoint_ns: str = "",
) -> CheckpointTuple | None:
    """Retrieve the latest saved LangGraph checkpoint tuple for a thread cleanly."""
    config = {"configurable": {"thread_id": thread_id, "checkpoint_ns": checkpoint_ns}}
    return await checkpointer.aget_tuple(config)


async def extract_checkpoint_progress(
    checkpointer: BaseCheckpointSaver,
    thread_id: str,
    *,
    checkpoint_ns: str = "",
) -> dict[str, Any]:
    """Return structured recovery diagnostics for an existing execution thread."""
    tup = await inspect_thread_checkpoint(checkpointer, thread_id, checkpoint_ns=checkpoint_ns)
    if tup is None:
        return {"has_checkpoint": False, "completed_agents": [], "next_nodes": []}

    channel_values = dict((tup.checkpoint or {}).get("channel_values") or {})
    return {
        "has_checkpoint": True,
        "checkpoint_id": (tup.config.get("configurable") or {}).get("checkpoint_id"),
        "step": (tup.metadata or {}).get("step"),
        "completed_agents": list(channel_values.get("completed_agents") or []),
        "node_statuses": dict(channel_values.get("node_statuses") or {}),
        "next_nodes": list(getattr(tup, "pending_writes", None) or []),
    }
