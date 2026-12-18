import threading
from pathlib import Path

import pytest

from lib.postgres_migrations import (
    MIGRATION_LOCK_KEY,
    _advisory_lock_id,
    apply_migrations,
    list_migrations,
    migration_checksum,
)
from lib.postgres_runtime import PostgresRuntimeError


class FakeCursor:
    def __init__(self, conn):
        self.conn = conn
        self._rows = []
        self._row = None

    def execute(self, sql, params=None):
        self.conn.calls.append(("execute", sql.strip(), params))
        sqls = sql.strip()
        if sqls.startswith("CREATE TABLE IF NOT EXISTS schema_migrations"):
            self.conn.tables.setdefault("schema_migrations", [])
            self.conn.columns.setdefault("schema_migrations", {"version", "name", "applied_at"})
            return None
        if sqls.startswith("ALTER TABLE schema_migrations ADD COLUMN IF NOT EXISTS checksum"):
            self.conn.columns.setdefault("schema_migrations", set()).add("checksum")
            return None
        if sqls.startswith("SELECT version, name, checksum FROM schema_migrations"):
            rows = []
            for row in self.conn.tables.get("schema_migrations", []):
                rows.append((row.get("version"), row.get("name"), row.get("checksum")))
            self._rows = rows
            return None
        if sqls.startswith("SELECT pg_advisory_lock"):
            self.conn.lock_held = True
            self.conn.lock_events.append(("lock", params[0]))
            return None
        if sqls.startswith("SELECT pg_advisory_unlock"):
            self.conn.lock_held = False
            self.conn.lock_events.append(("unlock", params[0]))
            return None
        if sqls.startswith("INSERT INTO schema_migrations"):
            # params = (version, name, checksum)
            version, name, checksum = params
            if any(r.get("version") == version for r in self.conn.tables["schema_migrations"]):
                return None
            self.conn.tables["schema_migrations"].append({"version": version, "name": name, "checksum": checksum, "applied_at": "now"})
            return None
        if sqls.startswith("UPDATE schema_migrations SET checksum"):
            checksum, name, version = params
            for row in self.conn.tables["schema_migrations"]:
                if row.get("version") == version:
                    row["checksum"] = checksum
                    row["name"] = name
            return None
        # migration SQL statements
        if "FAIL_THIS" in sqls:
            raise RuntimeError("boom")
        self.conn.applied_statements.append(sqls)
        # simulate DDL side effect marker
        if sqls.upper().startswith("CREATE TABLE"):
            name = sqls.split()[5] if sqls.upper().startswith("CREATE TABLE IF NOT EXISTS") else sqls.split()[2]
            name = name.strip("(")
            self.conn.tables.setdefault(name, [])
        return None

    def fetchall(self):
        return list(self._rows)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class FakeTx:
    def __init__(self, conn):
        self.conn = conn

    def __enter__(self):
        self.conn.in_tx = True
        self.conn.tx_depth += 1
        return self.conn

    def __exit__(self, exc_type, exc, tb):
        self.conn.tx_depth -= 1
        self.conn.in_tx = self.conn.tx_depth > 0
        if exc_type:
            self.conn.rollbacks.append(exc_type.__name__)
            # rollback simulated: remove side effects recorded in this tx
            for stmt in list(self.conn.applied_statements):
                if stmt in self.conn.tx_statements:
                    self.conn.applied_statements.remove(stmt)
            self.conn.tx_statements.clear()
        else:
            self.conn.commits.append(True)
            self.conn.tx_statements.clear()
        return False


class FakeConn:
    def __init__(self):
        self.calls = []
        self.tables = {}
        self.columns = {}
        self.applied_statements = []
        self.tx_statements = []
        self.commits = []
        self.rollbacks = []
        self.lock_events = []
        self.lock_held = False
        self.closed = False
        self.in_tx = False
        self.tx_depth = 0

    def cursor(self):
        return FakeCursor(self)

    def transaction(self):
        tx = FakeTx(self)
        # record statements executed during tx by wrapping cursor? easier: mark snapshot
        orig = list(self.applied_statements)
        class _Tx(FakeTx):
            def __enter__(_self):
                _self.conn._tx_snapshot = list(_self.conn.applied_statements)
                return super().__enter__()
            def __exit__(_self, exc_type, exc, tb):
                if exc_type:
                    _self.conn.applied_statements = list(getattr(_self.conn, '_tx_snapshot', []))
                return super().__exit__(exc_type, exc, tb)
        return _Tx(self)

    def commit(self):
        self.commits.append("manual")

    def rollback(self):
        self.rollbacks.append("manual")

    def close(self):
        self.closed = True


