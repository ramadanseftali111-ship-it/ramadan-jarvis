"""PostgreSQL migration runner (Phase 5.17, hardened 5.19).

Not wired into app startup. SQLite remains default.
"""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass
from pathlib import Path

from lib.postgres_runtime import PostgresRuntime, PostgresRuntimeError

log = logging.getLogger("jarvis.db.migrations")


MIGRATIONS_DIR = Path(__file__).resolve().parents[1] / "migrations" / "postgres"
MIGRATION_LOCK_KEY = "meris_postgres_schema_migrations"


@dataclass(frozen=True)
class Migration:
    version: str
    name: str
    path: Path
    checksum: str


def migration_checksum(path: Path) -> str:
    data = Path(path).read_bytes()
    return hashlib.sha256(data).hexdigest()


def _advisory_lock_id(key: str) -> int:
    # Stable signed 64-bit key for pg_advisory_lock(bigint).
    digest = hashlib.sha256(key.encode("utf-8")).digest()
    value = int.from_bytes(digest[:8], byteorder="big", signed=False)
    return value % (2**63)


def list_migrations(migrations_dir: Path | None = None) -> list[Migration]:
    base = Path(migrations_dir) if migrations_dir else MIGRATIONS_DIR
    if not base.exists():
        raise FileNotFoundError(f"migrations dir not found: {base}")
    migrations: list[Migration] = []
    for path in sorted(base.glob("*.sql")):
        m = path.name
        if len(m) < 4 or not m[:4].isdigit() or "_" not in m:
            continue
        version = m.split("_", 1)[0]
        migrations.append(
            Migration(version=version, name=path.stem, path=path, checksum=migration_checksum(path))
        )
    versions = [m.version for m in migrations]
    if len(versions) != len(set(versions)):
        raise PostgresRuntimeError(f"Duplicate migration versions: {versions}")
    return migrations


def _split_sql(sql: str) -> list[str]:
    # Simple splitter for our controlled migration SQL (no functions/dollar-quoted blocks/string semicolons).
    parts: list[str] = []
    buf: list[str] = []
    for line in sql.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("--"):
            continue
        buf.append(line)
        if stripped.endswith(";"):
            stmt = "\n".join(buf).strip()
            if stmt:
                parts.append(stmt)
            buf = []
    tail = "\n".join(buf).strip()
    if tail:
        parts.append(tail)
    return parts


def ensure_migrations_table(conn) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
              version TEXT PRIMARY KEY,
              name TEXT,
              applied_at TEXT,
              checksum TEXT
            )
            """
        )
        cur.execute("ALTER TABLE schema_migrations ADD COLUMN IF NOT EXISTS checksum TEXT")


def applied_migrations(conn) -> dict[str, dict[str, str | None]]:
    ensure_migrations_table(conn)
    with conn.cursor() as cur:
        cur.execute("SELECT version, name, checksum FROM schema_migrations")
        rows = cur.fetchall()
    out: dict[str, dict[str, str | None]] = {}
    for version, name, checksum in rows:
        out[str(version)] = {"name": name, "checksum": checksum}
    return out


def _acquire_advisory_lock(conn, lock_id: int) -> None:
    with conn.cursor() as cur:
        cur.execute("SELECT pg_advisory_lock(%s)", (lock_id,))


def _release_advisory_lock(conn, lock_id: int) -> None:
    with conn.cursor() as cur:
        cur.execute("SELECT pg_advisory_unlock(%s)", (lock_id,))


def _verify_applied_checksums(migrations: list[Migration], existing: dict[str, dict[str, str | None]]) -> None:
    for mig in migrations:
        row = existing.get(mig.version)
        if not row:
            continue
        old_checksum = row.get("checksum")
        if old_checksum and old_checksum != mig.checksum:
            raise PostgresRuntimeError(
                f"Migration checksum mismatch for version {mig.version} ({mig.name}). "
                "Applied migration file was modified; refusing to continue."
            )


def apply_migrations(runtime: PostgresRuntime, migrations_dir: Path | None = None) -> dict[str, object]:
    """Apply pending migrations in order.

    Safety properties:
    - session advisory lock prevents concurrent runners
    - each migration runs in its own transaction (rollback on failure)
    - version+checksum recorded only after successful migration transaction
    - previously applied checksum mismatch fails fast
    - uses a dedicated direct connection (not pool) so lock cannot leak into pool
    """
    migrations = list_migrations(migrations_dir)
    lock_id = _advisory_lock_id(MIGRATION_LOCK_KEY)
    applied: list[str] = []
    skipped: list[str] = []

    conn = runtime.connect_raw()
    try:
        _acquire_advisory_lock(conn, lock_id)
        try:
            with conn.transaction():
                ensure_migrations_table(conn)
            existing = applied_migrations(conn)
            try:
                conn.commit()  # close implicit read tx; migration txs must be top-level
            except Exception:
                try:
                    conn.rollback()
                except Exception:
                    pass
            _verify_applied_checksums(migrations, existing)
            pending = [m.version for m in migrations if m.version not in existing]
            log.info("postgres migrations: start (total=%s pending=%s applied_existing=%s)", len(migrations), len(pending), len(existing))

            for mig in migrations:
                row = existing.get(mig.version)
                if row:
                    # Backfill checksum for legacy rows (no checksum recorded yet).
                    if not row.get("checksum"):
                        with conn.transaction():
                            with conn.cursor() as cur:
                                cur.execute(
                                    "UPDATE schema_migrations SET checksum=%s, name=%s WHERE version=%s",
                                    (mig.checksum, mig.name, mig.version),
                                )
                    skipped.append(mig.version)
                    continue

                statements = _split_sql(mig.path.read_text(encoding="utf-8-sig"))
                log.info("postgres migration apply: version=%s name=%s", mig.version, mig.name)
                with conn.transaction():
                    with conn.cursor() as cur:
                        for stmt in statements:
                            cur.execute(stmt)
                        cur.execute(
                            """
                            INSERT INTO schema_migrations(version, name, applied_at, checksum)
                            VALUES (%s, %s, NOW()::text, %s)
                            ON CONFLICT (version) DO NOTHING
                            """,
                            (mig.version, mig.name, mig.checksum),
                        )
                applied.append(mig.version)
                log.info("postgres migration applied: version=%s name=%s", mig.version, mig.name)
        finally:
            try:
                # Release lock on a clean connection state.
                try:
                    conn.rollback()
                except Exception:
                    pass
                _release_advisory_lock(conn, lock_id)
            except Exception:
                # Best effort; closing the dedicated connection releases session locks.
                pass
    finally:
        try:
            conn.close()
        except Exception:
            pass

    result = {"applied": applied, "skipped": skipped, "total": len(migrations)}
    log.info("postgres migrations: complete (applied=%s skipped=%s total=%s)", len(applied), len(skipped), len(migrations))
    return result
