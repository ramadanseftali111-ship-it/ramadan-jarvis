"""SQLite schema migration and TTL cleanup for the desktop migration.

This module is intentionally independent of the MongoDB database module.
It starts from the source_schema.sql design and does not remove or rewrite MongoDB code.
"""

from __future__ import annotations

import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable

try:
    from .sqlite_runtime import SQLiteRuntime
except ImportError:
    from lib.sqlite_runtime import SQLiteRuntime


SCHEMA_TABLES = (
    "status_checks", "tasks", "agents", "actions", "audit_events", "users",
    "sessions", "login_attempts", "agent_enrollments", "plugins", "user_settings",
    "ai_providers", "memory_entries", "ai_agents", "automations", "automation_runs",
    "cron_runs", "chat_messages", "assistant_pending", "diagnostic_runs", "apks",
    "hub_connections", "hub_agents", "hub_tasks", "hub_approvals", "hub_activity",
    "hub_errors", "hub_messages", "hub_events", "model_usage", "hub_webhook_seen",
    "hub_agent_memory", "hub_runs", "hub_oauth_states", "instance", "system_settings",
    "voice_providers",
)

TTL_COLUMNS = (
    ("sessions", "expires_at", 0),
    ("login_attempts", "at", 3600),
    ("agent_enrollments", "expires_at", 7 * 24 * 3600),
    ("cron_runs", "at", 604800),
    ("hub_activity", "at", 60 * 24 * 3600),
    ("model_usage", "at", 90 * 86400),
    ("hub_webhook_seen", "expires_at", 0),
    ("hub_oauth_states", "expires_at", 0),
)

