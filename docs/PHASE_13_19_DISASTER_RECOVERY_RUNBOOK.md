# CompeteX AI — Phase 13 Disaster Recovery Runbook (`19`)

## 1. Recovery Objectives
- **Scheduled encrypted PostgreSQL logical dump (S3 KMS):** RPO `<= 24 h`, RTO `<= 30 min` (`1.44 MB` local drill restored in `5.62 s`).
- **RDS PostgreSQL 16 Multi-AZ + PITR (when provisioned):** RPO `<= 5 min`, RTO `<= 15 min`.
- **Redis loss (ElastiCache / AOF `noeviction`):** PostgreSQL remains system of record; unfinished jobs recover cleanly via worker queue reconciliation.

## 2. Safe Isolated Restore Drill (Never Overwrite Live DB!)
```bash
# 1. Create encrypted dump (use --host/--port + PGPASSWORD for RDS, or --docker-container for Compose)
python -m app.ops.backup_restore backup --output-dir ./backups --database competex --user competex_user --host "$DB_HOST" --port 5432 --encryption-key "$BACKUP_ENCRYPTION_KEY"

# 2. Verify SHA-256 manifest + decryption + PGDMP header
python -m app.ops.backup_restore verify --backup-path ./backups/competex_backup_<stamp>.dump.enc --encryption-key "$BACKUP_ENCRYPTION_KEY"

# 3. Restore strictly into a FRESH isolated database (non-empty target guard refuses overwrite!)
python -m app.ops.backup_restore restore --backup-path ./backups/competex_backup_<stamp>.dump.enc --target-database competex_dr_verify --user competex_user --encryption-key "$BACKUP_ENCRYPTION_KEY"

# 4. Run 20-table integrity & baseline audit
python -m app.ops.integrity_audit --database-url "$DR_VERIFY_DB_URL" --check-phase10-baseline

# 5. Drop temporary verification database after recording evidence
```

## 3. Production Recovery & Terraform State Recovery
- **Database corruption/loss:** Provision fresh RDS instance from latest automated snapshot/PITR (or decrypt S3 KMS dump), run `integrity_audit`, update Secrets Manager `DATABASE_URL`, roll ECS tasks cleanly (`force-new-deployment`), verify `/api/v1/health/database`.
- **Terraform state corruption:** Restore prior version from versioned KMS-encrypted S3 state bucket; verify `terraform plan` shows zero unexpected destructive changes.
- **Failed migration rollback:** Restore pre-deploy snapshot/backup or run `alembic downgrade <prev_rev>` after validating schema reversibility.
