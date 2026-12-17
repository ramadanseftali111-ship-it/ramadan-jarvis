import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from lib import backup
from lib.sqlite_runtime import SQLiteRuntime


class BackupTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tempdir = tempfile.TemporaryDirectory()
        self.runtime = SQLiteRuntime(Path(self.tempdir.name) / "db.sqlite3")
        with self.runtime.immediate_transaction() as connection:
            connection.execute("CREATE TABLE probe(v TEXT)")

    def tearDown(self) -> None:
        self.tempdir.cleanup()

    def insert(self, value: str) -> None:
        with self.runtime.immediate_transaction() as connection:
            connection.execute("INSERT INTO probe(v) VALUES(?)", (value,))

    def values(self, path: Path | None = None) -> list[str]:
        connection = sqlite3.connect(path or self.runtime.database_path)
        try:
            return [row[0] for row in connection.execute("SELECT v FROM probe ORDER BY rowid")]
        finally:
            connection.close()

    def test_backup_is_consistent_and_listed(self) -> None:
        self.insert("a")
        path = backup.create_backup(self.runtime)
        self.assertTrue(path.is_file())
        self.assertEqual(self.values(path), ["a"])
        listed = backup.list_backups(self.runtime)
        self.assertEqual(listed[0]["name"], path.name)
        self.assertGreater(listed[0]["size"], 0)

    def test_retention_keeps_newest(self) -> None:
        for index in range(5):
            self.insert(str(index))
            backup.create_backup(self.runtime, keep=2)
        self.assertEqual(len(backup.list_backups(self.runtime)), 2)

    def test_restore_recovers_previous_state(self) -> None:
        self.insert("orijinal")
        snapshot = backup.create_backup(self.runtime)
        self.insert("sonradan")
        self.assertEqual(self.values(), ["orijinal", "sonradan"])

        result = backup.restore_backup(self.runtime, snapshot.name)
        self.assertEqual(self.values(), ["orijinal"])
        # the pre-restore copy keeps what was there before restoring
        safety = backup.backup_dir_for(self.runtime) / result["safety_copy"]
        self.assertEqual(self.values(safety), ["orijinal", "sonradan"])

    def test_restore_rejects_traversal_and_unknown(self) -> None:
        with self.assertRaises(FileNotFoundError):
            backup.restore_backup(self.runtime, "..\\..\\somewhere.sqlite3")
        with self.assertRaises(FileNotFoundError):
            backup.restore_backup(self.runtime, "jarvis-does-not-exist.sqlite3")

    def test_due_logic(self) -> None:
        self.assertTrue(backup._due(self.runtime, 24))
        backup.create_backup(self.runtime)
        self.assertFalse(backup._due(self.runtime, 24))
        self.assertTrue(backup._due(self.runtime, 0))


if __name__ == "__main__":
    unittest.main()
