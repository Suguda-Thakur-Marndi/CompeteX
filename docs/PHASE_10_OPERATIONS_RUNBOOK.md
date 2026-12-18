# CompeteX AI — Phase 10 Operations Runbook

**Deployment Stack:** `docker-compose.yml` (`competex-postgres`, `competex-redis`, `competex-backend`, `competex-frontend`)  
**Alembic Head:** `20261217_0012_phase10_autonomous_decision_agents`  
**Orchestration Runtime:** `ResearchExecutionManager` + `AutonomousResearchService` + `ThreadBridgedPostgresSaver`

---

## 1. Environment & Configuration Keys

Configure non-secret runtime settings in `.env` (never commit secrets or print credential values in logs):

- **Database & Redis:** `DATABASE_URL`, `REDIS_URL`
- **LLM Provider:** `LLM_PROVIDER` (`gemini` or `openai`), `GEMINI_DEFAULT_MODEL`, `OPENAI_DEFAULT_MODEL`, `LLM_TIMEOUT_SECONDS`, `LLM_MAX_RETRIES`, `LLM_TEMPERATURE`. Provide `GEMINI_API_KEY` (or `GOOGLE_API_KEY`) / `OPENAI_API_KEY` strictly via environment variables or secret manager.
- **Worker & Scheduler Bounds:**
  - `AGENT_WORKER_ENABLED` (default `true`)
  - `AGENT_MAX_CONCURRENCY` (default `3`)
  - `AGENT_DEFAULT_MAX_DURATION_SECONDS` (default `300`, hard max `900`)
  - `AGENT_DEFAULT_MAX_ITERATIONS` (default `12`)
  - `AGENT_DEFAULT_MAX_COLLECTION_TASKS` (default `8`)
  - `AGENT_DEFAULT_MAX_TOKENS` (default `120000`, hard max `500000`)
  - `AGENT_CHECKPOINT_ENABLED` (`true` enables `ThreadBridgedPostgresSaver`)
  - `AGENT_SCHEDULER_POLL_SECONDS` (`30`s background interval sweeping overdue approvals)
  - `AUTONOMOUS_APPROVAL_TTL_HOURS` (`72`), `AUTONOMOUS_APPROVAL_REQUIRE_SEPARATION_OF_DUTIES`

---

## 2. Startup, Health Verification & Migrations

```powershell
# Start or restart backend + frontend cleanly without removing PostgreSQL/Redis volumes
docker-compose restart backend frontend
docker ps

# Verify migration state inside running backend container
docker exec competex-backend alembic current

# Verify health endpoints
curl.exe -sS http://127.0.0.1:8000/api/v1/health
curl.exe -sS http://127.0.0.1:8000/api/v1/health/database
curl.exe -sS http://127.0.0.1:8000/api/v1/health/redis
```

**Reversible Migration Cycle (Dedicated Test DB Only):**
- Upgrade: `alembic upgrade 20261217_0012`
- Rollback to Phase 9 baseline (`0011` preserved): `alembic downgrade 20261217_0011`
- Never run destructive downgrades or `docker-compose down -v` against production/historical data volumes.

---

## 3. Incident Handling & Degradation Modes

1. **Redis Connection Degradation:**
   - `AutonomousAgentRuntime.is_paused()` and `is_cancelled()` catch `(RedisError, OSError)` with warning logs and fall back directly to PostgreSQL `research_executions.status` checks so executions still respect pause/cancel controls and complete cleanly.
2. **Upstream LLM Outage or Rate-Limit:**
   - Bounded retries are governed by `max_retries` and `per_agent_timeout_seconds`.
   - When `fallback_on_llm_error=True` (default), `invoke_structured_llm` emits a sanitized `model_fallback` `AgentExecutionEvent` (`_sanitize_error_message` redacting `sk-*`, `AIza*`, `AQ.*`, bearer tokens) and switches to deterministic analytical framing labeled `AI_INTERPRETATION` or explicit limitation notice.
3. **Stuck `awaiting_approval` or Process Restart:**
   - `ThreadBridgedPostgresSaver` persists graph checkpoints in PostgreSQL. After backend restart, open `awaiting_approval` executions remain resumable via `/api/v1/autonomous-research/approvals/{id}/approve` (`auto_resume=true`) or `/executions/{id}/resume`.
   - Overdue pending approvals are automatically transitioned to `expired` by the background `ApprovalGovernanceService` scheduler loop (or lazily on `GET /approvals/{id}`), preventing stale resumes (`409 Conflict`).
4. **Partial Agent Branch Failure:**
   - Parallel domain agents (`discovery`, `product`, `pricing`, `customer`, `market`) isolate exceptions in `run_tracked_agent(..., allow_partial_failure=True)`, recording sibling verified evidence cleanly and finalizing execution status as `partially_completed`.
