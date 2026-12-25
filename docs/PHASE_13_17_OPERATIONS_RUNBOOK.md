# CompeteX AI — Phase 13 Operations Runbook (`17`)

## Routine Health & Telemetry Checks
- API liveness: `GET /api/v1/health`
- DB / Redis readiness: `GET /api/v1/health/database`, `GET /api/v1/health/redis`
- Detailed snapshot: `GET /api/v1/health/details` (includes `database`, `redis`, `queues`, `secrets`, `backups`, `tls`, sanitized `recent_errors`)
- Prometheus scrape: `GET /api/v1/metrics` with `Authorization: Bearer <METRICS_BEARER_TOKEN>`
- External TLS probe: `python infrastructure/cloud/tls_probe.py --base-url https://<domain> --json-out tls_status.json`
- DB integrity audit: `backend\.venv\Scripts\python.exe -m app.ops.integrity_audit --check-phase10-baseline`

## Incident Playbooks
1. **High 5xx (`CompeteXApiErrorSpike`) / Unhealthy Hosts:** Check CloudWatch `/ecs/competex-<env>` logs, `/health/details`, recent ECS deploy; rollback to `PREV_*` task definition if correlated with a release.
2. **DB Pool Exhaustion (`CompeteXDbPoolExhaustion`) / High RDS CPU:** Inspect slow queries, check `competex_db_pool_checked_out`, enable/scale RDS Proxy or PgBouncer.
3. **Queue Backlog / DLQ (`CompeteXQueueBacklog`):** Inspect worker container logs, `collection_dlq_depth` / `research_dlq_depth`, verify Gemini/OpenAI quotas.
4. **Auth/CSRF/SSO Alert (`CompeteXAuthAnomalySpike`, `CompeteXSessionCsrfOrReuseAlert`, `CompeteXSuspiciousSsoActivity`):** Query `enterprise_audit_events` for `session_reuse_detected`, `sso_login_failed`, `saml_replay_rejected`; revoke affected sessions via `logout-all`.
5. **Backup Stale (`CompeteXBackupFailure`):** Run `backup_and_ship.sh`, confirm `BACKUP_ENCRYPTION_KEY`, IAM S3/KMS perms, and `latest_backup_status.json` timestamp update.
6. **TLS Cert Expiring (`CompeteXCertificateExpiringSoon`):** Verify ACM DNS CNAME validation record in Route 53 or renew Nginx cert and reload.