# Source-derived mapping from the SQLite source schema and migration inventory.
# Names are prefixed because MongoDB index names are only collection-scoped;
# SQLite requires index names to be unique within the database.
SOURCE_INDEXES = (
    ("status_checks", "timestamp_desc", (("timestamp", "DESC"),), "normal", None, None),
    ("tasks", "id", (("id", "ASC"),), "unique", None, None),
    ("tasks", "status_created", (("status", "ASC"), ("created_at", "DESC")), "normal", None, None),
    ("tasks", "created_desc", (("created_at", "DESC"),), "normal", None, None),
    ("agents", "id", (("id", "ASC"),), "unique", None, None),
    ("agents", "registered_desc", (("registered_at", "DESC"),), "normal", None, None),
    ("agents", "heartbeat_desc", (("last_heartbeat_at", "DESC"),), "normal", None, None),
    ("actions", "id", (("id", "ASC"),), "unique", None, None),
    ("actions", "status_created", (("status", "ASC"), ("created_at", "DESC")), "normal", None, None),
    ("actions", "status_expires", (("status", "ASC"), ("expires_at", "ASC")), "normal", None, None),
    ("actions", "created_desc", (("created_at", "DESC"),), "normal", None, None),
    ("audit_events", "id", (("id", "ASC"),), "unique", None, None),
    ("audit_events", "timestamp_desc", (("timestamp", "DESC"),), "normal", None, None),
    ("audit_events", "entity_timestamp", (("entity_type", "ASC"), ("entity_id", "ASC"), ("timestamp", "DESC")), "normal", None, None),
    ("users", "id", (("id", "ASC"),), "unique", None, None),
    ("users", "username", (("username", "ASC"),), "unique", None, None),
    ("sessions", "token_hash", (("token_hash", "ASC"),), "unique", None, None),
    ("sessions", "user_id", (("user_id", "ASC"),), "normal", None, None),
    ("sessions", "expires_ttl", (("expires_at", "ASC"),), "ttl", 0, None),
    ("login_attempts", "user_at", (("username", "ASC"), ("at", "DESC")), "normal", None, None),
    ("login_attempts", "ip_at", (("ip", "ASC"), ("at", "DESC")), "normal", None, None),
    ("login_attempts", "at_ttl", (("at", "ASC"),), "ttl", 3600, None),
    ("agent_enrollments", "code_hash", (("code_hash", "ASC"),), "unique", None, None),
    ("agent_enrollments", "expires_ttl", (("expires_at", "ASC"),), "ttl", 604800, None),
    ("plugins", "id", (("id", "ASC"),), "unique", None, None),
    ("plugins", "slug", (("slug", "ASC"),), "unique", None, None),
    ("plugins", "created_desc", (("created_at", "DESC"),), "normal", None, None),
    ("user_settings", "user_id", (("user_id", "ASC"),), "unique", None, None),
    ("ai_providers", "id", (("id", "ASC"),), "unique", None, None),
    ("ai_providers", "slug", (("slug", "ASC"),), "unique", None, None),
    ("memory_entries", "id", (("id", "ASC"),), "unique", None, None),
    ("memory_entries", "user_kind_created", (("user_id", "ASC"), ("kind", "ASC"), ("created_at", "DESC")), "normal", None, None),
    ("memory_entries", "user_created", (("user_id", "ASC"), ("created_at", "DESC")), "normal", None, None),
    ("ai_agents", "id", (("id", "ASC"),), "unique", None, None),
    ("ai_agents", "created", (("created_at", "ASC"),), "normal", None, None),
    ("automations", "id", (("id", "ASC"),), "unique", None, None),
    ("automations", "enabled_next", (("enabled", "ASC"), ("next_run_at", "ASC")), "normal", None, None),
    ("automations", "created", (("created_at", "ASC"),), "normal", None, None),
    ("automation_runs", "id", (("id", "ASC"),), "unique", None, None),
    ("automation_runs", "run_at_desc", (("run_at", "DESC"),), "normal", None, None),
    ("cron_runs", "run_id", (("run_id", "ASC"),), "unique", None, None),
    ("cron_runs", "at_ttl", (("at", "ASC"),), "ttl", 604800, None),
    ("chat_messages", "id", (("id", "ASC"),), "unique", None, None),
    ("chat_messages", "user_created", (("user_id", "ASC"), ("created_at", "DESC")), "normal", None, None),
    ("assistant_pending", "id", (("id", "ASC"),), "unique", None, None),
    ("assistant_pending", "user_status", (("user_id", "ASC"), ("status", "ASC"), ("created_at", "DESC")), "normal", None, None),
    ("diagnostic_runs", "id", (("id", "ASC"),), "unique", None, None),
    ("diagnostic_runs", "created_desc", (("created_at", "DESC"),), "normal", None, None),
    ("apks", "id", (("id", "ASC"),), "unique", None, None),
    ("apks", "sha256", (("sha256", "ASC"),), "normal", None, None),
    ("apks", "uploaded_desc", (("uploaded_at", "DESC"),), "normal", None, None),
    ("hub_connections", "platform", (("platform_slug", "ASC"),), "unique", None, None),
    ("hub_agents", "slug", (("slug", "ASC"),), "unique", None, None),
    ("hub_tasks", "id", (("id", "ASC"),), "unique", None, None),
    ("hub_tasks", "active_key_unique", (("active_key", "ASC"),), "unique", None, {"active_key": {"$type": "string"}}),
    ("hub_tasks", "claim", (("status", "ASC"), ("environment", "ASC"), ("created_at", "ASC")), "normal", None, None),
    ("hub_tasks", "agent_created", (("agent_slug", "ASC"), ("created_at", "DESC")), "normal", None, None),
    ("hub_tasks", "parent", (("parent_id", "ASC"),), "normal", None, None),
    ("hub_tasks", "run", (("run_id", "ASC"),), "normal", None, None),
    ("hub_approvals", "id", (("id", "ASC"),), "unique", None, None),
    ("hub_approvals", "status_created", (("status", "ASC"), ("created_at", "DESC")), "normal", None, None),
    ("hub_activity", "at_desc", (("at", "DESC"),), "normal", None, None),
    ("hub_activity", "agent_at", (("agent_slug", "ASC"), ("at", "DESC")), "normal", None, None),
    ("hub_activity", "at_ttl", (("at", "ASC"),), "ttl", 5184000, None),
    ("hub_errors", "at_desc", (("at", "DESC"),), "normal", None, None),
    ("hub_errors", "agent_at", (("agent_slug", "ASC"), ("at", "DESC")), "normal", None, None),
    ("hub_messages", "at_desc", (("at", "DESC"),), "normal", None, None),
    ("hub_events", "id", (("id", "ASC"),), "unique", None, None),
    ("hub_events", "inbox", (("platform_slug", "ASC"), ("topic", "ASC"), ("processed", "ASC")), "normal", None, None),
    ("hub_events", "received_desc", (("received_at", "DESC"),), "normal", None, None),
    ("model_usage", "source_at", (("source", "ASC"), ("at", "DESC")), "normal", None, None),
    ("model_usage", "at_ttl_90d", (("at", "ASC"),), "ttl", 7776000, None),
    ("hub_webhook_seen", "key", (("key", "ASC"),), "unique", None, None),
    ("hub_webhook_seen", "expires_ttl", (("expires_at", "ASC"),), "ttl", 0, None),
    ("hub_agent_memory", "agent_created", (("agent_slug", "ASC"), ("created_at", "DESC")), "normal", None, None),
    ("hub_runs", "id", (("id", "ASC"),), "unique", None, None),
    ("hub_runs", "created_desc", (("created_at", "DESC"),), "normal", None, None),
    ("hub_oauth_states", "state", (("state_hash", "ASC"),), "unique", None, None),
    ("hub_oauth_states", "expires_ttl", (("expires_at", "ASC"),), "ttl", 0, None),
)


