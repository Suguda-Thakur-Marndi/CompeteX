"""Encrypted PostgreSQL backup, checksum verification, retention pruning & safe restore CLI."""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet, InvalidToken


def derive_fernet_key(secret: str) -> bytes:
    """Accept a valid Fernet key directly or deterministically derive one via SHA-256."""
    raw = secret.strip().encode("utf-8")
    try:
        Fernet(raw)
        return raw
    except (ValueError, TypeError):
        digest = hashlib.sha256(raw).digest()
        return base64.urlsafe_b64encode(digest)


def encrypt_bytes(data: bytes, encryption_key: str) -> bytes:
    """Encrypt payload with authenticated Fernet (AES-128-CBC + HMAC-SHA256)."""
    return Fernet(derive_fernet_key(encryption_key)).encrypt(data)


def decrypt_bytes(ciphertext: bytes, encryption_key: str) -> bytes:
    """Decrypt authenticated Fernet payload, failing loudly on wrong key or tampering."""
    try:
        return Fernet(derive_fernet_key(encryption_key)).decrypt(ciphertext)
    except InvalidToken as exc:
        raise ValueError("Backup decryption failed: invalid key or tampered payload") from exc


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def verify_backup_artifact(
    backup_path: Path,
    *,
    manifest_path: Path | None = None,
    encryption_key: str | None = None,
) -> dict[str, Any]:
    """Verify backup file checksum, optional decryption integrity, and PGDMP format header."""
    if not backup_path.exists():
        raise FileNotFoundError(f"Backup artifact not found: {backup_path}")
    raw = backup_path.read_bytes()
    actual_cipher_sha = sha256_hex(raw)

    resolved_manifest = manifest_path or backup_path.with_suffix(
        backup_path.suffix + ".manifest.json"
    )
    manifest: dict[str, Any] = {}
    if resolved_manifest.exists():
        manifest = json.loads(resolved_manifest.read_text(encoding="utf-8"))
        expected_sha = manifest.get("sha256_artifact")
        if expected_sha and actual_cipher_sha != expected_sha:
            raise ValueError(
                "Backup artifact checksum mismatch: "
                f"expected {expected_sha}, got {actual_cipher_sha}"
            )

    is_encrypted = bool(manifest.get("encrypted", backup_path.suffix == ".enc"))
    if is_encrypted:
        if not encryption_key:
            raise ValueError("Encryption key required to verify encrypted backup artifact")
        plaintext = decrypt_bytes(raw, encryption_key)
    else:
        plaintext = raw

    actual_plain_sha = sha256_hex(plaintext)
    expected_plain_sha = manifest.get("sha256_plaintext")
    if expected_plain_sha and actual_plain_sha != expected_plain_sha:
        raise ValueError(
            "Decrypted backup checksum mismatch: "
            f"expected {expected_plain_sha}, got {actual_plain_sha}"
        )

    is_pg_custom = plaintext.startswith(b"PGDMP")
    if not plaintext or (not is_pg_custom and b"PostgreSQL" not in plaintext[:4096]):
        raise ValueError("Backup content does not resemble a valid PostgreSQL dump")

    return {
        "verified": True,
        "backup_path": str(backup_path),
        "encrypted": is_encrypted,
        "size_bytes": len(raw),
        "plaintext_size_bytes": len(plaintext),
        "sha256_artifact": actual_cipher_sha,
        "sha256_plaintext": actual_plain_sha,
        "format": "pg_custom" if is_pg_custom else "sql_plain",
    }


def prune_expired_backups(
    backup_dir: Path,
    *,
    retention_days: int,
    dry_run: bool = False,
) -> list[str]:
    """Delete only CompeteX backup artifacts older than retention_days."""
    if retention_days < 1:
        raise ValueError("retention_days must be at least 1")
    if not backup_dir.exists():
        return []
    cutoff = time.time() - (retention_days * 86400)
    candidates: list[Path] = []
    for path in sorted(backup_dir.iterdir()):
        if not path.is_file():
            continue
        if not path.name.startswith("competex_backup_"):
            continue
        if path.stat().st_mtime < cutoff:
            candidates.append(path)
    removed: list[str] = []
    for path in candidates:
        removed.append(str(path))
        if not dry_run:
            path.unlink(missing_ok=True)
    return removed


