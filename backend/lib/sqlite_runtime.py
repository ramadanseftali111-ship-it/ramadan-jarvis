"""Standalone SQLite runtime for the Windows desktop migration.

This module does not replace or import the MongoDB database layer.
It provides isolated SQLite connection, backup, transaction and feature checks.
"""

from __future__ import annotations

import os
import sqlite3
import sys
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator


MIN_SQLITE_VERSION = (3, 38, 0)


class SQLiteRuntimeError(RuntimeError):
    pass


class UnsupportedSQLiteRuntime(SQLiteRuntimeError):
    pass


def _tuple_version(value: str) -> tuple[int, ...]:
    return tuple(int(part) for part in value.split(".") if part.isdigit())


def default_sqlite_path() -> Path:
    override = os.environ.get("JARVIS_SQLITE_PATH")
    if override:
        return Path(override).expanduser()

    if sys.platform == "win32":
        local_app_data = os.environ.get("LOCALAPPDATA")
        if not local_app_data:
            raise SQLiteRuntimeError("LOCALAPPDATA is unavailable for the Windows SQLite data directory")
        return Path(local_app_data) / "com.ramadan.jarvis" / "db" / "jarvis.sqlite3"

    data_home = os.environ.get("XDG_DATA_HOME")
    base = Path(data_home).expanduser() if data_home else Path.home() / ".local" / "share"
    return base / "com.ramadan.jarvis" / "db" / "jarvis.sqlite3"


class SQLiteRuntime:
    def __init__(
        self,
        database_path: str | os.PathLike[str] | None = None,
        *,
        busy_timeout_ms: int = 5000,
        foreign_keys: bool = True,
        check_same_thread: bool = True,
    ) -> None:
        if busy_timeout_ms < 0:
            raise ValueError("busy_timeout_ms must be non-negative")

        self.database_path = Path(database_path).expanduser() if database_path else default_sqlite_path()
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self.busy_timeout_ms = busy_timeout_ms
        self.foreign_keys = foreign_keys
        self.check_same_thread = check_same_thread

    def check_runtime(self) -> dict[str, object]:
        version_text = sqlite3.sqlite_version
        version = _tuple_version(version_text)
        missing: list[str] = []

        if version < MIN_SQLITE_VERSION:
            missing.append(f"SQLite >= {'.'.join(map(str, MIN_SQLITE_VERSION))} required; found {version_text}")

        if not hasattr(sqlite3.Connection, "backup"):
            missing.append("Connection.backup")

        connection = sqlite3.connect(":memory:")
        try:
            connection.execute("PRAGMA foreign_keys=ON")
            if connection.execute("PRAGMA foreign_keys").fetchone()[0] != 1:
                missing.append("foreign_keys pragma")

            if connection.execute("SELECT json_valid('{\"a\":1}')").fetchone()[0] != 1:
                missing.append("JSON functions")

            connection.execute("CREATE TABLE _runtime_check(id INTEGER PRIMARY KEY, value TEXT)")
            row = connection.execute("INSERT INTO _runtime_check(value) VALUES ('ok') RETURNING id, value").fetchone()
            if row is None:
                missing.append("RETURNING")

            connection.commit()
            connection.execute("BEGIN IMMEDIATE")
            connection.execute("ROLLBACK")
        except sqlite3.Error as exc:
            missing.append(f"SQLite runtime probe: {exc}")
        finally:
            connection.close()

        if missing:
            raise UnsupportedSQLiteRuntime("; ".join(missing))

        return {
            "python_version": sys.version.split()[0],
            "sqlite_version": version_text,
            "backup_supported": hasattr(sqlite3.Connection, "backup"),
            "json_supported": True,
            "returning_supported": True,
            "foreign_keys_supported": True,
            "begin_immediate_supported": True,
        }

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(
            str(self.database_path),
            timeout=self.busy_timeout_ms / 1000,
            isolation_level=None,
            check_same_thread=self.check_same_thread,
        )
        connection.row_factory = sqlite3.Row
        try:
            connection.execute(f"PRAGMA busy_timeout={int(self.busy_timeout_ms)}")
            connection.execute(f"PRAGMA foreign_keys={'ON' if self.foreign_keys else 'OFF'}")
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute("PRAGMA synchronous=FULL")
            yield connection
        finally:
            connection.close()

    def health_check(self) -> dict[str, object]:
        with self.connect() as connection:
            integrity = connection.execute("PRAGMA integrity_check").fetchone()[0]
            journal_mode = connection.execute("PRAGMA journal_mode").fetchone()[0]
            foreign_keys = connection.execute("PRAGMA foreign_keys").fetchone()[0]
            busy_timeout = connection.execute("PRAGMA busy_timeout").fetchone()[0]
            json_valid = connection.execute("SELECT json_valid('{\"ok\":true}')").fetchone()[0]
            backup_supported = hasattr(sqlite3.Connection, "backup")

        return {
            "database_path": str(self.database_path),
            "integrity_check": integrity,
            "journal_mode": str(journal_mode),
            "foreign_keys": int(foreign_keys),
            "busy_timeout_ms": int(busy_timeout),
            "json_valid": int(json_valid),
            "backup_supported": backup_supported,
        }

    @contextmanager
    def immediate_transaction(self) -> Iterator[sqlite3.Connection]:
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                yield connection
            except BaseException:
                connection.rollback()
                raise
            else:
                connection.commit()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Common contract alias. Preserves SQLite BEGIN IMMEDIATE semantics."""
        with self.immediate_transaction() as connection:
            yield connection

    def backup_to(self, destination: str | os.PathLike[str]) -> Path:
        destination_path = Path(destination).expanduser()
        destination_path.parent.mkdir(parents=True, exist_ok=True)

        with self.connect() as source:
            destination_connection = sqlite3.connect(str(destination_path))
            try:
                source.backup(destination_connection)
                destination_connection.execute("PRAGMA integrity_check").fetchone()
            finally:
                destination_connection.close()

        return destination_path

    def restore_from(self, source_backup: str | os.PathLike[str]) -> None:
        source_path = Path(source_backup).expanduser()
        if not source_path.is_file():
            raise FileNotFoundError(source_path)

        source_connection = sqlite3.connect(str(source_path))
        try:
            integrity = source_connection.execute("PRAGMA integrity_check").fetchone()[0]
            if integrity != "ok":
                raise SQLiteRuntimeError(f"backup integrity check failed: {integrity}")

            with self.connect() as destination:
                source_connection.backup(destination)
        finally:
            source_connection.close()

    def close(self) -> None:
        with self.connect() as connection:
            connection.execute("PRAGMA optimize")
