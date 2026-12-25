#!/usr/bin/env sh
# Create encrypted PostgreSQL backup (Docker or direct RDS), verify integrity, emit status JSON, prune & ship off-site.
set -eu

BACKUP_DIR="${BACKUP_DIR:-/var/backups/competex}"
POSTGRES_DB="${POSTGRES_DB:-competex}"
POSTGRES_USER="${POSTGRES_USER:-competex_user}"
DOCKER_CONTAINER="${DOCKER_CONTAINER:-}"
DB_HOST="${DB_HOST:-}"
DB_PORT="${DB_PORT:-5432}"
RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-30}"

if [ -z "${BACKUP_ENCRYPTION_KEY:-}" ]; then
  echo "ERROR: BACKUP_ENCRYPTION_KEY is required" >&2
  exit 1
fi

if [ -n "$DOCKER_CONTAINER" ]; then
  RESULT="$(python3 -m app.ops.backup_restore backup \
    --output-dir "$BACKUP_DIR" \
    --database "$POSTGRES_DB" \
    --user "$POSTGRES_USER" \
    --docker-container "$DOCKER_CONTAINER" \
    --encryption-key "$BACKUP_ENCRYPTION_KEY")"
elif [ -n "$DB_HOST" ]; then
  RESULT="$(python3 -m app.ops.backup_restore backup \
    --output-dir "$BACKUP_DIR" \
    --database "$POSTGRES_DB" \
    --user "$POSTGRES_USER" \
    --host "$DB_HOST" \
    --port "$DB_PORT" \
    --encryption-key "$BACKUP_ENCRYPTION_KEY")"
else
  echo "ERROR: Set either DOCKER_CONTAINER (Compose) or DB_HOST (RDS/Postgres)" >&2
  exit 1
fi

echo "$RESULT"
BACKUP_PATH="$(printf '%s' "$RESULT" | python3 -c "import json,sys; print(json.load(sys.stdin)['backup_path'])")"
OFFSITE_BACKEND="local"

if [ -n "${BACKUP_S3_BUCKET:-}" ]; then
  if [ -n "${BACKUP_KMS_KEY_ID:-}" ]; then
    aws s3 cp "$BACKUP_PATH" "s3://${BACKUP_S3_BUCKET}/competex-backups/" --sse aws:kms --sse-kms-key-id "$BACKUP_KMS_KEY_ID"
    aws s3 cp "${BACKUP_PATH}.manifest.json" "s3://${BACKUP_S3_BUCKET}/competex-backups/" --sse aws:kms --sse-kms-key-id "$BACKUP_KMS_KEY_ID"
  else
    aws s3 cp "$BACKUP_PATH" "s3://${BACKUP_S3_BUCKET}/competex-backups/" --sse aws:kms
    aws s3 cp "${BACKUP_PATH}.manifest.json" "s3://${BACKUP_S3_BUCKET}/competex-backups/" --sse aws:kms
  fi
  OFFSITE_BACKEND="s3"
elif [ -n "${BACKUP_GCS_BUCKET:-}" ]; then
  gcloud storage cp "$BACKUP_PATH" "${BACKUP_PATH}.manifest.json" "gs://${BACKUP_GCS_BUCKET}/competex-backups/"
  OFFSITE_BACKEND="gcs"
else
  echo "ADVISORY: No off-site bucket configured; backup retained locally at $BACKUP_PATH"
fi

# Emit latest_backup_status.json for Prometheus competex_last_backup_success_timestamp_seconds
BACKUP_DIR="$BACKUP_DIR" OFFSITE_BACKEND="$OFFSITE_BACKEND" RESULT_JSON="$RESULT" python3 - <<'PY'
import json, os
from pathlib import Path
from app.ops.offsite_storage import write_backup_status_file

meta = json.loads(os.environ["RESULT_JSON"])
meta["offsite_backend"] = os.environ["OFFSITE_BACKEND"]
write_backup_status_file(Path(os.environ["BACKUP_DIR"]), meta)
PY

python3 -m app.ops.backup_restore prune \
  --backup-dir "$BACKUP_DIR" \
  --retention-days "$RETENTION_DAYS"