def create_postgres_backup(
    *,
    output_dir: Path,
    database: str,
    user: str,
    docker_container: str | None = None,
    host: str = "127.0.0.1",
    port: int = 5432,
    password: str | None = None,
    encryption_key: str | None = None,
) -> dict[str, Any]:
    """Dump PostgreSQL using custom format (-Fc), optionally encrypt, and emit SHA-256 manifest."""
    output_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    if docker_container:
        cmd = [
            "docker",
            "exec",
            docker_container,
            "pg_dump",
            "-U",
            user,
            "-d",
            database,
            "-Fc",
            "--no-owner",
            "--no-privileges",
        ]
        env = None
    else:
        import os

        cmd = [
            "pg_dump",
            "-h",
            host,
            "-p",
            str(port),
            "-U",
            user,
            "-d",
            database,
            "-Fc",
            "--no-owner",
            "--no-privileges",
        ]
        env = {**os.environ, "PGPASSWORD": password} if password else None

    proc = subprocess.run(cmd, env=env, capture_output=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"pg_dump failed: {proc.stderr.decode('utf-8', errors='ignore')}")

    plaintext = proc.stdout
    if not plaintext.startswith(b"PGDMP"):
        raise RuntimeError("pg_dump produced unexpected output header (expected PGDMP)")

    encrypted = bool(encryption_key)
    artifact_bytes = encrypt_bytes(plaintext, encryption_key) if encryption_key else plaintext
    ext = ".dump.enc" if encrypted else ".dump"
    artifact_path = output_dir / f"competex_backup_{database}_{stamp}{ext}"
    manifest_path = artifact_path.with_suffix(artifact_path.suffix + ".manifest.json")

    artifact_path.write_bytes(artifact_bytes)
    manifest: dict[str, Any] = {
        "created_at": datetime.now(UTC).isoformat(),
        "source_database": database,
        "format": "pg_custom",
        "encrypted": encrypted,
        "artifact_file": artifact_path.name,
        "size_bytes": len(artifact_bytes),
        "plaintext_size_bytes": len(plaintext),
        "sha256_artifact": sha256_hex(artifact_bytes),
        "sha256_plaintext": sha256_hex(plaintext),
    }
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    verify_backup_artifact(
        artifact_path, manifest_path=manifest_path, encryption_key=encryption_key
    )
    return {**manifest, "backup_path": str(artifact_path), "manifest_path": str(manifest_path)}


