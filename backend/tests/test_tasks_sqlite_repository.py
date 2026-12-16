import sqlite3
import sys
from contextlib import closing
import tempfile
import unittest
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from lib.sqlite_runtime import SQLiteRuntime
from lib.sqlite_schema import apply_schema
from lib.tasks_sqlite import TasksSQLiteRepository

USER_A = "11111111-1111-1111-1111-111111111111"
USER_B = "22222222-2222-2222-2222-222222222222"


def task_doc(task_id: str, user_id: str | None, *, status: str = "todo", due: str | None = None,
             title: str = "Görev") -> dict:
    return {"id": task_id, "user_id": user_id, "title": title, "description": "açıklama",
            "priority": "high", "due_date": due, "status": status,
            "created_at": f"2026-01-0{task_id}T00:00:00+00:00",
            "updated_at": f"2026-01-0{task_id}T00:00:00+00:00"}


class TasksSQLiteRepositoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tempdir = tempfile.TemporaryDirectory()
        self.database = Path(self.tempdir.name) / "tasks.sqlite3"
        self.runtime = SQLiteRuntime(self.database)
        apply_schema(self.runtime)
        self.repository = TasksSQLiteRepository(self.runtime)

    def tearDown(self) -> None:
        self.tempdir.cleanup()

    def test_user_scoping_on_every_operation(self) -> None:
        self.repository.create(task_doc("1", USER_A, due="2026-01-01"))
        self.repository.create(task_doc("2", USER_A, status="done"))
        self.repository.create(task_doc("3", USER_B, title="B görevi"))

        self.assertEqual(len(self.repository.list(USER_A)), 2)
        self.assertEqual(len(self.repository.list(USER_B)), 1)
        self.assertEqual(len(self.repository.list(USER_A, status="done")), 1)

        # cross-user reads/updates/deletes must fail exactly like a missing row
        self.assertIsNotNone(self.repository.get("1", USER_A))
        self.assertIsNone(self.repository.get("1", USER_B))
        self.assertFalse(self.repository.update("1", USER_B, {"status": "done"}))
        self.assertFalse(self.repository.delete("1", USER_B))
        self.assertEqual(self.repository.get("1", USER_A)["status"], "todo")

        self.assertTrue(self.repository.update("1", USER_A, {"due_date": None, "status": "done"}))
        self.assertIsNone(self.repository.get("1", USER_A)["due_date"])
        self.assertTrue(self.repository.delete("1", USER_A))
        self.assertFalse(self.repository.delete("1", USER_A))

        self.assertEqual(self.repository.count(USER_A), 1)
        self.assertEqual(self.repository.count(USER_B), 1)
        self.assertEqual(self.repository.count(USER_A, ("done",)), 1)

        self.assertEqual([t["id"] for t in self.repository.search("Görev", USER_A)], ["2"])
        self.assertEqual([t["id"] for t in self.repository.search("B görevi", USER_B)], ["3"])
        self.assertEqual(self.repository.search("B görevi", USER_A), [])

        reopened = TasksSQLiteRepository(SQLiteRuntime(self.database))
        self.assertEqual(len(reopened.list(USER_A)), 1)

        with self.assertRaises(ValueError):
            self.repository.update("2", USER_A, {"id=1; DROP TABLE users;--": "x"})
        with self.assertRaises(ValueError):
            self.repository.update("2", USER_A, {"user_id": USER_B})  # ownership is never updatable

    def test_legacy_rows_without_owner_stay_invisible(self) -> None:
        self.repository.create(task_doc("9", None, title="eski sahipsiz görev"))
        self.assertEqual(self.repository.list(USER_A), [])
        self.assertEqual(self.repository.list(USER_B), [])
        self.assertIsNone(self.repository.get("9", USER_A))
        with closing(sqlite3.connect(self.database)) as connection:
            self.assertEqual(connection.execute("SELECT user_id FROM tasks WHERE id='9'").fetchone(), (None,))

    def test_migration_adds_user_id_keeps_rows_and_is_idempotent(self) -> None:
        self.repository.create(task_doc("1", USER_A))
        self.repository.create(task_doc("2", USER_B))
        with closing(sqlite3.connect(self.database)) as connection:
            connection.execute("DROP INDEX idx_tasks__user_created")
            connection.execute("ALTER TABLE tasks DROP COLUMN user_id")
            connection.commit()
            self.assertNotIn("user_id", [r[1] for r in connection.execute("PRAGMA table_info(tasks)")])
            self.assertEqual(connection.execute("SELECT count(*) FROM tasks").fetchone()[0], 2)

        # backup before migrating, then verify the backup independently
        backup = Path(self.tempdir.name) / "before-migration.backup.sqlite3"
        with closing(sqlite3.connect(self.database)) as source, closing(sqlite3.connect(backup)) as destination:
            source.backup(destination)
        with closing(sqlite3.connect(backup)) as connection:
            self.assertEqual(connection.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(connection.execute("SELECT count(*) FROM tasks").fetchone()[0], 2)

        result = apply_schema(self.runtime)  # re-applies the column migration
        with closing(sqlite3.connect(self.database)) as connection:
            columns = [r[1] for r in connection.execute("PRAGMA table_info(tasks)")]
            self.assertIn("user_id", columns)
            self.assertEqual(connection.execute("SELECT count(*) FROM tasks").fetchone()[0], 2)
            self.assertEqual(connection.execute("SELECT count(*) FROM tasks WHERE user_id IS NULL").fetchone()[0], 2)
            self.assertEqual(connection.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            indexes = [r[0] for r in connection.execute("SELECT name FROM sqlite_schema WHERE type='index' AND tbl_name='tasks'")]
            self.assertIn("idx_tasks__user_created", indexes)
        self.assertEqual(result["table_count"], 37)
        self.assertIn("tasks.user_id", result["column_migrations"]["added_columns"])
        auto_backup = Path(result["column_migrations"]["backup"])
        self.assertTrue(auto_backup.is_file())
        with closing(sqlite3.connect(auto_backup)) as connection:
            self.assertEqual(connection.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(connection.execute("SELECT count(*) FROM tasks").fetchone()[0], 2)

        second = apply_schema(self.runtime)  # idempotent: nothing left to add, no new backup
        self.assertEqual(second["column_migrations"]["added_columns"], [])
        self.assertIsNone(second["column_migrations"]["backup"])


if __name__ == "__main__":
    unittest.main()
