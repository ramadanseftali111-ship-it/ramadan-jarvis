import os
import threading
import time

import pytest

from lib.agent_limiter import PostgresRateLimiter, SQLiteRateLimiter


class FakeCursor:
    def __init__(self, db, fail_on=None):
        self.db = db
        self.fail_on = fail_on
        self._row = None
        self.rowcount = 0

    def execute(self, sql, params=None):
        s = " ".join(sql.strip().split())
        p = params or ()
        self.db.calls.append(s)
        if self.fail_on and self.fail_on in s:
            raise RuntimeError("forced failure")
        if s.startswith("INSERT INTO rate_limit_windows(") and "ON CONFLICT" in s and "RETURNING count" in s:
            key, window_start, now, limit = p
            row = self.db.windows.get((key, window_start))
            if row is None:
                self.db.windows[(key, window_start)] = {"key": key, "window_start": window_start, "count": 1, "updated_at": now}
                self._row = {"count": 1}
            elif row["count"] < limit:
                row["count"] += 1
                row["updated_at"] = now
                self._row = {"count": row["count"]}
            else:
                self._row = None
            return
        if s.startswith("DELETE FROM rate_limit_windows WHERE window_start <"):
            cutoff = p[0]
            for k in [k for k, v in self.db.windows.items() if v["window_start"] < cutoff]:
                del self.db.windows[k]
            self._row = None
            return
        if s.startswith("DELETE FROM rate_limit_windows"):
            self.db.windows.clear()
            self._row = None
            return
        raise NotImplementedError(s)

    def fetchone(self):
        return self._row

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeConn:
    def __init__(self, db, fail_on=None):
        self.db = db
        self.fail_on = fail_on

    def cursor(self):
        return FakeCursor(self.db, fail_on=self.fail_on)

    def close(self):
        return None


class _Ctx:
    def __init__(self, conn):
        self.conn = conn

    def __enter__(self):
        return self.conn

    def __exit__(self, *a):
        return False


class FakeDB:
    def __init__(self):
        self.windows = {}
        self.calls = []


class FakeRuntime:
    def __init__(self, db=None, fail_on=None):
        self.db = db or FakeDB()
        self.fail_on = fail_on

    def connect(self):
        return _Ctx(FakeConn(self.db, fail_on=self.fail_on))


def test_postgres_limiter_invalid_config():
    with pytest.raises(ValueError):
        PostgresRateLimiter(limit=0, window_seconds=10, runtime=FakeRuntime())
    with pytest.raises(ValueError):
        PostgresRateLimiter(limit=1, window_seconds=0, runtime=FakeRuntime())


def test_postgres_limiter_limit_window_and_reset(monkeypatch):
    """FAKE contract test (no real PostgreSQL)."""
    rt = FakeRuntime()
    limiter = PostgresRateLimiter(limit=2, window_seconds=60, runtime=rt)
    monkeypatch.setattr(time, "time", lambda: 1000.0)
    assert limiter.allow("a1|127.0.0.1") == (True, 0.0)
    assert limiter.allow("a1|127.0.0.1") == (True, 0.0)
    allowed, retry = limiter.allow("a1|127.0.0.1")
    assert allowed is False
    assert 0 < retry <= 60

    # different key unaffected
    assert limiter.allow("a2|127.0.0.1")[0] is True

    # window slides
    monkeypatch.setattr(time, "time", lambda: 1061.0)
    assert limiter.allow("a1|127.0.0.1")[0] is True

    # reset clears
    limiter.reset()
    assert rt.db.windows == {}


def test_postgres_limiter_uses_atomic_upsert_sql(monkeypatch):
    rt = FakeRuntime()
    limiter = PostgresRateLimiter(limit=3, window_seconds=60, runtime=rt)
    monkeypatch.setattr(time, "time", lambda: 1000.0)
    assert limiter.allow("k")[0] is True
    sqls = "\n".join(rt.db.calls)
    assert "ON CONFLICT (key, window_start) DO UPDATE" in sqls
    assert "WHERE rate_limit_windows.count < %s" in sqls
    assert "RETURNING count" in sqls
    assert "%s" in sqls
    assert "?" not in sqls


def test_postgres_limiter_fail_closed_on_db_error(monkeypatch):
    """Security: PostgreSQL mode must not silently allow unlimited access on DB errors."""
    db = FakeDB()
    rt = FakeRuntime(db=db, fail_on="INSERT INTO rate_limit_windows")
    limiter = PostgresRateLimiter(limit=10, window_seconds=60, runtime=rt)
    monkeypatch.setattr(time, "time", lambda: 1000.0)
    allowed, retry = limiter.allow("x")
    assert allowed is False
    assert 0 < retry <= 60


def test_postgres_limiter_runtime_none_fail_closed(monkeypatch):
    limiter = PostgresRateLimiter(limit=10, window_seconds=60, runtime=None)
    monkeypatch.setattr(time, "time", lambda: 1000.0)
    allowed, retry = limiter.allow("k")
    assert allowed is False
    assert 0 < retry <= 60


@pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="Real PostgreSQL not available (DATABASE_URL not set)")
def test_real_postgres_rate_limiter_concurrency():
    """REAL DB concurrency test. Runs only when DATABASE_URL is explicitly provided."""
    import sys, pathlib
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    from _pg_real_test_guard import require_isolated_pg_test_target
    require_isolated_pg_test_target()
    from lib.postgres_migrations import apply_migrations
    from lib.postgres_runtime import PostgresRuntime

    runtime = PostgresRuntime()
    apply_migrations(runtime)
    limiter = PostgresRateLimiter(limit=5, window_seconds=120, runtime=runtime)
    limiter.reset()

    key = f"phase534:{time.time_ns()}"
    results = []

    def worker():
        allowed, _ = limiter.allow(key)
        results.append(allowed)

    threads = [threading.Thread(target=worker) for _ in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert sum(1 for r in results if r) == 5
    assert sum(1 for r in results if not r) == 15
    limiter.reset()
    runtime.close()
