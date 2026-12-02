"""Online WAL-safe SQLite backup, integrity check, pruning, and restore CLI.

Usage:
    python tools/backup_db.py backup --keep 7
    python tools/backup_db.py restore --backup-file data/backups/x_intelligence_20261201T200000Z.db --force
"""
from __future__ import annotations

import argparse
import os
import shutil
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

_BASE_DIR = Path(__file__).resolve().parent.parent
_DEFAULT_DB = _BASE_DIR / "data" / "x_intelligence.db"
_DEFAULT_BACKUP_DIR = _BASE_DIR / "data" / "backups"


def resolve_db_path(explicit: str | None = None) -> Path:
    if explicit:
        return Path(explicit)
    env_path = os.getenv("SENTIAI_DB_PATH", "").strip()
    return Path(env_path) if env_path else _DEFAULT_DB


def verify_sqlite_integrity(db_path: Path) -> str:
    if not db_path.exists():
        raise FileNotFoundError(f"SQLite file not found: {db_path}")
    conn = sqlite3.connect(str(db_path))
    try:
        row = conn.execute("PRAGMA integrity_check;").fetchone()
        result = str(row[0]) if row else "unknown"
        if result.lower() != "ok":
            raise RuntimeError(f"SQLite integrity check failed for {db_path}: {result}")
        return result
    finally:
        conn.close()


def create_backup(db_path: Path, backup_dir: Path, keep: int = 7) -> Path:
    """Create an atomic hot backup via SQLite's online backup API and prune old files."""
    if not db_path.exists():
        raise FileNotFoundError(f"Source database does not exist: {db_path}")

    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    dest = backup_dir / f"{db_path.stem}_{stamp}{db_path.suffix}"
    counter = 1
    while dest.exists():
        dest = backup_dir / f"{db_path.stem}_{stamp}_{counter}{db_path.suffix}"
        counter += 1

    src_conn = sqlite3.connect(str(db_path))
    dst_conn = sqlite3.connect(str(dest))
    try:
        with dst_conn:
            src_conn.backup(dst_conn)
    finally:
        dst_conn.close()
        src_conn.close()

    verify_sqlite_integrity(dest)

    if keep > 0:
        existing = sorted(
            backup_dir.glob(f"{db_path.stem}_*{db_path.suffix}"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        for stale in existing[keep:]:
            stale.unlink(missing_ok=True)

    return dest


def restore_backup(backup_file: Path, db_path: Path, *, force: bool = False) -> Path:
    """Verify backup integrity and atomically restore it to ``db_path``."""
    verify_sqlite_integrity(backup_file)
    if db_path.exists() and not force:
        raise FileExistsError(f"Target database already exists ({db_path}); pass --force to overwrite.")

    db_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_target = db_path.with_suffix(f"{db_path.suffix}.restoring")
    shutil.copy2(backup_file, tmp_target)
    for sidecar_ext in ("-wal", "-shm"):
        Path(f"{db_path}{sidecar_ext}").unlink(missing_ok=True)
    tmp_target.replace(db_path)
    verify_sqlite_integrity(db_path)
    return db_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="SQLite backup and restore utility for X Intelligence.")
    sub = parser.add_subparsers(dest="command", required=True)

    bkp = sub.add_parser("backup", help="Create a verified hot backup.")
    bkp.add_argument("--db-path", default="", help="Override SQLite database path")
    bkp.add_argument("--backup-dir", default=str(_DEFAULT_BACKUP_DIR), help="Backup destination directory")
    bkp.add_argument("--keep", type=int, default=7, help="Number of recent backups to retain (0 keeps all)")

    rst = sub.add_parser("restore", help="Verify and restore a backup snapshot.")
    rst.add_argument("--backup-file", required=True, help="Backup file to restore")
    rst.add_argument("--db-path", default="", help="Target SQLite database path")
    rst.add_argument("--force", action="store_true", help="Overwrite existing target database")

    args = parser.parse_args(argv)
    try:
        db = resolve_db_path(args.db_path or None)
        if args.command == "backup":
            out = create_backup(db, Path(args.backup_dir), keep=args.keep)
            print(f"Backup created and verified: {out}")
            return 0
        if args.command == "restore":
            out = restore_backup(Path(args.backup_file), db, force=args.force)
            print(f"Database restored and verified: {out}")
            return 0
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
