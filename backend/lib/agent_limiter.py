"""Rate limiter for the Windows agent protocol.

Primary mode is SQLite-backed fixed-window counters so multiple uvicorn workers/processes
sharing the same DB see the same limit. Falls back to in-memory sliding window if DB
is unavailable (e.g. during isolated unit tests without DB context).
It runs AFTER token validation.
"""

from __future__ import annotations

import os
import sqlite3
import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException


class SlidingWindowLimiter:
    def __init__(self, limit: int, window_seconds: float, clock=time.monotonic) -> None:
        if limit < 1 or window_seconds <= 0:
            raise ValueError("limit and window must be positive")
        self.limit = limit
        self.window = float(window_seconds)
        self.clock = clock
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str) -> tuple[bool, float]:
        """Returns (allowed, retry_after_seconds)."""
        now = self.clock()
        with self._lock:
            hits = self._hits[key]
            while hits and hits[0] <= now - self.window:
                hits.popleft()
            if len(hits) >= self.limit:
                return False, max(0.0, hits[0] + self.window - now)
            hits.append(now)
            return True, 0.0

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


class SQLiteRateLimiter:
    """Shared fixed-window limiter persisted in SQLite (works across processes)."""

    def __init__(self, limit: int, window_seconds: int, db_path_provider=None) -> None:
        if limit < 1 or window_seconds <= 0:
            raise ValueError("limit and window must be positive")
        self.limit = int(limit)
        self.window = int(window_seconds)
        self._db_path_provider = db_path_provider

    def _db_path(self):
        if self._db_path_provider:
            return self._db_path_provider()
        # Use a dedicated DB file next to the main isolated DB so it works across
        # processes/workers without conflicting with strict schema validation.
        try:
            from lib.sqlite_runtime import default_sqlite_path
            return default_sqlite_path().with_name("rate_limit.sqlite3")
        except Exception:
            return Path(os.environ.get("JARVIS_SQLITE_PATH", "rate_limit.sqlite3")).with_name("rate_limit.sqlite3")

    def _connect(self):
        path = self._db_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(str(path), timeout=5, isolation_level=None)
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("PRAGMA busy_timeout=5000")
        con.execute(
            "CREATE TABLE IF NOT EXISTS rate_limit_windows ("
            "  key TEXT NOT NULL,"
            "  window_start INTEGER NOT NULL,"
            "  count INTEGER NOT NULL,"
            "  updated_at REAL NOT NULL,"
            "  PRIMARY KEY(key, window_start)"
            ")"
        )
        return con

    def allow(self, key: str) -> tuple[bool, float]:
        now = time.time()
        window_start = int(now // self.window) * self.window
        retry_after = float(window_start + self.window - now)
        try:
            con = self._connect()
        except Exception:
            return _fallback.allow(key)
        try:
            with con:
                con.execute("BEGIN IMMEDIATE")
                row = con.execute(
                    "SELECT count FROM rate_limit_windows WHERE key=? AND window_start=?",
                    (key, window_start),
                ).fetchone()
                count = int(row[0]) if row else 0
                if count >= self.limit:
                    # opportunistic cleanup of old windows
                    con.execute("DELETE FROM rate_limit_windows WHERE window_start < ?", (window_start - self.window * 2,))
                    return False, max(0.0, retry_after)
                if row:
                    con.execute(
                        "UPDATE rate_limit_windows SET count=count+1, updated_at=? WHERE key=? AND window_start=?",
                        (now, key, window_start),
                    )
                else:
                    con.execute(
                        "INSERT INTO rate_limit_windows(key, window_start, count, updated_at) VALUES(?,?,1,?)",
                        (key, window_start, now),
                    )
                con.execute("DELETE FROM rate_limit_windows WHERE window_start < ?", (window_start - self.window * 2,))
                return True, 0.0
        except Exception:
            return _fallback.allow(key)
        finally:
            try:
                con.close()
            except Exception:
                pass

    def reset(self) -> None:
        try:
            con = self._connect()
            try:
                con.execute("DELETE FROM rate_limit_windows")
            finally:
                con.close()
        except Exception:
            pass
        _fallback.reset()


class PostgresRateLimiter:
    """Shared fixed-window limiter persisted in PostgreSQL (works across processes).

    Uses the existing PostgresRuntime connection pool. Backend-selected by get_agent_limiter().
    """

    def __init__(self, limit: int, window_seconds: int, runtime=None) -> None:
        if limit < 1 or window_seconds <= 0:
            raise ValueError("limit and window must be positive")
        self.limit = int(limit)
        self.window = int(window_seconds)
        self.runtime = runtime

    def allow(self, key: str) -> tuple[bool, float]:
        now = time.time()
        window_start = int(now // self.window) * self.window
        retry_after = float(window_start + self.window - now)
        runtime = self.runtime
        if runtime is None:
            # Security: do not silently allow unlimited access when PG limiter is misconfigured.
            return False, max(0.0, retry_after)
        try:
            tx = getattr(runtime, "transaction", None)
            ctx = tx() if callable(tx) else runtime.connect()
            with ctx as conn:
                with conn.cursor() as cur:
                    # Atomic fixed-window increment: only increments when under limit.
                    cur.execute(
                        """
                        INSERT INTO rate_limit_windows(key, window_start, count, updated_at)
                        VALUES (%s, %s, 1, %s)
                        ON CONFLICT (key, window_start) DO UPDATE
                        SET count = rate_limit_windows.count + 1, updated_at = EXCLUDED.updated_at
                        WHERE rate_limit_windows.count < %s
                        RETURNING count
                        """,
                        (key, window_start, now, self.limit),
                    )
                    row = cur.fetchone()
                    # Opportunistic cleanup of old windows (best-effort, same window math as SQLite).
                    cur.execute(
                        "DELETE FROM rate_limit_windows WHERE window_start < %s",
                        (window_start - self.window * 2,),
                    )
            if row is not None:
                return True, 0.0
            return False, max(0.0, retry_after)
        except Exception:
            # Security: PostgreSQL mode must fail closed (no unlimited-access fallback).
            return False, max(0.0, retry_after)

    def reset(self) -> None:
        runtime = self.runtime
        if runtime is not None:
            try:
                tx = getattr(runtime, "transaction", None)
                ctx = tx() if callable(tx) else runtime.connect()
                with ctx as conn:
                    with conn.cursor() as cur:
                        cur.execute("DELETE FROM rate_limit_windows")
            except Exception:
                pass
        _fallback.reset()


def _positive_env(name: str, default: int) -> int:
    try:
        return max(1, int(os.environ.get(name, str(default))))
    except ValueError:
        return default


_limit = _positive_env("JARVIS_AGENT_RATE_LIMIT", 120)
_window = _positive_env("JARVIS_AGENT_RATE_WINDOW", 60)
_fallback = SlidingWindowLimiter(_limit, _window)
_limiter = None
_limiter_lock = threading.Lock()


def get_agent_limiter():
    """Return backend-aware agent limiter (SQLite default, Postgres when configured)."""
    global _limiter
    if _limiter is not None:
        return _limiter
    with _limiter_lock:
        if _limiter is not None:
            return _limiter
        from lib.config import validate_postgres_config
        backend = validate_postgres_config()
        if backend == "postgres":
            from lib.db_backend import get_database_runtime
            _limiter = PostgresRateLimiter(_limit, _window, runtime=get_database_runtime())
        else:
            _limiter = SQLiteRateLimiter(_limit, _window)
        return _limiter


def reset_agent_limiter_for_tests() -> None:
    """Reset cached limiter (used by db_backend test reset)."""
    global _limiter
    with _limiter_lock:
        lim = _limiter
        _limiter = None
    if lim is not None and hasattr(lim, "reset"):
        try:
            lim.reset()
        except Exception:
            pass


class _AgentLimiterProxy:
    def allow(self, key: str):
        return get_agent_limiter().allow(key)

    def reset(self):
        reset_agent_limiter_for_tests()


agent_limiter = _AgentLimiterProxy()


def enforce_agent_limit(request, agent_id: str) -> None:
    """Raises 429 (with Retry-After) when one agent floods an endpoint from one IP."""
    from lib.security import client_ip

    limiter = agent_limiter
    if isinstance(limiter, _AgentLimiterProxy):
        limiter = get_agent_limiter()
    allowed, retry_after = limiter.allow(f"{agent_id}|{client_ip(request)}")
    if not allowed:
        raise HTTPException(status_code=429, detail="?ok fazla istek; k?sa s?re sonra tekrar deneyin",
                            headers={"Retry-After": str(int(retry_after) + 1)})
