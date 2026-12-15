# Checkpointing, Failure Recovery & Resumption

## Durable LangGraph Checkpointing

When `AGENT_CHECKPOINT_ENABLED=true`, `ResearchExecutionManager` initializes `AsyncPostgresSaver` (`langgraph-checkpoint-postgres`) over a `psycopg_pool.AsyncConnectionPool` (`autocommit=True, row_factory=dict_row`) and runs `await checkpointer.setup()` idempotently on startup.
- Every `ResearchExecution` receives a dedicated `langgraph_thread_id = str(execution.id)`.
- LangGraph persists superstep checkpoints into PostgreSQL after every completed node (`planner`, `discovery`, `product`, `pricing`/`reviews`, `matching`, `quality`, `market`, `persist`).
- If PostgreSQL checkpoint initialization fails (e.g., offline unit-test environment), the manager falls back cleanly to `MemorySaver`.

## Interruption & Crash Recovery

1. On FastAPI startup, `ResearchExecutionManager.start_worker()` calls `recover_unfinished_executions()`.
2. Any `ResearchExecution` still in `pending`, `queued`, or `running` status is transitioned to `queued` and pushed back onto the Redis queue (`competex:agent_research_jobs`, with local queue fallback).
3. When executed, `_execute_graph` inspects `await graph.aget_state(config)`:
   - If saved checkpoint state has pending `next` nodes, it updates `started_at_epoch` via `graph.aupdate_state(...)` and calls `graph.ainvoke(None, config=config)` to resume from the exact checkpoint without re-running already-finished stages.

## Cancellation & Manual Resumption

- **Cancel (`POST /api/v1/agent-research/{research_id}/cancel`):** Sets Redis key `competex:research_cancel:{id}`, triggers the in-memory `asyncio.Event`, and marks `pending`/`queued` runs `cancelled` immediately (or stops running workflows at the next guard check / HTTP client check).
- **Resume (`POST /api/v1/agent-research/{research_id}/resume`):** Clears any Redis cancellation key and in-memory cancel event, resets status to `queued`, and enqueues the `execution_id` to continue from its stored LangGraph checkpoint.
- **Note on Existing Phase 2 Job Infrastructure:** Phase 2 implemented an asyncio + Redis `JobManager` (`app/jobs/manager.py`) rather than Celery; Phase 3 integrates with the same Redis queue/cancellation/recovery pattern so the full stack runs cleanly inside FastAPI and Docker Compose without requiring a separate Celery worker container.
