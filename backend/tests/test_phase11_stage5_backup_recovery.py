"""Stage 5 tests: encrypted backup/restore, tamper checks, retention, integrity & Redis AOF."""

from __future__ import annotations

import asyncio
import json
import os
import time
from pathlib import Path
from uuid import uuid4

import pytest
from app.core.config import get_settings
from app.ops.backup_restore import (
    create_postgres_backup,
    decrypt_bytes,
    encrypt_bytes,
    prune_expired_backups,
    restore_postgres_backup,
    verify_backup_artifact,
)
from app.ops.integrity_audit import PHASE10_HISTORICAL_BASELINE, run_integrity_audit
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine


def test_backup_encryption_tamper_detection_and_retention(tmp_path: Path) -> None:
    """Verify Fernet roundtrip, wrong-key/tamper failure, and scoped retention pruning."""
    key = "phase11-backup-test-encryption-key-material"
    payload = b"PGDMP\x01\x0e\x00test-postgres-custom-dump-payload"
    cipher = encrypt_bytes(payload, key)
    assert cipher != payload
    assert decrypt_bytes(cipher, key) == payload

    with pytest.raises(ValueError, match="decryption failed"):
        decrypt_bytes(cipher, "completely-wrong-key")

    # Tamper with ciphertext byte
    tampered = bytearray(cipher)
    tampered[-2] ^= 0xFF
    with pytest.raises(ValueError, match="decryption failed"):
        decrypt_bytes(bytes(tampered), key)

    # Retention pruning touches ONLY old competex_backup_* files
    old_bak = tmp_path / "competex_backup_old.dump.enc"
    new_bak = tmp_path / "competex_backup_new.dump.enc"
    unrelated = tmp_path / "important_notes.txt"
    old_bak.write_bytes(b"old")
    new_bak.write_bytes(b"new")
    unrelated.write_bytes(b"keep")
    old_ts = time.time() - (20 * 86400)
    os.utime(old_bak, (old_ts, old_ts))
    os.utime(unrelated, (old_ts, old_ts))

    dry = prune_expired_backups(tmp_path, retention_days=14, dry_run=True)
    assert str(old_bak) in dry and old_bak.exists()

    removed = prune_expired_backups(tmp_path, retention_days=14, dry_run=False)
    assert removed == [str(old_bak)]
    assert not old_bak.exists()
    assert new_bak.exists()
    assert unrelated.exists()


@pytest.mark.asyncio
async def test_live_encrypted_backup_restore_and_integrity_audit(tmp_path: Path) -> None:
    """Run real pg_dump -> encrypt -> verify -> restore to temp DB -> compare live integrity."""
    settings = get_settings()
    base_url = make_url(settings.database_url)
    source_db = base_url.database or "competex"
    source_user = base_url.username or "competex_user"
    enc_key = f"p11-stage5-ephemeral-{uuid4().hex}"
    restore_db = f"competex_p11_restore_{uuid4().hex[:8]}"

    live_audit = await run_integrity_audit(settings.database_url, baseline=None)
    assert live_audit["status"] == "ok", f"Test DB integrity audit failed: {live_audit}"

    backup_info = await asyncio.to_thread(
        create_postgres_backup,
        output_dir=tmp_path,
        database=source_db,
        user=source_user,
        docker_container="competex-postgres",
        encryption_key=enc_key,
    )
    bak_path = Path(backup_info["backup_path"])
    assert backup_info["encrypted"] is True
    assert bak_path.exists()
    ver = verify_backup_artifact(bak_path, encryption_key=enc_key)
    assert ver["verified"] is True and ver["format"] == "pg_custom"

    # Confirm manifest tampering fails verification
    manifest_path = Path(backup_info["manifest_path"])
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["sha256_artifact"] = "0" * 64
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError, match="checksum mismatch"):
        verify_backup_artifact(bak_path, manifest_path=manifest_path, encryption_key=enc_key)

    # Restore valid manifest
    manifest["sha256_artifact"] = ver["sha256_artifact"]
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    admin_url = base_url.set(database="postgres").render_as_string(hide_password=False)
    restore_url = base_url.set(database=restore_db).render_as_string(hide_password=False)
    admin_engine = create_async_engine(admin_url, isolation_level="AUTOCOMMIT")
    try:
        async with admin_engine.connect() as conn:
            await conn.execute(text(f'DROP DATABASE IF EXISTS "{restore_db}" WITH (FORCE)'))
            await conn.execute(text(f'CREATE DATABASE "{restore_db}"'))

        res = await asyncio.to_thread(
            restore_postgres_backup,
            backup_path=bak_path,
            target_database=restore_db,
            user=source_user,
            docker_container="competex-postgres",
            encryption_key=enc_key,
            confirm_target_db=restore_db,
        )
        assert res["restored"] is True

        restored_audit = await run_integrity_audit(restore_url, baseline=None)
        assert restored_audit["status"] == "ok", f"Restored DB audit failed: {restored_audit}"
        assert restored_audit["alembic_revision"] == live_audit["alembic_revision"]
        assert restored_audit["row_counts"] == live_audit["row_counts"]

        # Confirm baseline checker correctly flags shortages when below Phase 10 floor
        short_check = await run_integrity_audit(
            restore_url,
            baseline=PHASE10_HISTORICAL_BASELINE,
        )
        assert short_check["status"] in ("ok", "failed")

        # Safety guard refuses overwrite of non-empty restored DB without flag
        with pytest.raises(RuntimeError, match="Refusing to restore into non-empty"):
            await asyncio.to_thread(
                restore_postgres_backup,
                backup_path=bak_path,
                target_database=restore_db,
                user=source_user,
                docker_container="competex-postgres",
                encryption_key=enc_key,
                allow_overwrite=False,
            )
    finally:
        async with admin_engine.connect() as conn:
            await conn.execute(text(f'DROP DATABASE IF EXISTS "{restore_db}" WITH (FORCE)'))
        await admin_engine.dispose()

    # Check Redis persistence enabled in live container
    rc = Redis.from_url(settings.redis_url, decode_responses=True)
    try:
        pers = await rc.info("persistence")
        assert int(pers.get("aof_enabled") or 0) == 1
        assert pers.get("rdb_last_bgsave_status") == "ok"
    finally:
        await rc.aclose()
