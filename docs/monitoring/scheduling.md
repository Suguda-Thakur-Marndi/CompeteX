# CompeteX AI — Scheduling, Concurrency Locks & Automated Triggers

## 1. Unified Scheduler Architecture

Monitoring does **not** run a competing standalone scheduler daemon. Instead, `MonitoringManager.run_scheduler_tick` registers cleanly as a hook on `ResearchExecutionManager._scheduler_loop` inside `app.main.lifespan`. One scheduler tick processes:
1. Due Phase 3 follow-up research runs (`trigger_due_followups`)
2. Due Phase 5 scheduled monitors (`trigger_due_monitors`)
3. Pending email retries and due daily notification digests

## 2. Frequencies, Minimum Bounds & Quotas

Supported frequencies (`MonitoringFrequency`): `hourly`, `every_6h`, `every_12h`, `daily`, `weekly`, `manual`.
- `MONITORING_MIN_INTERVAL_MINUTES` (default `60`) acts as a hard lower bound preventing sub-hour polling abuse.
- `MONITORING_MAX_MONITORS_PER_ORG` (default `50`) and `MONITORING_MAX_RUNS_PER_DAY_PER_ORG` (default `250`) bound organization scheduling volume.

## 3. Distributed Locking & Failure Recovery

- `trigger_due_monitors()` claims due configurations inside PostgreSQL using `SELECT ... FOR UPDATE SKIP LOCKED` combined with compare-and-swap lock lease columns (`lock_owner`, `locked_at`, `lock_expires_at`, default TTL `600s`) so multiple workers cannot double-execute a target.
- `MonitoringManager.start_worker()` executes `recover_unfinished_executions()`, releasing orphaned locks from crashed workers and re-queuing interrupted jobs respecting `max_attempts`.

## 4. Loop-Safe Automated Research Triggers (`AutomatedResearchTriggerService`)

- Triggers Phase 3 LangGraph runs strictly from verified changes when enabled on the monitor or matching `AlertRule`.
- Prevents recursive monitoring/research feedback loops via `trigger_source="monitoring"`, per-change deduplication (`trigger_change_id`), objective cooldown (`MONITORING_AUTO_RESEARCH_COOLDOWN_MINUTES`), and daily quota (`MONITORING_MAX_AUTO_RESEARCH_PER_DAY_PER_ORG`).
