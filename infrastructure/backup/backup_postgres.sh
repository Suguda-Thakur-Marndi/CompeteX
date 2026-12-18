#!/usr/bin/env sh
# Automated encrypted PostgreSQL backup script for CompeteX AI production hosts/cron.
set -eu

BACKUP_DIR="${BACKUP_DIR:-/var/backups/competex}"
POSTGRES_DB="${POSTGRES_DB:-competex}"
POSTGRES_USER="${POSTGRES_USER:-competex_user}"
DOCKER_CONTAINER="${DOCKER_CONTAINER:-competex-prod-postgres}"
RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-14}"

if [ -z "${BACKUP_ENCRYPTION_KEY:-}" ]; then
  echo "ERROR: BACKUP_ENCRYPTION_KEY must be set in the environment" >&2
  exit 1
fi

python3 -m app.ops.backup_restore backup \
  --output-dir "$BACKUP_DIR" \
  --database "$POSTGRES_DB" \
  --user "$POSTGRES_USER" \
  --docker-container "$DOCKER_CONTAINER" \
  --encryption-key "$BACKUP_ENCRYPTION_KEY"

python3 -m app.ops.backup_restore prune \
  --backup-dir "$BACKUP_DIR" \
  --retention-days "$RETENTION_DAYS"