class FakeRuntime:
    def __init__(self, conn=None):
        self.conn = conn or FakeConn()
        self.connect_calls = 0

    def connect(self):
        self.connect_calls += 1
        return self.conn

    def connect_raw(self):
        self.connect_calls += 1
        return self.conn


def _write_migration(dir_path: Path, version: str, name: str, body: str) -> Path:
    p = dir_path / f"{version}_{name}.sql"
    p.write_text(body, encoding="utf-8")
    return p


def test_advisory_lock_key_stable():
    a = _advisory_lock_id(MIGRATION_LOCK_KEY)
    b = _advisory_lock_id(MIGRATION_LOCK_KEY)
    assert a == b
    assert 0 <= a < 2**63


def test_apply_migrations_success_and_rerun(tmp_path):
    _write_migration(tmp_path, "0001", "init", "CREATE TABLE IF NOT EXISTS t1(id TEXT);")
    _write_migration(tmp_path, "0002", "more", "CREATE TABLE IF NOT EXISTS t2(id TEXT);")
    conn = FakeConn()
    runtime = FakeRuntime(conn)

    r1 = apply_migrations(runtime, migrations_dir=tmp_path)
    assert r1["applied"] == ["0001", "0002"]
    assert r1["skipped"] == []
    assert conn.closed is True
    assert conn.lock_held is False
    assert ("lock", _advisory_lock_id(MIGRATION_LOCK_KEY)) in conn.lock_events
    assert ("unlock", _advisory_lock_id(MIGRATION_LOCK_KEY)) in conn.lock_events
    assert len(conn.tables["schema_migrations"]) == 2

    # rerun: no new apply
    conn2 = FakeConn()
    conn2.tables = {"schema_migrations": [dict(r) for r in conn.tables["schema_migrations"]]}
    conn2.columns = {"schema_migrations": {"version", "name", "applied_at", "checksum"}}
    runtime2 = FakeRuntime(conn2)
    r2 = apply_migrations(runtime2, migrations_dir=tmp_path)
    assert r2["applied"] == []
    assert r2["skipped"] == ["0001", "0002"]


def test_failed_migration_rolls_back_version_record(tmp_path):
    _write_migration(tmp_path, "0001", "ok", "CREATE TABLE IF NOT EXISTS ok_table(id TEXT);")
    _write_migration(tmp_path, "0002", "bad", "CREATE TABLE IF NOT EXISTS bad_table(id TEXT);\nFAIL_THIS;")
    conn = FakeConn()
    runtime = FakeRuntime(conn)

    with pytest.raises(RuntimeError, match="boom"):
        apply_migrations(runtime, migrations_dir=tmp_path)

    versions = [r["version"] for r in conn.tables.get("schema_migrations", [])]
    assert "0001" in versions
    assert "0002" not in versions
    assert "CREATE TABLE IF NOT EXISTS bad_table(id TEXT)" not in conn.applied_statements
    assert conn.closed is True
    assert conn.lock_held is False


def test_checksum_mismatch_fails_fast(tmp_path):
    p = _write_migration(tmp_path, "0001", "init", "CREATE TABLE IF NOT EXISTS t1(id TEXT);")
    conn = FakeConn()
    runtime = FakeRuntime(conn)
    apply_migrations(runtime, migrations_dir=tmp_path)

    # modify migration after apply
    p.write_text("CREATE TABLE IF NOT EXISTS t1(id TEXT, name TEXT);", encoding="utf-8")
    conn2 = FakeConn()
    conn2.tables = {"schema_migrations": [dict(r) for r in conn.tables["schema_migrations"]]}
    conn2.columns = {"schema_migrations": {"version", "name", "applied_at", "checksum"}}
    runtime2 = FakeRuntime(conn2)
    with pytest.raises(PostgresRuntimeError, match="checksum mismatch"):
        apply_migrations(runtime2, migrations_dir=tmp_path)
    assert conn2.closed is True
    assert conn2.lock_held is False


def test_legacy_missing_checksum_is_backfilled(tmp_path):
    _write_migration(tmp_path, "0001", "init", "CREATE TABLE IF NOT EXISTS t1(id TEXT);")
    conn = FakeConn()
    conn.tables = {"schema_migrations": [{"version": "0001", "name": "0001_init", "checksum": None, "applied_at": "old"}]}
    conn.columns = {"schema_migrations": {"version", "name", "applied_at", "checksum"}}
    runtime = FakeRuntime(conn)
    r = apply_migrations(runtime, migrations_dir=tmp_path)
    assert r["applied"] == []
    assert r["skipped"] == ["0001"]
    assert conn.tables["schema_migrations"][0]["checksum"] == migration_checksum(tmp_path / "0001_init.sql")


