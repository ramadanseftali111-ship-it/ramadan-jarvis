"""Database backup, restore and retention for the central server.

Backups use the SQLite online backup API, so they are consistent even while the
server is running. Every backup is integrity-checked before it is kept.
Restoring is an offline operation: stop the server first.
"""

from __future__ import annotations

import asyncio
import logging
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from lib.sqlite_runtime import SQLiteRuntime

log = logging.getLogger("jarvis.backup")
PREFIX = "jarvis-"


def backup_dir_for(runtime: SQLiteRuntime) -> Path:
    return runtime.database_path.parent / "backups"


def _keep() -> int:
    try:
        return max(1, int(os.environ.get("JARVIS_BACKUP_KEEP", "7")))
    except ValueError:
        return 7


def _hours() -> float:
    try:
        return max(0.1, float(os.environ.get("JARVIS_BACKUP_HOURS", "24")))
    except ValueError:
        return 24.0


def create_backup(runtime: SQLiteRuntime, *, keep: int | None = None) -> Path:
    directory = backup_dir_for(runtime)
    directory.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")
    target = directory / f"{PREFIX}{stamp}.sqlite3"
    source = sqlite3.connect(runtime.database_path)
    destination = sqlite3.connect(target)
    try:
        source.backup(destination)
        check = destination.execute("PRAGMA integrity_check").fetchone()[0]
        if check != "ok":
            raise RuntimeError(f"backup integrity check failed: {check}")
    except Exception:
        destination.close()
        source.close()
        target.unlink(missing_ok=True)
        raise
    destination.close()
    source.close()
    prune_backups(directory, keep if keep is not None else _keep())
    return target


def list_backups(runtime: SQLiteRuntime) -> list[dict]:
    directory = backup_dir_for(runtime)
    if not directory.is_dir():
        return []
    rows = []
    for path in sorted(directory.glob(f"{PREFIX}*.sqlite3"), reverse=True):
        stat = path.stat()
        rows.append({
            "name": path.name,
            "size": stat.st_size,
            "modified": datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat(timespec="seconds"),
        })
    return rows


def prune_backups(directory: Path, keep: int) -> list[str]:
    removed = []
    for old in sorted(directory.glob(f"{PREFIX}*.sqlite3"), reverse=True)[keep:]:
        old.unlink(missing_ok=True)
        removed.append(old.name)
    return removed


def restore_backup(runtime: SQLiteRuntime, name: str) -> dict:
    """Restore one backup over the live database file. Stop the server first.

    Safety: the current database is copied to pre-restore-*.sqlite3 before any
    change. The selected backup is integrity-checked, then materialized into a
    temporary database file in the same directory and integrity-checked again.
    Only after the temp copy is verified is it atomically swapped into place
    (os.replace), so an I/O error during materialization never overwrites the
    live database in place.
    """
    directory = backup_dir_for(runtime)
    source = directory / Path(name).name  # basename only: no path traversal
    if not source.name.startswith(PREFIX) or not source.is_file():
        raise FileNotFoundError(name)
    check = sqlite3.connect(source)
    try:
        result = check.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        check.close()
    if result != "ok":
        raise RuntimeError(f"backup is corrupt: {result}")

    safety = directory / f"pre-restore-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%f')}.sqlite3"
    current = sqlite3.connect(runtime.database_path)
    copy = sqlite3.connect(safety)
    try:
        current.backup(copy)
    finally:
        copy.close()
        current.close()

    # Materialize into a temp file first; only swap into place after verification.
    tmp_target = directory / f".restore-tmp-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%f')}.sqlite3"
    origin = sqlite3.connect(source)
    target = sqlite3.connect(tmp_target)
    try:
        origin.backup(target)
        target.commit()
        integrity = target.execute("PRAGMA integrity_check").fetchone()[0]
        if integrity != "ok":
            raise RuntimeError(f"restored temp copy failed integrity check: {integrity}")
    except Exception:
        target.close()
        origin.close()
        tmp_target.unlink(missing_ok=True)
        raise
    target.close()
    origin.close()

    try:
        os.replace(tmp_target, runtime.database_path)
    except Exception:
        tmp_target.unlink(missing_ok=True)
        raise
    return {"restored": source.name, "safety_copy": safety.name}


def _due(runtime: SQLiteRuntime, hours: float) -> bool:
    rows = list_backups(runtime)
    if not rows:
        return True
    newest = datetime.fromisoformat(rows[0]["modified"])
    return (datetime.now(timezone.utc) - newest).total_seconds() >= hours * 3600


async def backup_loop(runtime: SQLiteRuntime) -> None:
    """Periodic backup task started by the server lifespan.
    Takes a backup when the newest one is older than JARVIS_BACKUP_HOURS (default 24)."""
    while True:
        try:
            if await asyncio.to_thread(_due, runtime, _hours()):
                path = await asyncio.to_thread(create_backup, runtime)
                log.info("veritabanı yedeği alındı: %s", path.name)
        except Exception:
            log.exception("veritabanı yedeği alınamadı")
        await asyncio.sleep(3600)
