"""Database backup, restore and retention.

SQLite: online backup API, integrity-checked, offline restore.
PostgreSQL: pg_dump/pg_restore based file backups (separate from SQLite path), guarded.
No PostgreSQL backup/restore is executed against a real DB in this phase.
"""

from __future__ import annotations

import asyncio
import logging
import os
import shutil
import sqlite3
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from lib.sqlite_runtime import SQLiteRuntime

log = logging.getLogger("jarvis.backup")
PREFIX = "jarvis-"
PG_PREFIX = "jarvis-pg-"


def backup_dir_for(runtime: SQLiteRuntime) -> Path:
    return runtime.database_path.parent / "backups"


def backup_dir_for_postgres(runtime=None) -> Path:
    # Use explicit data dir when available; avoid CWD surprises.
    base = os.environ.get("JARVIS_BACKUP_DIR")
    if base and base.strip():
        return Path(base.strip()).expanduser()
    data_dir = os.environ.get("JARVIS_DATA_DIR")
    if data_dir and data_dir.strip():
        return Path(data_dir.strip()).expanduser() / "backups" / "postgres"
    try:
        from lib.sqlite_runtime import default_sqlite_path
        return default_sqlite_path().parent / "backups" / "postgres"
    except Exception:
        return Path.home() / ".local" / "share" / "com.ramadan.jarvis" / "backups" / "postgres"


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


def _due_postgres(runtime, hours: float) -> bool:
    rows = list_postgres_backups(runtime)
    if not rows:
        return True
    directory = backup_dir_for_postgres(runtime)
    for row in rows:
        name = row.get("name")
        if not name:
            continue
        path = directory / Path(name).name
        try:
            _verify_postgres_dump(path)
        except Exception:
            continue
        newest = datetime.fromisoformat(row["modified"])
        return (datetime.now(timezone.utc) - newest).total_seconds() >= hours * 3600
    return True


async def backup_loop(runtime) -> None:
    """Periodic backup task started by the server lifespan.

    SQLite: local file backup (online backup API).
    PostgreSQL: pg_dump custom-format backup when runtime/config is available.
    Unknown runtime: safe no-op.
    """
    if isinstance(runtime, SQLiteRuntime):
        while True:
            try:
                if await asyncio.to_thread(_due, runtime, _hours()):
                    path = await asyncio.to_thread(create_backup, runtime)
                    log.info("veritabani yedegi alindi: %s", path.name)
            except Exception:
                log.exception("veritabani yedegi alinamadi")
            await asyncio.sleep(3600)

    try:
        from lib.postgres_runtime import PostgresRuntime
    except Exception:
        PostgresRuntime = None  # type: ignore[assignment]

    if PostgresRuntime is not None and isinstance(runtime, PostgresRuntime):
        while True:
            try:
                url = _pg_database_url(runtime)
                if not url:
                    log.warning("postgres backup skipped: DATABASE_URL missing")
                elif await asyncio.to_thread(_due_postgres, runtime, _hours()):
                    path = await asyncio.to_thread(create_postgres_backup, runtime)
                    log.info("postgres veritabani yedegi alindi: %s", path.name)
            except Exception:
                log.exception("postgres veritabani yedegi alinamadi")
            await asyncio.sleep(3600)

    log.warning("backup loop skipped: unsupported runtime for backup loop")
    return

# ---------------- PostgreSQL (separate, guarded) ----------------

def _pg_dump_exe() -> str:
    return os.environ.get("JARVIS_PG_DUMP_BIN", "pg_dump")


def _pg_restore_exe() -> str:
    return os.environ.get("JARVIS_PG_RESTORE_BIN", "pg_restore")


def _pg_database_url(runtime=None) -> str:
    url = getattr(runtime, "database_url", None)
    if url:
        return str(url)
    from lib.config import database_url
    return database_url()


def _redact_cmd(cmd: list[str]) -> list[str]:
    redacted = []
    for part in cmd:
        if part.startswith("postgres://") or part.startswith("postgresql://"):
            redacted.append("<redacted-database-url>")
        else:
            redacted.append(part)
    return redacted


def list_postgres_backups(runtime=None) -> list[dict]:
    directory = backup_dir_for_postgres(runtime)
    if not directory.is_dir():
        return []
    rows = []
    for path in sorted(directory.glob(f"{PG_PREFIX}*.dump"), reverse=True):
        stat = path.stat()
        rows.append({
            "name": path.name,
            "size": stat.st_size,
            "modified": datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat(timespec="seconds"),
        })
    return rows


def prune_postgres_backups(directory: Path, keep: int) -> list[str]:
    removed = []
    for old in sorted(directory.glob(f"{PG_PREFIX}*.dump"), reverse=True)[keep:]:
        old.unlink(missing_ok=True)
        removed.append(old.name)
    return removed


