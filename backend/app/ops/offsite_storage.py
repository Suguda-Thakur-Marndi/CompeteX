"""Pluggable off-site encrypted backup shipping (local archive, AWS S3, GCS)."""

from __future__ import annotations

import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.ops.backup_restore import sha256_hex


def ship_backup_to_local_archive(
    *,
    backup_path: Path,
    manifest_path: Path | None,
    archive_dir: Path,
) -> dict[str, Any]:
    """Copy verified encrypted artifact + manifest to an isolated off-host/archive directory."""
    if not backup_path.exists():
        raise FileNotFoundError(f"Backup artifact not found: {backup_path}")
    archive_dir.mkdir(parents=True, exist_ok=True)
    dest_bak = archive_dir / backup_path.name
    shutil.copy2(backup_path, dest_bak)
    dest_sha = sha256_hex(dest_bak.read_bytes())
    src_sha = sha256_hex(backup_path.read_bytes())
    if dest_sha != src_sha:
        dest_bak.unlink(missing_ok=True)
        raise RuntimeError("Off-site local archive copy checksum mismatch")
    dest_manifest = None
    if manifest_path and manifest_path.exists():
        dest_manifest = archive_dir / manifest_path.name
        shutil.copy2(manifest_path, dest_manifest)
    return {
        "backend": "local_archive",
        "uploaded": True,
        "destination": str(dest_bak),
        "manifest_destination": str(dest_manifest) if dest_manifest else None,
        "sha256_verified": dest_sha,
        "shipped_at": datetime.now(UTC).isoformat(),
    }


def write_backup_status_file(backup_dir: Path, metadata: dict[str, Any]) -> Path:
    """Persist latest_backup_status.json for Prometheus backup freshness scraping."""
    import json

    backup_dir.mkdir(parents=True, exist_ok=True)
    status_path = backup_dir / "latest_backup_status.json"
    safe_meta = {
        "created_at": metadata.get("created_at") or datetime.now(UTC).isoformat(),
        "shipped_at": metadata.get("shipped_at") or datetime.now(UTC).isoformat(),
        "source_database": metadata.get("source_database"),
        "size_bytes": metadata.get("size_bytes"),
        "sha256_artifact": metadata.get("sha256_artifact"),
        "encrypted": bool(metadata.get("encrypted", False)),
        "offsite_backend": metadata.get("offsite_backend", "local"),
    }
    status_path.write_text(json.dumps(safe_meta, indent=2), encoding="utf-8")
    return status_path


def ship_backup_to_s3(
    *,
    backup_path: Path,
    manifest_path: Path | None,
    bucket: str,
    prefix: str = "competex-backups",
    region: str = "us-east-1",
    kms_key_id: str | None = None,
) -> dict[str, Any]:
    """Upload encrypted backup to KMS-encrypted S3 bucket (gracefully reports if unconfigured)."""
    if not bucket:
        return {"backend": "s3", "uploaded": False, "status": "NOT CONFIGURED"}
    try:
        import boto3  # type: ignore[import-not-found]
    except ImportError:
        return {
            "backend": "s3",
            "uploaded": False,
            "status": "BLOCKED",
            "reason": "boto3 not installed in runtime environment",
        }
    client = boto3.client("s3", region_name=region)
    extra_args: dict[str, str] = {"ServerSideEncryption": "aws:kms"}
    if kms_key_id:
        extra_args["SSEKMSKeyId"] = kms_key_id
    key = f"{prefix.strip('/')}/{backup_path.name}"
    client.upload_file(str(backup_path), bucket, key, ExtraArgs=extra_args)
    if manifest_path and manifest_path.exists():
        m_key = f"{prefix.strip('/')}/{manifest_path.name}"
        client.upload_file(str(manifest_path), bucket, m_key, ExtraArgs=extra_args)
    return {
        "backend": "s3",
        "uploaded": True,
        "kms_key_id": bool(kms_key_id),
        "destination": f"s3://{bucket}/{key}",
        "shipped_at": datetime.now(UTC).isoformat(),
    }


def ship_backup_to_gcs(
    *,
    backup_path: Path,
    manifest_path: Path | None,
    bucket: str,
    prefix: str = "competex-backups",
) -> dict[str, Any]:
    """Upload encrypted backup to Google Cloud Storage (gracefully reports if unconfigured)."""
    if not bucket:
        return {"backend": "gcs", "uploaded": False, "status": "NOT CONFIGURED"}
    try:
        from google.cloud import storage  # type: ignore[import-not-found]
    except ImportError:
        return {
            "backend": "gcs",
            "uploaded": False,
            "status": "BLOCKED",
            "reason": "google-cloud-storage not installed in runtime environment",
        }
    client = storage.Client()
    bkt = client.bucket(bucket)
    key = f"{prefix.strip('/')}/{backup_path.name}"
    bkt.blob(key).upload_from_filename(str(backup_path))
    if manifest_path and manifest_path.exists():
        bkt.blob(f"{prefix.strip('/')}/{manifest_path.name}").upload_from_filename(
            str(manifest_path)
        )
    return {
        "backend": "gcs",
        "uploaded": True,
        "destination": f"gs://{bucket}/{key}",
        "shipped_at": datetime.now(UTC).isoformat(),
    }
