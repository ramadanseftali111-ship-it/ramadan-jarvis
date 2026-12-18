import pytest

from lib.config import validate_postgres_config
from lib.db_backend import get_database_runtime
from lib.postgres_runtime import PostgresRuntime, PostgresRuntimeError, _redact_dsn


def _clear_db_env(monkeypatch):
    for name in ("JARVIS_DB_BACKEND", "DATABASE_URL", "JARVIS_MODE", "JARVIS_PG_CONNECT_TIMEOUT", "JARVIS_PG_POOL_MIN", "JARVIS_PG_POOL_MAX", "JARVIS_PG_POOL_TIMEOUT", "JARVIS_PG_STATEMENT_TIMEOUT_MS", "JARVIS_PG_LOCK_TIMEOUT_MS"):
        monkeypatch.delenv(name, raising=False)


def test_postgres_config_valid_when_url_present(monkeypatch):
    _clear_db_env(monkeypatch)
    monkeypatch.setenv("JARVIS_DB_BACKEND", "postgres")
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pass@example.com:5432/meris?sslmode=require")
    assert validate_postgres_config() == "postgres"


def test_postgres_config_rejects_missing_sslmode(monkeypatch):
    _clear_db_env(monkeypatch)
    monkeypatch.setenv("JARVIS_DB_BACKEND", "postgres")
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pass@example.com:5432/meris")
    with pytest.raises(RuntimeError, match="sslmode=require"):
        validate_postgres_config()


def test_selector_returns_postgres_runtime_skeleton_when_config_valid(monkeypatch):
    _clear_db_env(monkeypatch)
    monkeypatch.setenv("JARVIS_DB_BACKEND", "postgres")
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pass@example.com:5432/meris?sslmode=require")
    get_database_runtime.cache_clear()
    runtime = get_database_runtime()
    assert isinstance(runtime, PostgresRuntime)
    assert runtime.dsn.startswith("postgresql://")
    assert runtime.connect_timeout == 10
    assert runtime.pool_min_size == 1
    assert runtime.pool_max_size == 5
    assert runtime.pool_timeout == 30.0
    assert runtime.statement_timeout_ms == 30000
    assert runtime.lock_timeout_ms == 5000
    get_database_runtime.cache_clear()


def test_postgres_runtime_requires_database_url(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(PostgresRuntimeError, match="DATABASE_URL is required"):
        PostgresRuntime(dsn="")


def test_redact_dsn_masks_password():
    redacted = _redact_dsn("postgresql://user:supersecret@example.com:5432/meris?sslmode=require")
    assert "supersecret" not in redacted
    assert "user:***@" in redacted
    assert "example.com:5432/meris" in redacted


def test_postgres_runtime_health_check_fails_without_real_connection(monkeypatch):
    _clear_db_env(monkeypatch)
    runtime = PostgresRuntime(dsn="postgresql://user:pass@127.0.0.1:1/meris?sslmode=require")
    # No real PostgreSQL service in this environment; expect clear failure (driver/connect/timeout).
    with pytest.raises(Exception) as exc:
        runtime.health_check()
    msg = str(exc.value)
    assert "supersecret" not in msg.lower()
    assert "postgresql" in msg.lower() or "health check failed" in msg.lower() or "psycopg" in msg.lower()


def test_pool_open_close_idempotent_and_transaction_commit_rollback(monkeypatch):
    # Fake psycopg/psycopg_pool so we can verify lifecycle without a real DB.
    class FakeCursor:
        def execute(self, *a, **k): return None
        def fetchone(self): return (1,)
        def __enter__(self): return self
        def __exit__(self, *a): return False

    class FakeTx:
        def __init__(self, conn): self.conn = conn
        def __enter__(self): return self.conn
        def __exit__(self, exc_type, *a):
            if exc_type: self.conn.rolled_back += 1
            else: self.conn.committed += 1
            return False

    class FakeConn:
        def __init__(self): self.committed = 0; self.rolled_back = 0
        def cursor(self): return FakeCursor()
        def transaction(self): return FakeTx(self)

    class FakePoolConnCtx:
        def __init__(self, conn): self.conn = conn
        def __enter__(self): return self.conn
        def __exit__(self, *a): return False

    class FakePool:
        def __init__(self, **kwargs): self.kwargs = kwargs; self.open_calls = 0; self.close_calls = 0; self.opened = False; self.closed = False; self.conn = FakeConn()
        def open(self): self.open_calls += 1; self.opened = True
        def close(self): self.close_calls += 1; self.closed = True
        def connection(self): return FakePoolConnCtx(self.conn)

    fake_pool = FakePool()
    runtime = PostgresRuntime(dsn="postgresql://user:pass@example.com:5432/meris?sslmode=require")
    monkeypatch.setattr(runtime, "create_pool", lambda: fake_pool)

    runtime.open()
    runtime.open()  # idempotent
    assert fake_pool.open_calls == 1

    with runtime.transaction() as conn:
        conn.cursor().execute("SELECT 1")
    assert fake_pool.conn.committed == 1
    assert fake_pool.conn.rolled_back == 0

    with pytest.raises(RuntimeError):
        with runtime.transaction() as conn:
            raise RuntimeError("boom")
    assert fake_pool.conn.committed == 1
    assert fake_pool.conn.rolled_back == 1

    runtime.close()
    runtime.close()  # safe
    assert fake_pool.close_calls == 1