def _verify_postgres_dump(path: Path) -> None:
    if not path.is_file():
        raise RuntimeError("backup file was not created")
    size = path.stat().st_size
    if size <= 0:
        raise RuntimeError("backup file is empty")
    with path.open("rb") as f:
        header = f.read(5)
    # pg_dump custom format files begin with 'PGDMP'
    if header != b"PGDMP":
        raise RuntimeError("backup file format validation failed")


def create_postgres_backup(runtime=None, *, keep: int | None = None, runner=subprocess.run) -> Path:
    """Create a PostgreSQL custom-format dump. Does not connect via psycopg.

    Safety: uses subprocess pg_dump; URL is not logged. Caller must not run against real DB
    unless explicitly intended.
    """
    url = _pg_database_url(runtime)
    if not url:
        raise RuntimeError("DATABASE_URL is required for PostgreSQL backup")
    from lib.config import require_secure_postgres_url
    require_secure_postgres_url(url)

    directory = backup_dir_for_postgres(runtime)
    directory.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")
    final_target = directory / f"{PG_PREFIX}{stamp}.dump"
    tmp_target = directory / f"{PG_PREFIX}{stamp}.tmp"
    cmd = [_pg_dump_exe(), "--format=custom", "--file", str(tmp_target), "--dbname", url]
    try:
        result = runner(cmd, capture_output=True, text=True, check=False)
    except FileNotFoundError as e:
        tmp_target.unlink(missing_ok=True)
        raise RuntimeError("pg_dump executable not found") from e
    except Exception:
        tmp_target.unlink(missing_ok=True)
        raise
    if getattr(result, "returncode", 1) != 0:
        tmp_target.unlink(missing_ok=True)
        err = (getattr(result, "stderr", "") or "").strip()
        safe_err = err.replace(url, "<redacted-database-url>")
        raise RuntimeError(f"pg_dump failed: {safe_err[:500]}")
    try:
        _verify_postgres_dump(tmp_target)
        os.replace(tmp_target, final_target)
    except Exception:
        tmp_target.unlink(missing_ok=True)
        final_target.unlink(missing_ok=True)
        raise
    prune_postgres_backups(directory, keep if keep is not None else _keep())
    return final_target


def restore_postgres_backup(runtime=None, name: str = "", *, confirm: str = "", runner=subprocess.run) -> dict:
    """Guarded PostgreSQL restore from a custom-format dump.

    Safety guards:
    - explicit confirm must equal the backup filename
    - refuses path traversal / unknown file / invalid format
    - does NOT run automatically; intended for offline/controlled use only
    """
    if not name:
        raise ValueError("backup name is required")
    if confirm != name:
        raise RuntimeError("restore confirmation mismatch; restore refused")
    url = _pg_database_url(runtime)
    if not url:
        raise RuntimeError("DATABASE_URL is required for PostgreSQL restore")
    from lib.config import require_secure_postgres_url
    require_secure_postgres_url(url)

    directory = backup_dir_for_postgres(runtime)
    source = directory / Path(name).name
    if not source.name.startswith(PG_PREFIX) or source.suffix != ".dump" or not source.is_file():
        raise FileNotFoundError(name)
    _verify_postgres_dump(source)

    # Safety copy: create a fresh dump before restore attempt.
    safety = create_postgres_backup(runtime, keep=_keep(), runner=runner)

    cmd = [_pg_restore_exe(), "--clean", "--if-exists", "--no-owner", "--no-privileges", "--dbname", url, str(source)]
    try:
        result = runner(cmd, capture_output=True, text=True, check=False)
    except FileNotFoundError as e:
        raise RuntimeError("pg_restore executable not found") from e
    if getattr(result, "returncode", 1) != 0:
        err = (getattr(result, "stderr", "") or "").strip()
        safe_err = err.replace(url, "<redacted-database-url>")
        raise RuntimeError(f"pg_restore failed: {safe_err[:500]}")
    return {"restored": source.name, "safety_copy": safety.name}


def list_backups_for_runtime(runtime) -> list[dict]:
    if isinstance(runtime, SQLiteRuntime):
        return list_backups(runtime)
    return list_postgres_backups(runtime)


def create_backup_for_runtime(runtime, *, keep: int | None = None) -> Path:
    if isinstance(runtime, SQLiteRuntime):
        return create_backup(runtime, keep=keep)
    return create_postgres_backup(runtime, keep=keep)


def restore_backup_for_runtime(runtime, name: str, *, confirm: str = "") -> dict:
    if isinstance(runtime, SQLiteRuntime):
        if confirm and confirm != name:
            raise RuntimeError("restore confirmation mismatch; restore refused")
        return restore_backup(runtime, name)
    return restore_postgres_backup(runtime, name=name, confirm=confirm)
