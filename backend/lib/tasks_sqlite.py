"""SQLite access for application tasks.

Every task belongs to exactly one user (`tasks.user_id`). Read, update and
delete operations require the caller's user id and never trust a client value:
the router passes the id of the authenticated session user.
Tasks created before the migration keep `user_id = NULL` and are intentionally
not assigned to anyone, so they are invisible through these methods.
"""

from __future__ import annotations

import re

from lib.sqlite_runtime import SQLiteRuntime


class TasksSQLiteRepository:
    COLUMNS = ("id", "user_id", "title", "description", "priority", "due_date", "status", "created_at", "updated_at")
    # Ownership is never updatable.
    UPDATABLE = frozenset({"title", "priority", "due_date", "status", "updated_at"})

    def __init__(self, runtime: SQLiteRuntime) -> None:
        self.runtime = runtime

    def create(self, task: dict) -> None:
        with self.runtime.immediate_transaction() as connection:
            connection.execute(
                "INSERT INTO tasks(id,user_id,title,description,priority,due_date,status,created_at,updated_at) "
                "VALUES(?,?,?,?,?,?,?,?,?)", tuple(task[name] for name in self.COLUMNS),
            )

    def get(self, task_id: str, user_id: str) -> dict | None:
        with self.runtime.connect() as connection:
            row = connection.execute("SELECT * FROM tasks WHERE id=? AND user_id=?", (task_id, user_id)).fetchone()
        return dict(row) if row else None

    def list(self, user_id: str, status: str | None = None, limit: int = 500) -> list[dict]:
        with self.runtime.connect() as connection:
            if status is None:
                rows = connection.execute(
                    "SELECT * FROM tasks WHERE user_id=? ORDER BY created_at DESC LIMIT ?", (user_id, limit)
                ).fetchall()
            else:
                rows = connection.execute(
                    "SELECT * FROM tasks WHERE user_id=? AND status=? ORDER BY created_at DESC LIMIT ?",
                    (user_id, status, limit),
                ).fetchall()
        return [dict(row) for row in rows]

    def list_system(self, limit: int = 500) -> list[dict]:
        """Automation/system tasks have no owner (user_id NULL); they are never mixed into a user list."""
        with self.runtime.connect() as connection:
            rows = connection.execute(
                "SELECT * FROM tasks WHERE user_id IS NULL ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(row) for row in rows]

    def update(self, task_id: str, user_id: str, changes: dict) -> bool:
        if not changes or not set(changes).issubset(self.UPDATABLE):
            raise ValueError("unsupported task update")
        fields = ",".join(f"{field}=?" for field in changes)
        with self.runtime.immediate_transaction() as connection:
            cursor = connection.execute(
                f"UPDATE tasks SET {fields} WHERE id=? AND user_id=?", (*changes.values(), task_id, user_id)
            )
        return cursor.rowcount == 1

    def delete(self, task_id: str, user_id: str) -> bool:
        with self.runtime.immediate_transaction() as connection:
            cursor = connection.execute("DELETE FROM tasks WHERE id=? AND user_id=?", (task_id, user_id))
        return cursor.rowcount == 1

    def count(self, user_id: str, statuses: tuple[str, ...] | None = None, exclude: tuple[str, ...] = (),
              due_before: str | None = None) -> int:
        clauses = ["user_id=?"]
        values = [user_id]
        if statuses is not None:
            if not statuses:
                return 0
            clauses.append("status IN (" + ",".join("?" for _ in statuses) + ")")
            values.extend(statuses)
        if exclude:
            clauses.append("(status IS NULL OR status NOT IN (" + ",".join("?" for _ in exclude) + "))")
            values.extend(exclude)
        if due_before is not None:
            clauses.append("due_date<?")
            values.append(due_before)
        where = " WHERE " + " AND ".join(clauses)
        with self.runtime.connect() as connection:
            return int(connection.execute("SELECT count(*) FROM tasks" + where, values).fetchone()[0])

    def search(self, text: str, user_id: str, limit: int = 50) -> list[dict]:
        pattern = re.compile(re.escape(text.strip()), re.IGNORECASE)
        with self.runtime.connect() as connection:
            rows = connection.execute(
                "SELECT * FROM tasks WHERE user_id=? ORDER BY created_at DESC", (user_id,)
            )
            found = []
            for row in rows:
                if pattern.search(row["title"] or "") or pattern.search(row["description"] or ""):
                    found.append(dict(row))
                    if len(found) == limit:
                        break
        return found
