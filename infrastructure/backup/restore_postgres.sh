#!/usr/bin/env sh
# Controlled PostgreSQL restore script for CompeteX AI disaster recovery.
set -eu

if [ "$#" -lt 2 ]; then
  echo "Usage: $0 <backup_file.dump.enc> <target_database>" >&2
  exit 1
fi

BACKUP_PATH="$1"
TARGET_DB="$2"
POSTGRES_USER="${POSTGRES_USER:-competex_user}"
DOCKER_CONTAINER="${DOCKER_CONTAINER:-competex-prod-postgres}"

if [ -z "${BACKUP_ENCRYPTION_KEY:-}" ]; then
  echo "ERROR: BACKUP_ENCRYPTION_KEY must be set in the environment" >&2
  exit 1
fi

python3 -m app.ops.backup_restore verify \
  --backup-path "$BACKUP_PATH" \
  --encryption-key "$BACKUP_ENCRYPTION_KEY"

python3 -m app.ops.backup_restore restore \
  --backup-path "$BACKUP_PATH" \
  --target-database "$TARGET_DB" \
  --user "$POSTGRES_USER" \
  --docker-container "$DOCKER_CONTAINER" \
  --encryption-key "$BACKUP_ENCRYPTION_KEY" \
  --confirm-target-db "$TARGET_DB"
