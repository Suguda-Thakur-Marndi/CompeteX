# CompeteX AI — Phase 11 Backup, Recovery & Disaster Recovery

**Scope:** Stage 5 encrypted PostgreSQL backups, checksum integrity verification, retention pruning, safe restore guards, Redis persistence verification, Alembic rollback strategy, and **real live restore drill evidence**.

## 1. Automated Backup & Verification Tooling
- Python CLI: `backend/app/ops/backup_restore.py`
  - Uses `pg_dump -Fc --no-owner --no-privileges` (`PGDMP` custom format).
  - Encrypts artifacts using authenticated **Fernet** (`AES-128-CBC + HMAC-SHA256`, `cryptography` library) when `encryption_key` is supplied (`.dump.enc`).
  - Emits JSON manifest containing `sha256_artifact`, `sha256_plaintext`, `size_bytes`, `plaintext_size_bytes`, `encrypted`, and UTC timestamp.
  - Immediately verifies checksum, decryption integrity, and `PGDMP` header after creation.
  - Scoped retention pruning (`prune_expired_backups`) deletes **only** `competex_backup_*` files older than `retention_days` (default `14` staging, `30` production).
  - Safe restore guard refuses to overwrite a non-empty database unless `--allow-overwrite` is passed explicitly and `--confirm-target-db` matches `target_database`.
- Read-only integrity audit: `backend/app/ops/integrity_audit.py`
  - Verifies Alembic revision, row counts across 15 core tables, orphan FK checks, cross-tenant link/approval checks, negative token checks, duplicate pending approvals, and non-decreasing Phase 10 historical baseline floors.
- Operator wrappers:
  - `infrastructure/backup/backup_postgres.sh` (Linux/cron)
  - `infrastructure/backup/restore_postgres.sh` (Linux DR restore)
  - `infrastructure/backup/backup_postgres.ps1` (Windows operator wrapper)

## 2. Live Backup & Restore Drill Evidence (Actual Run)

Executed against the live `competex` database on `competex-postgres` (`PostgreSQL 16.16`):

| Step | Observed Result |
|---|---|
| Live Integrity Audit (`app.ops.integrity_audit --check-phase10-baseline`) | `status: "ok"`, `alembic_revision: "20261219_0013"`, `AUDIT_EXIT=0` |
| Live Encrypted Backup (`competex_backup_competex_20261218T190730Z.dump.enc`) | `encrypted: true`, ciphertext `1,893,324` bytes, plaintext `1,419,933` bytes (`PGDMP`) |
| SHA-256 Plaintext Checksum | `25c2b174f618a08a96956045ebf77cc15abdf20a5ee0c843ea28cd286aca5073` (identical pre-backup & post-restore) |
| Restore into Fresh Temp DB (`competex_p11_dr_verify`) | `restored: true`, `RESTORE_AUDIT_EXIT=0` |
| Post-Restore Row & Integrity Audit | **100% exact match** across all 15 tables & 0 integrity violations; temp DB dropped cleanly afterward |

### Exact Live & Restored Table Counts (Historical Phase 1–10 Preserved)

| Table | Phase 10 Baseline Floor | Live `competex` | Restored `competex_p11_dr_verify` |
|---|---:|---:|---:|
| `users` | 26 | **28** | **28** |
| `organizations` | 26 | **28** | **28** |
| `organization_memberships` | — | **28** | **28** |
| `products` | 260 | **260** | **260** |
| `price_observations` | 370 | **370** | **370** |
| `collection_jobs` | — | **32** | **32** |
| `simulation_runs` | 36 | **36** | **36** |
| `forecast_runs` | 6 | **6** | **6** |
| `executive_reports` | 1 | **1** | **1** |
| `autonomous_research_projects` | — | **6** | **6** |
| `research_executions` | — | **26** | **26** |
| `agent_runs` | — | **142** | **142** |
| `research_findings` | — | **8** | **8** |
| `research_evidence_links` | — | **8** | **8** |
| `research_approvals` | — | **5** | **5** |

Integrity checks on **both** live and restored DBs: `orphan_findings=0`, `orphan_evidence_links=0`, `cross_tenant_evidence_links=0`, `orphan_agent_runs=0`, `negative_token_runs=0`, `orphan_approvals=0`, `cross_tenant_approvals=0`, `dup_pending_approvals=0`.

## 3. Redis Persistence & Recovery Verification
Live `competex-redis` inspection:
- `appendonly`: **`yes`** (`aof_enabled: 1`, `aof_last_write_status: ok`)
- `save`: `3600 1 300 100 60 10000` (`rdb_last_bgsave_status: ok`)
- `maxmemory-policy`: **`noeviction`** (prevents silent dropping of JWT revocations, leases, or queued job IDs)
- Production `docker-compose.prod.yml` additionally sets `--save 60 1` alongside `--appendonly yes` on persistent volume `prod_redis_data`.
- **PostgreSQL remains the system of record**: even if Redis is wiped, `JobManager.recover_unfinished_jobs()` and `ResearchExecutionManager.recover_unfinished_executions()` re-queue interrupted runs cleanly from PostgreSQL without losing Phase 10 HITL approval state.

## 4. Migration Rollback Strategy
- Revision `20261219_0013` adds only 5 non-unique composite indexes (`if_not_exists=True`).
- Rollback `alembic downgrade 20261217_0012` drops only those 5 indexes (`if_exists=True`) with zero data loss.
- Reversible cycle `0012 -> 0013 -> 0012 -> 0013` verified automatically in `tests/test_phase11_stage3_performance.py`.