def default_schema_path() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys._MEIPASS) / "architecture" / "sqlite_validation" / "source_schema.sql"
    return Path(__file__).resolve().parents[2] / "architecture" / "sqlite_validation" / "source_schema.sql"


class SQLiteSchemaError(RuntimeError):
    pass


def _repeatable_sql(sql: str) -> str:
    """Make CREATE TABLE/INDEX statements repeatable without editing source SQL."""
    import re

    sql = re.sub(
        r"(?im)^CREATE TABLE (?!IF NOT EXISTS\b)([A-Za-z_][A-Za-z0-9_]*)",
        r"CREATE TABLE IF NOT EXISTS \1",
        sql,
    )
    sql = re.sub(
        r"(?im)^CREATE UNIQUE INDEX (?!IF NOT EXISTS\b)([A-Za-z_][A-Za-z0-9_]*)",
        r"CREATE UNIQUE INDEX IF NOT EXISTS \1",
        sql,
    )
    sql = re.sub(
        r"(?im)^CREATE INDEX (?!IF NOT EXISTS\b)([A-Za-z_][A-Za-z0-9_]*)",
        r"CREATE INDEX IF NOT EXISTS \1",
        sql,
    )
    return sql


def apply_schema(runtime: SQLiteRuntime, schema_path: str | Path | None = None) -> dict[str, object]:
    path = Path(schema_path).expanduser() if schema_path else default_schema_path()
    if not path.is_file():
        raise FileNotFoundError(path)

    sql = _repeatable_sql(path.read_text(encoding="utf-8"))
    with runtime.immediate_transaction() as connection:
        connection.executescript(sql)
    migrations = apply_column_migrations(runtime)

    tables = table_names(runtime)
    missing = sorted(set(SCHEMA_TABLES) - set(tables))
    extra = sorted(set(tables) - set(SCHEMA_TABLES))
    if missing or extra:
        raise SQLiteSchemaError(f"schema table mismatch; missing={missing}, extra={extra}")

    return {
        "schema_path": str(path),
        "table_count": len(tables),
        "missing_tables": missing,
        "extra_tables": extra,
        "column_migrations": migrations,
    }


# Columns added after the source schema was frozen. Applied with ALTER TABLE so
# existing databases keep their rows; the check makes it idempotent.
COLUMN_MIGRATIONS = (
    ("tasks", "user_id", "TEXT"),
    ("agents", "expires_at", "TEXT"),
)

COLUMN_MIGRATION_INDEXES = (
    ("tasks", "idx_tasks__user_created", '("user_id" ASC, "created_at" DESC)'),
)


def apply_column_migrations(runtime: SQLiteRuntime) -> dict[str, object]:
    added: list[str] = []
    backup: str | None = None
    with runtime.connect() as connection:
        pending = [
            (table, column, declaration)
            for table, column, declaration in COLUMN_MIGRATIONS
            if column not in {row[1] for row in connection.execute(f'PRAGMA table_info("{table}")')}
        ]
    if pending:
        backup = _backup_database(runtime)  # a copy of the database before the first schema change
    with runtime.immediate_transaction() as connection:
        for table, column, declaration in pending:
            connection.execute(f'ALTER TABLE "{table}" ADD COLUMN "{column}" {declaration}')
            added.append(f"{table}.{column}")
        for table, name, fields in COLUMN_MIGRATION_INDEXES:
            connection.execute(f'CREATE INDEX IF NOT EXISTS "{name}" ON "{table}" {fields}')
    return {"added_columns": added, "backup": backup, "migration_index_count": len(COLUMN_MIGRATION_INDEXES)}


def _backup_database(runtime: SQLiteRuntime) -> str:
    """Copy the database next to itself (db/backups) before migrating, using the SQLite backup API."""
    import sqlite3
    from datetime import datetime

    backup_dir = runtime.database_path.parent / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    target_path = backup_dir / f"pre-migration-{datetime.now().strftime('%Y%m%d-%H%M%S')}.sqlite3"
    source = sqlite3.connect(runtime.database_path)
    target = sqlite3.connect(target_path)
    try:
        source.backup(target)
    finally:
        target.close()
        source.close()
    return str(target_path)


