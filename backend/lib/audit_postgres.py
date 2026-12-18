"""PostgreSQL access for append-only audit events.

Separate from SQLite implementation. Not wired into app startup.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from lib.postgres_runtime import PostgresRuntime


def _row_dict(row: Any) -> dict | None:
    if row is None:
        return None
    if isinstance(row, dict):
        return dict(row)
    return dict(row)


class AuditPostgresRepository:
    def __init__(self, runtime: PostgresRuntime) -> None:
        self.runtime = runtime

    def append(self, event: dict) -> None:
        with self.runtime.transaction() as connection:
            with connection.cursor() as cur:
                cur.execute(
                    "INSERT INTO audit_events(id,timestamp,actor,event,entity_type,entity_id,summary,details) "
                    "VALUES(%s,%s,%s,%s,%s,%s,%s,%s)",
                    (event["id"], event["timestamp"], event["actor"], event["event"], event["entity_type"],
                     event["entity_id"], event["summary"], json.dumps(event["details"], ensure_ascii=False)),
                )

    def list_events(self, limit: int, entity_type: str | None = None, entity_id: str | None = None,
                    events: list[str] | None = None) -> list[dict]:
        clauses: list[str] = []
        values: list[Any] = []
        if entity_type:
            clauses.append("entity_type=%s")
            values.append(entity_type)
        if entity_id:
            clauses.append("entity_id=%s")
            values.append(entity_id)
        if events is not None:
            if not events:
                return []
            clauses.append("event IN (" + ",".join("%s" for _ in events) + ")")
            values.extend(events)
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        with self.runtime.connect() as connection:
            with connection.cursor() as cur:
                cur.execute(
                    "SELECT id,timestamp,actor,event,entity_type,entity_id,summary,details FROM audit_events"
                    + where + " ORDER BY timestamp DESC LIMIT %s",
                    (*values, limit),
                )
                rows = cur.fetchall()
        result = [_row_dict(row) for row in rows]
        for event in result:
            event["details"] = json.loads(event["details"]) if event["details"] is not None else {}
        return result

    def count_events(self, events: tuple[str, ...] | None = None, since: datetime | None = None) -> int:
        if events is not None and not events:
            return 0
        clauses: list[str] = []
        values: list[Any] = []
        if events is not None:
            clauses.append("event IN (" + ",".join("%s" for _ in events) + ")")
            values.extend(events)
        if since is not None:
            clauses.append("timestamp>=%s")
            values.append(since.isoformat())
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        with self.runtime.connect() as connection:
            with connection.cursor() as cur:
                cur.execute("SELECT count(*) AS count FROM audit_events" + where, values)
                row = _row_dict(cur.fetchone())
        return int(row["count"])
