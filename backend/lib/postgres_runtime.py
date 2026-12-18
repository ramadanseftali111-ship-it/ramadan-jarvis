"""PostgreSQL runtime skeleton (Phase 1, hardened).

This module does NOT make PostgreSQL active by default. SQLite remains the default.
It provides a minimal, safer runtime object for future repository migration.
"""

from __future__ import annotations

import threading
from contextlib import contextmanager
from typing import Any, Iterator

from lib.config import (
    database_url,
    pg_connect_timeout_seconds,
    pg_lock_timeout_ms,
    pg_pool_max_size,
    pg_pool_min_size,
    pg_pool_timeout_seconds,
    pg_statement_timeout_ms,
)


class PostgresRuntimeError(RuntimeError):
    pass


def _redact_dsn(value: str) -> str:
    """Redact credentials from a DSN/URL for safe error messages."""
    raw = (value or "").strip()
    if not raw:
        return "<empty>"
    try:
        from urllib.parse import urlsplit, urlunsplit

        parts = urlsplit(raw)
        if "@" in parts.netloc:
            userinfo, host = parts.netloc.rsplit("@", 1)
            user = userinfo.split(":", 1)[0] if userinfo else ""
            safe_user = f"{user}:***@" if user else "***@"
            netloc = safe_user + host
        else:
            netloc = parts.netloc
        # drop query values (may contain secrets)
        return urlunsplit((parts.scheme, netloc, parts.path, "", ""))
    except Exception:
        return "<redacted-dsn>"


def _import_psycopg():
    try:
        import psycopg  # type: ignore
        from psycopg_pool import ConnectionPool  # type: ignore
    except Exception as exc:  # pragma: no cover - depends on optional dependency
        raise PostgresRuntimeError(
            "PostgreSQL backend selected but psycopg/psycopg_pool is not installed. "
            "Install psycopg/psycopg_pool in a supported environment before enabling postgres."
        ) from exc
    return psycopg, ConnectionPool


def _dict_row_factory():
    try:
        from psycopg.rows import dict_row  # type: ignore
        return dict_row
    except Exception:
        return None


