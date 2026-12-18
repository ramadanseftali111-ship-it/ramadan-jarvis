"""PostgreSQL access for application tasks.

Separate from SQLite implementation. Not wired into app startup.
Keeps same public contract as TasksSQLiteRepository.
"""

from __future__ import annotations

import re
from typing import Any

from lib.postgres_runtime import PostgresRuntime


def _row_dict(row: Any) -> dict | None:
    if row is None:
        return None
    if isinstance(row, dict):
        return dict(row)
    return dict(row)


class TasksPostgresRepository:
    COLUMNS = ("id", "user_id", "title", "description", "priority", "due_date", "status", "created_at", "updated_at")
    # Ownership is never updatable.
    UPDATABLE = frozenset({"title", "priority", "due_date", "status", "updated_at"})

    def __init__(self, runtime: PostgresRuntime) -> None:
        self.runtime = runtime

    def create(self, task: dict) -> None:
        with self.runtime.transaction() as connection:
            with connection.cursor() as cur:
                cur.execute(
                    "INSERT INTO tasks(id,user_id,title,description,priority,due_date,status,created_at,updated_at) "
                    "VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    tuple(task[name] for name in self.COLUMNS),
                )

    def get(self, task_id: str, user_id: str) -> dict | None:
        with self.runtime.connect() as connection:
            with connection.cursor() as cur:
                cur.execute("SELECT * FROM tasks WHERE id=%s AND user_id=%s", (task_id, user_id))
                row = _row_dict(cur.fetchone())
        return row

    def list(self, user_id: str, status: str | None = None, limit: int = 500) -> list[dict]:
        with self.runtime.connect() as connection:
            with connection.cursor() as cur:
                if status is None:
                    cur.execute(
                        "SELECT * FROM tasks WHERE user_id=%s ORDER BY created_at DESC LIMIT %s",
                        (user_id, limit),
                    )
                else:
                    cur.execute(
                        "SELECT * FROM tasks WHERE user_id=%s AND status=%s ORDER BY created_at DESC LIMIT %s",
                        (user_id, status, limit),
                    )
                rows = cur.fetchall()
        return [_row_dict(row) for row in rows]

    def list_system(self, limit: int = 500) -> list[dict]:
        """Automation/system tasks have no owner (user_id NULL); they are never mixed into a user list."""
        with self.runtime.connect() as connection:
            with connection.cursor() as cur:
                cur.execute(
                    "SELECT * FROM tasks WHERE user_id IS NULL ORDER BY created_at DESC LIMIT %s",
                    (limit,),
                )
                rows = cur.fetchall()
        return [_row_dict(row) for row in rows]

    def update(self, task_id: str, user_id: str, changes: dict) -> bool:
        if not changes or not set(changes).issubset(self.UPDATABLE):
            raise ValueError("unsupported task update")
        fields = ",".join(f"{field}=%s" for field in changes)
        with self.runtime.transaction() as connection:
            with connection.cursor() as cur:
                cur.execute(
                    f"UPDATE tasks SET {fields} WHERE id=%s AND user_id=%s",
                    (*changes.values(), task_id, user_id),
                )
                return cur.rowcount == 1

    def delete(self, task_id: str, user_id: str) -> bool:
        with self.runtime.transaction() as connection:
            with connection.cursor() as cur:
                cur.execute("DELETE FROM tasks WHERE id=%s AND user_id=%s", (task_id, user_id))
                return cur.rowcount == 1

    def count(self, user_id: str, statuses: tuple[str, ...] | None = None, exclude: tuple[str, ...] = (),
              due_before: str | None = None) -> int:
        clauses = ["user_id=%s"]
        values: list[Any] = [user_id]
        if statuses is not None:
            if not statuses:
                return 0
            clauses.append("status IN (" + ",".join("%s" for _ in statuses) + ")")
            values.extend(statuses)
        if exclude:
            clauses.append("(status IS NULL OR status NOT IN (" + ",".join("%s" for _ in exclude) + "))")
            values.extend(exclude)
        if due_before is not None:
            clauses.append("due_date<%s")
            values.append(due_before)
        where = " WHERE " + " AND ".join(clauses)
        with self.runtime.connect() as connection:
            with connection.cursor() as cur:
                cur.execute("SELECT count(*) AS count FROM tasks" + where, values)
                row = _row_dict(cur.fetchone())
        return int(row["count"])

    def search(self, text: str, user_id: str, limit: int = 50) -> list[dict]:
        pattern = re.compile(re.escape(text.strip()), re.IGNORECASE)
        with self.runtime.connect() as connection:
            with connection.cursor() as cur:
                cur.execute("SELECT * FROM tasks WHERE user_id=%s ORDER BY created_at DESC", (user_id,))
                rows = cur.fetchall()
        found: list[dict] = []
        for raw in rows:
            row = _row_dict(raw)
            if pattern.search(row.get("title") or "") or pattern.search(row.get("description") or ""):
                found.append(row)
                if len(found) == limit:
                    break
        return found
