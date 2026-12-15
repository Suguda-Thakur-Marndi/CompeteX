# Research Workflow & LangGraph Execution Flow

## Graph Topology

```text
START
  │
  ▼
planner  ──► discovery ──► product
                              │
                ┌─────────────┴─────────────┐
                ▼                           ▼
             pricing                     reviews   (Parallel Superstep)
                └─────────────┬─────────────┘
                              ▼
                          matching  (Join)
                              │
                              ▼
                          quality
                              │
            ┌─────────────────┴─────────────────┐
            │ (should_retry & budget allows)    │ (verified / budget reached)
            ▼                                   ▼
         product                              market
                                                │
                                                ▼
                                             persist ──► END
```

## Parallel Execution & State Reducers

`pricing` and `reviews` run concurrently in the same LangGraph superstep after `product` and join before `matching`:
- Each parallel branch writes to disjoint result keys (`pricing_snapshots`, `price_anomalies`, `pricing_summary` vs `review_intelligence`, `review_availability_status`).
- Shared accumulators (`iterations_used`, `collection_tasks_used`, `prompt_tokens`, `completion_tokens`, `total_tokens`, `cost_records`, `agent_events`, `evidence_refs`, `errors`) use `operator.add` reducers.
- Identifier lists (`collection_job_ids`, `product_ids`) use `_dedup_append`, and node status maps (`node_statuses`) use `_merge_dicts`.
- Every tool opens an independent short-lived `AsyncSession` from `session_factory` so concurrent parallel nodes never share a single SQLAlchemy session.

## Stopping Conditions & Bounded Autonomy

`ResearchExecution` enforces hard bounds (`app/agents/config.py`):
- `max_duration_seconds` (clamped 30–900s)
- `max_iterations` (clamped 6–24 node iterations)
- `max_collection_tasks` (clamped 1–25 Phase 2 collection jobs)
- `max_retries` (clamped 0–3 QA conditional retry loops)
- `max_tokens` (clamped 1,000–500,000 tokens)
- `max_cost_usd` (optional spend ceiling when model pricing is configured)

`route_after_quality` permits routing back to `product` ONLY when `qa_assessment.should_retry` is true, `retry_tasks` is non-empty, `retry_count <= max_retries`, and remaining iteration/collection budgets permit.

## Execution & Real-Time Streaming

1. `POST /api/v1/agent-research` validates organization write membership (`owner`/`admin`/`member`), persists `ResearchExecution`, enqueues the execution ID into Redis (`competex:agent_research_jobs`), and returns `202 Accepted`.
2. `ResearchExecutionManager` consumes queued IDs, runs the LangGraph workflow, persists `AgentRun` and `AgentExecutionEvent` rows, and publishes progress over Redis Pub/Sub (`competex:research_events:{research_id}`) and in-memory SSE queues.
3. Clients subscribe via `GET /api/v1/agent-research/{research_id}/stream`.
4. Optional autonomous follow-up schedules (`follow_up_interval_hours`) compute `next_scheduled_at` upon completion; `ResearchExecutionManager._scheduler_loop()` periodically spawns due follow-up runs.