def table_names(runtime: SQLiteRuntime) -> list[str]:
    with runtime.connect() as connection:
        rows = connection.execute(
            "SELECT name FROM sqlite_schema WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        ).fetchall()
    return [row[0] for row in rows]


def column_names(runtime: SQLiteRuntime, table: str) -> list[str]:
    with runtime.connect() as connection:
        rows = connection.execute(f'PRAGMA table_info("{table}")').fetchall()
    return [row[1] for row in rows]


def verify_schema(runtime: SQLiteRuntime) -> dict[str, object]:
    tables = table_names(runtime)
    missing = sorted(set(SCHEMA_TABLES) - set(tables))
    extra = sorted(set(tables) - set(SCHEMA_TABLES))

    with runtime.connect() as connection:
        foreign_key_errors = connection.execute("PRAGMA foreign_key_check").fetchall()

    return {
        "table_count": len(tables),
        "missing_tables": missing,
        "extra_tables": extra,
        "foreign_key_errors": [tuple(row) for row in foreign_key_errors],
    }


def _managed_index_name(table: str, source_name: str) -> str:
    safe_table = "".join(ch if ch.isalnum() or ch == "_" else "_" for ch in table)
    safe_name = "".join(ch if ch.isalnum() or ch == "_" else "_" for ch in source_name)
    return f"idx_{safe_table}__{safe_name}"


def apply_source_indexes(runtime: SQLiteRuntime) -> dict[str, object]:
    created: list[str] = []
    with runtime.immediate_transaction() as connection:
        for table, source_name, fields, kind, _ttl, partial in SOURCE_INDEXES:
            index_name = _managed_index_name(table, source_name)
            field_sql = ", ".join(f'"{field}" {direction}' for field, direction in fields)
            unique_sql = "UNIQUE " if kind == "unique" else ""
            if partial:
                if set(partial) != {"active_key"}:
                    raise SQLiteSchemaError(f"unsupported partial filter: {partial}")
                partial_sql = ' WHERE typeof("active_key") = \'text\''
            else:
                partial_sql = ""
            connection.execute(
                f'CREATE {unique_sql}INDEX IF NOT EXISTS "{index_name}" '
                f'ON "{table}" ({field_sql}){partial_sql}'
            )
            created.append(index_name)

    return {
        "source_index_count": len(SOURCE_INDEXES),
        "managed_index_count": len(created),
        "unique_index_count": sum(1 for item in SOURCE_INDEXES if item[3] == "unique"),
        "ttl_index_count": sum(1 for item in SOURCE_INDEXES if item[3] == "ttl"),
        "normal_index_count": sum(1 for item in SOURCE_INDEXES if item[3] == "normal"),
        "distinct_managed_name_count": len(set(created)),
    }


def verify_source_indexes(runtime: SQLiteRuntime) -> dict[str, object]:
    managed_names = {_managed_index_name(table, source_name) for table, source_name, *_rest in SOURCE_INDEXES}
    source_schema_unique_names = {
        "uq_users_username",
        "uq_sessions_token_hash",
        "uq_agent_enrollments_code_hash",
        "uq_plugins_slug",
        "uq_ai_providers_slug",
        "uq_hub_tasks_active_key",
    }
    with runtime.connect() as connection:
        existing = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_schema WHERE type='index' AND name NOT LIKE 'sqlite_%'"
            ).fetchall()
        }

    missing = sorted(managed_names - existing)
    duplicate_source_behavior = sorted(existing & source_schema_unique_names)
    extra = sorted(existing - managed_names - source_schema_unique_names)
    return {
        "source_index_count": len(SOURCE_INDEXES),
        "managed_index_count": len(managed_names),
        "missing_managed_indexes": missing,
        "source_schema_unique_indexes": duplicate_source_behavior,
        "extra_indexes": extra,
    }


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def cleanup_ttl(runtime: SQLiteRuntime, now: datetime | None = None) -> dict[str, int]:
    cutoff_time = now or utc_now()
    if cutoff_time.tzinfo is None:
        cutoff_time = cutoff_time.replace(tzinfo=timezone.utc)

    deleted: dict[str, int] = {}
    with runtime.immediate_transaction() as connection:
        for table, column, seconds in TTL_COLUMNS:
            cutoff = cutoff_time - timedelta(seconds=seconds)
            if seconds == 0:
                cursor = connection.execute(
                    f'DELETE FROM "{table}" WHERE "{column}" IS NOT NULL AND "{column}" <= ?',
                    (cutoff_time.isoformat(timespec="seconds"),),
                )
            else:
                cursor = connection.execute(
                    f'DELETE FROM "{table}" WHERE "{column}" IS NOT NULL AND "{column}" <= ?',
                    (cutoff.isoformat(timespec="seconds"),),
                )
            deleted[table] = cursor.rowcount

    return deleted