class PostgresRuntime:
    def __init__(self, dsn: str | None = None) -> None:
        self.dsn = (dsn or database_url()).strip()
        if not self.dsn:
            raise PostgresRuntimeError("DATABASE_URL is required for PostgreSQL runtime")
        self.connect_timeout = pg_connect_timeout_seconds()
        self.pool_min_size = pg_pool_min_size()
        self.pool_max_size = pg_pool_max_size()
        self.pool_timeout = pg_pool_timeout_seconds()
        self.statement_timeout_ms = pg_statement_timeout_ms()
        self.lock_timeout_ms = pg_lock_timeout_ms()
        self._pool: Any = None
        self._lock = threading.RLock()

    def _safe_error(self, prefix: str, exc: Exception) -> PostgresRuntimeError:
        # Do not include raw DSN/credentials; psycopg messages may contain them.
        return PostgresRuntimeError(f"{prefix} ({type(exc).__name__}) for {_redact_dsn(self.dsn)}")

    def _conn_kwargs(self) -> dict[str, Any]:
        options = f"-c statement_timeout={int(self.statement_timeout_ms)} -c lock_timeout={int(self.lock_timeout_ms)}"
        kwargs: dict[str, Any] = {
            "connect_timeout": self.connect_timeout,
            "options": options,
        }
        row_factory = _dict_row_factory()
        if row_factory is not None:
            kwargs["row_factory"] = row_factory
        return kwargs

    def _pool_kwargs(self) -> dict[str, Any]:
        # TLS is controlled by DATABASE_URL (sslmode=require/verify-* enforced by config validation).
        return {
            "conninfo": self.dsn,
            "min_size": self.pool_min_size,
            "max_size": self.pool_max_size,
            "timeout": self.pool_timeout,
            "kwargs": self._conn_kwargs(),
            "open": False,
        }

    def create_pool(self):
        _, ConnectionPool = _import_psycopg()
        return ConnectionPool(**self._pool_kwargs())

    def open(self) -> None:
        with self._lock:
            if self._pool is None:
                try:
                    self._pool = self.create_pool()
                except Exception as exc:
                    raise self._safe_error("Failed to create PostgreSQL pool", exc) from exc
            pool = self._pool
        try:
            is_closed = bool(getattr(pool, "closed", False))
            if is_closed:
                with self._lock:
                    self._pool = self.create_pool()
                    pool = self._pool
            is_opened = bool(getattr(pool, "opened", False))
            open_fn = getattr(pool, "open", None)
            if callable(open_fn) and not is_opened:
                open_fn()
        except Exception as exc:
            msg = str(exc).lower()
            if "already open" in msg or "already opened" in msg:
                return
            raise self._safe_error("Failed to open PostgreSQL pool", exc) from exc

    def close(self) -> None:
        with self._lock:
            pool = self._pool
            self._pool = None
        if pool is None:
            return
        try:
            close = getattr(pool, "close", None)
            if callable(close):
                close()
        except Exception as exc:
            raise self._safe_error("Failed to close PostgreSQL pool", exc) from exc

    @contextmanager
    def connect(self) -> Iterator[Any]:
        """Return a direct connection (non-pooled). Closes on exit."""
        psycopg, _ = _import_psycopg()
        conn = None
        try:
            conn = psycopg.connect(self.dsn, **self._conn_kwargs())
            yield conn
        except PostgresRuntimeError:
            raise
        except Exception as exc:
            raise self._safe_error("Failed to connect to PostgreSQL", exc) from exc
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass

    def connect_raw(self):
        """Return a direct raw connection (caller must close). Used by migration runner."""
        psycopg, _ = _import_psycopg()
        try:
            return psycopg.connect(self.dsn, **self._conn_kwargs())
        except PostgresRuntimeError:
            raise
        except Exception as exc:
            raise self._safe_error("Failed to connect to PostgreSQL", exc) from exc

    @contextmanager
    def connection(self) -> Iterator[Any]:
        """Borrow a pooled connection. Returns connection to pool on exit."""
        self.open()
        assert self._pool is not None
        try:
            with self._pool.connection() as conn:
                yield conn
        except PostgresRuntimeError:
            raise
        except Exception as exc:
            # psycopg/pool exceptions may contain DSN; redact.
            raise self._safe_error("PostgreSQL connection operation failed", exc) from exc

    @contextmanager
    def transaction(self) -> Iterator[Any]:
        """Run a DB transaction on a pooled connection. Commit on success, rollback on error."""
        with self.connection() as conn:
            try:
                with conn.transaction():
                    yield conn
            except PostgresRuntimeError:
                raise
            except Exception:
                # conn.transaction() handles rollback; re-raise original exception.
                raise

    @contextmanager
    def immediate_transaction(self) -> Iterator[Any]:
        """Compatibility alias for SQLiteRuntime API. PostgreSQL has no BEGIN IMMEDIATE."""
        with self.transaction() as conn:
            yield conn

    def health_check(self) -> dict[str, Any]:
        """Run a minimal connectivity check. Requires psycopg and a reachable PostgreSQL server."""
        psycopg, _ = _import_psycopg()
        try:
            with psycopg.connect(self.dsn, **self._conn_kwargs()) as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT 1")
                    one = cur.fetchone()[0]
                    cur.execute("SELECT current_database(), current_user")
                    db_name, db_user = cur.fetchone()
        except PostgresRuntimeError:
            raise
        except Exception as exc:
            raise self._safe_error("PostgreSQL health check failed", exc) from exc
        return {
            "ok": one == 1,
            "backend": "postgres",
            "database": db_name,
            "user": db_user,
            "connect_timeout_seconds": self.connect_timeout,
            "pool_min_size": self.pool_min_size,
            "pool_max_size": self.pool_max_size,
            "pool_timeout_seconds": self.pool_timeout,
            "statement_timeout_ms": self.statement_timeout_ms,
            "lock_timeout_ms": self.lock_timeout_ms,
        }