def test_concurrent_runners_are_serialized(tmp_path):
    _write_migration(tmp_path, "0001", "init", "CREATE TABLE IF NOT EXISTS t1(id TEXT);")

    lock = threading.Lock()
    state = {"lock_owner": None, "max_parallel": 0, "current": 0}

    class SerialConn(FakeConn):
        def cursor(self):
            outer = self
            class C(FakeCursor):
                def execute(self, sql, params=None):
                    s = sql.strip()
                    if s.startswith("SELECT pg_advisory_lock"):
                        with lock:
                            # simulate advisory lock blocking by actual threading lock
                            acquired = state["lock_owner"] is None
                        # use real threading lock to serialize
                        outer._tlock = getattr(outer, "_tlock", None)
                        return super().execute(sql, params)
                    if s.startswith("SELECT pg_advisory_unlock"):
                        return super().execute(sql, params)
                    return super().execute(sql, params)
            return C(outer)

    # Better concurrency simulation: shared DB state guarded by a real lock, and check no overlap in critical section.
    shared_rows = []

    class SharedConn(FakeConn):
        def __init__(self, real_lock):
            super().__init__()
            self.real_lock = real_lock

        def cursor(self):
            outer = self
            class C(FakeCursor):
                def execute(self, sql, params=None):
                    s = sql.strip()
                    if s.startswith("SELECT pg_advisory_lock"):
                        outer.real_lock.acquire()
                        outer.lock_held = True
                        outer.lock_events.append(("lock", params[0]))
                        with lock:
                            state["current"] += 1
                            state["max_parallel"] = max(state["max_parallel"], state["current"])
                        return None
                    if s.startswith("SELECT pg_advisory_unlock"):
                        with lock:
                            state["current"] -= 1
                        outer.lock_held = False
                        outer.lock_events.append(("unlock", params[0]))
                        outer.real_lock.release()
                        return None
                    if s.startswith("SELECT version, name, checksum FROM schema_migrations"):
                        self._rows = [(r["version"], r["name"], r.get("checksum")) for r in shared_rows]
                        return None
                    if s.startswith("INSERT INTO schema_migrations"):
                        version, name, checksum = params
                        if not any(r.get("version") == version for r in shared_rows):
                            shared_rows.append({"version": version, "name": name, "checksum": checksum})
                        return None
                    if s.startswith("CREATE TABLE IF NOT EXISTS schema_migrations"):
                        return None
                    if s.startswith("ALTER TABLE schema_migrations ADD COLUMN IF NOT EXISTS checksum"):
                        return None
                    if s.startswith("UPDATE schema_migrations SET checksum"):
                        checksum, name, version = params
                        for r in shared_rows:
                            if r["version"] == version:
                                r["checksum"] = checksum
                        return None
                    outer.applied_statements.append(s)
                    return None
            return C(outer)

    real_lock = threading.Lock()
    results = []
    errors = []

    def run():
        try:
            conn = SharedConn(real_lock)
            runtime = FakeRuntime(conn)
            results.append(apply_migrations(runtime, migrations_dir=tmp_path))
        except Exception as e:
            errors.append(e)

    t1 = threading.Thread(target=run)
    t2 = threading.Thread(target=run)
    t1.start(); t2.start(); t1.join(); t2.join()

    assert not errors
    assert len(results) == 2
    # one applied, one skipped
    applied_counts = sorted([len(r["applied"]) for r in results])
    assert applied_counts == [0, 1]
    assert len(shared_rows) == 1
    assert state["max_parallel"] == 1

def test_apply_migrations_logs_start_apply_complete(tmp_path, caplog):
    _write_migration(tmp_path, "0001", "init", "CREATE TABLE IF NOT EXISTS t1(id TEXT);")
    conn = FakeConn()
    runtime = FakeRuntime(conn)
    with caplog.at_level("INFO", logger="jarvis.db.migrations"):
        r = apply_migrations(runtime, migrations_dir=tmp_path)
    assert r["applied"] == ["0001"]
    messages = [rec.message for rec in caplog.records]
    assert any("postgres migrations: start" in m for m in messages)
    assert any("postgres migration apply: version=0001" in m for m in messages)
    assert any("postgres migration applied: version=0001" in m for m in messages)
    assert any("postgres migrations: complete" in m for m in messages)