def restore_postgres_backup(
    *,
    backup_path: Path,
    target_database: str,
    user: str,
    docker_container: str | None = None,
    host: str = "127.0.0.1",
    port: int = 5432,
    password: str | None = None,
    encryption_key: str | None = None,
    allow_overwrite: bool = False,
    confirm_target_db: str | None = None,
) -> dict[str, Any]:
    """Verify, decrypt, and safely restore a backup into target_database."""
    verification = verify_backup_artifact(backup_path, encryption_key=encryption_key)
    if confirm_target_db and confirm_target_db != target_database:
        raise ValueError("Confirmation database name does not match target_database")

    def _psql_exec(sql: str) -> str:
        if docker_container:
            cmd = [
                "docker",
                "exec",
                docker_container,
                "psql",
                "-U",
                user,
                "-d",
                target_database,
                "-t",
                "-A",
                "-c",
                sql,
            ]
            env = None
        else:
            import os

            cmd = [
                "psql",
                "-h",
                host,
                "-p",
                str(port),
                "-U",
                user,
                "-d",
                target_database,
                "-t",
                "-A",
                "-c",
                sql,
            ]
            env = {**os.environ, "PGPASSWORD": password} if password else None
        proc = subprocess.run(cmd, env=env, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            raise RuntimeError(f"psql check failed: {proc.stderr}")
        return proc.stdout.strip()

    existing_tables = int(
        _psql_exec("SELECT COUNT(*) FROM pg_tables WHERE schemaname = 'public'") or "0"
    )
    if existing_tables > 0 and not allow_overwrite:
        raise RuntimeError(
            f"Refusing to restore into non-empty database '{target_database}' "
            f"({existing_tables} tables found) without --allow-overwrite"
        )

    raw = backup_path.read_bytes()
    plaintext = decrypt_bytes(raw, encryption_key) if verification["encrypted"] else raw

    if docker_container:
        cmd = [
            "docker",
            "exec",
            "-i",
            docker_container,
            "pg_restore",
            "-U",
            user,
            "-d",
            target_database,
            "--clean",
            "--if-exists",
            "--no-owner",
            "--no-privileges",
            "--exit-on-error",
        ]
        env = None
    else:
        import os

        cmd = [
            "pg_restore",
            "-h",
            host,
            "-p",
            str(port),
            "-U",
            user,
            "-d",
            target_database,
            "--clean",
            "--if-exists",
            "--no-owner",
            "--no-privileges",
            "--exit-on-error",
        ]
        env = {**os.environ, "PGPASSWORD": password} if password else None

    proc = subprocess.run(cmd, input=plaintext, env=env, capture_output=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"pg_restore failed: {proc.stderr.decode('utf-8', errors='ignore')}")

    return {
        "restored": True,
        "target_database": target_database,
        "backup_path": str(backup_path),
        "plaintext_size_bytes": len(plaintext),
        "sha256_plaintext": sha256_hex(plaintext),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="CompeteX PostgreSQL Backup & Restore Tool")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_bak = sub.add_parser("backup")
    p_bak.add_argument("--output-dir", required=True)
    p_bak.add_argument("--database", default="competex")
    p_bak.add_argument("--user", default="competex_user")
    p_bak.add_argument("--docker-container", default=None)
    p_bak.add_argument("--host", default="127.0.0.1")
    p_bak.add_argument("--port", type=int, default=5432)
    p_bak.add_argument("--encryption-key", default=None)

    p_ver = sub.add_parser("verify")
    p_ver.add_argument("--backup-path", required=True)
    p_ver.add_argument("--encryption-key", default=None)

    p_res = sub.add_parser("restore")
    p_res.add_argument("--backup-path", required=True)
    p_res.add_argument("--target-database", required=True)
    p_res.add_argument("--user", default="competex_user")
    p_res.add_argument("--docker-container", default=None)
    p_res.add_argument("--encryption-key", default=None)
    p_res.add_argument("--allow-overwrite", action="store_true")
    p_res.add_argument("--confirm-target-db", default=None)

    p_pru = sub.add_parser("prune")
    p_pru.add_argument("--backup-dir", required=True)
    p_pru.add_argument("--retention-days", type=int, default=14)
    p_pru.add_argument("--dry-run", action="store_true")

    args = parser.parse_args(argv)
    if args.cmd == "backup":
        import os

        res = create_postgres_backup(
            output_dir=Path(args.output_dir),
            database=args.database,
            user=args.user,
            docker_container=args.docker_container,
            host=args.host,
            port=args.port,
            password=os.getenv("PGPASSWORD"),
            encryption_key=args.encryption_key,
        )
    elif args.cmd == "verify":
        res = verify_backup_artifact(
            Path(args.backup_path),
            encryption_key=args.encryption_key,
        )
    elif args.cmd == "restore":
        res = restore_postgres_backup(
            backup_path=Path(args.backup_path),
            target_database=args.target_database,
            user=args.user,
            docker_container=args.docker_container,
            encryption_key=args.encryption_key,
            allow_overwrite=args.allow_overwrite,
            confirm_target_db=args.confirm_target_db,
        )
    else:
        removed = prune_expired_backups(
            Path(args.backup_dir),
            retention_days=args.retention_days,
            dry_run=args.dry_run,
        )
        res = {"dry_run": args.dry_run, "removed": removed}
    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
