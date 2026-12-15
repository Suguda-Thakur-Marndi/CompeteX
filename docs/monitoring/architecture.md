# CompeteX AI — Phase 5 Continuous Monitoring Architecture

## 1. Overview

Phase 5 adds continuous competitive monitoring, deterministic change detection, rule-driven alerting, multi-channel notification delivery, and loop-safe automated follow-up research directly on top of Phases 1–4.

```
[ResearchExecutionManager._scheduler_loop] (Unified Async Scheduler)
       │
       ▼  trigger_due_monitors() [FOR UPDATE SKIP LOCKED + Lease Lock]
[MonitoringManager] ──> [Redis: competex:monitoring_jobs] ──> [_worker_loop]
       │
       ├──► Phase 2 CollectionManager / JobManager (Permitted Connectors Only)
       ├──► Phase 4 AnalyticsMaterializer (Refresh Benchmarks & Quality)
       ├──► ChangeDetectionEngine (Pricing/FX, Availability, Product, Catalog, Quality)
       ├──► AlertEngine (Thresholds, Cooldown Windows, Grouping, Severity)
       ├──► NotificationDispatcher (In-App + SMTP Email + Quiet Hours + Digests)
       └──► AutomatedResearchTriggerService (Bounded Loop-Free Phase 3 Runs)
```

## 2. Core Principles

- **Reuse Existing Pipelines:** Scheduled monitoring calls `JobManager` (`open_food_facts`, `permitted_jsonld`, `merchant_product_feed`, `shopify_public_catalog`) and Phase 4 analytics without replacing any existing collector or inventing external proxies as sources.
- **Evidence Traceability:** Every alert links to a `DetectedChange`, which links to stored `PriceObservation` / `Product` / `CollectionJob` evidence URLs and separate timestamps (`observation_timestamp`, `detected_at`, `triggered_at`, `delivered_at`).
- **PostgreSQL + Redis Coordination:** `MonitoringConfiguration` rows use atomic DB compare-and-swap locking (`lock_owner`, `lock_expires_at`) paired with PostgreSQL `SKIP LOCKED` scans to prevent simultaneous duplicate runs across workers.
