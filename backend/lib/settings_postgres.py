"""PostgreSQL storage for user and system settings sections.

Separate from SQLite implementation. Not wired into app startup.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from lib.postgres_runtime import PostgresRuntime


def _row_dict(row: Any) -> dict | None:
    if row is None:
        return None
    return dict(row) if not isinstance(row, dict) else dict(row)


class SettingsPostgresRepository:
    USER_SECTIONS = frozenset({"general", "voice", "conversation"})
    SYSTEM_SECTIONS = frozenset({"permissions", "internet", "security", "ai_default", "ai_routing"})

    def __init__(self, runtime: PostgresRuntime) -> None:
        self.runtime = runtime

    def _get(self, table: str, key: str, value: str, sections: frozenset[str]) -> dict:
        with self.runtime.connect() as connection:
            with connection.cursor() as cur:
                cur.execute(f"SELECT * FROM {table} WHERE {key}=%s", (value,))
                row = _row_dict(cur.fetchone())
        return {section: json.loads(row[section]) for section in sections if row and row.get(section) is not None}

    def get_user(self, user_id: str) -> dict:
        return self._get("user_settings", "user_id", user_id, self.USER_SECTIONS)

    def get_system(self) -> dict:
        return self._get("system_settings", "_id", "global", self.SYSTEM_SECTIONS)

    def _set(self, table: str, key: str, identity: str, section: str, value: dict, allowed: frozenset[str]) -> None:
        if section not in allowed:
            raise ValueError("unsupported settings section")
        with self.runtime.transaction() as connection:
            with connection.cursor() as cur:
                cur.execute(
                    f"INSERT INTO {table}({key},{section},updated_at) VALUES(%s,%s,%s) "
                    f"ON CONFLICT({key}) DO UPDATE SET {section}=excluded.{section},updated_at=excluded.updated_at",
                    (identity, json.dumps(value, ensure_ascii=False), datetime.now(timezone.utc).isoformat()),
                )

    def set_user(self, user_id: str, section: str, value: dict) -> None:
        self._set("user_settings", "user_id", user_id, section, value, self.USER_SECTIONS)

    def set_system(self, section: str, value: dict) -> None:
        self._set("system_settings", "_id", "global", section, value, self.SYSTEM_SECTIONS)
