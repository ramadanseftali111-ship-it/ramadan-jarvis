"""Database backend selector/factory.

Default is SQLite for backward-compatible local/desktop behavior.
PostgreSQL runtime skeleton exists, but repository wiring/migration is not enabled in startup.
This module is the central composition root for runtime lifecycle.
"""

from __future__ import annotations

import threading
from functools import lru_cache

from lib.config import validate_db_backend, validate_postgres_config
from lib.db_runtime import DatabaseRuntime
from lib.sqlite_runtime import SQLiteRuntime

_runtime_lock = threading.Lock()
_sqlite_bootstrapped = False


def get_db_backend_name() -> str:
    """Return validated backend name for app startup. Raises on unsafe/unsupported selection."""
    return validate_db_backend()


@lru_cache(maxsize=1)
def get_database_runtime() -> DatabaseRuntime:
    """Return the configured database runtime singleton.

    - sqlite: returns SQLiteRuntime (default, desktop/local)
    - postgres: returns PostgresRuntime (config-validated). Repository wiring/migration
      is not enabled by startup; callers must use controlled integration points.
    """
    backend = validate_postgres_config()
    if backend == "sqlite":
        return SQLiteRuntime()
    if backend == "postgres":
        from lib.postgres_runtime import PostgresRuntime

        return PostgresRuntime()
    raise RuntimeError(f"Unsupported database backend: {backend!r}")


def initialize_runtime_for_app(*, apply_postgres_migrations: bool = False) -> DatabaseRuntime:
    """Controlled app/runtime bootstrap point.

    SQLite: preserves existing schema bootstrap behavior.
    PostgreSQL: validates config and creates runtime; migrations are only applied when explicitly requested.
    """
    global _sqlite_bootstrapped
    backend = validate_postgres_config()
    runtime = get_database_runtime()
    if backend == "sqlite":
        with _runtime_lock:
            if not _sqlite_bootstrapped:
                runtime.check_runtime()
                from lib.sqlite_schema import apply_schema, apply_source_indexes

                apply_schema(runtime)
                apply_source_indexes(runtime)
                _sqlite_bootstrapped = True
        return runtime

    # postgres (not enabled in startup gate, but runtime can be initialized by controlled callers/tests)
    if apply_postgres_migrations:
        from lib.postgres_migrations import apply_migrations

        apply_migrations(runtime)  # type: ignore[arg-type]
    return runtime


def close_database_runtime() -> None:
    """Close cached runtime resources if initialized (currently PostgreSQL pool)."""
    global _sqlite_bootstrapped
    with _runtime_lock:
        info = get_database_runtime.cache_info()
        if getattr(info, "currsize", 0) != 0:
            runtime = get_database_runtime()
            close = getattr(runtime, "close", None)
            if callable(close):
                close()
            get_database_runtime.cache_clear()
        _sqlite_bootstrapped = False


def reset_database_runtime_for_tests() -> None:
    """Test helper: close and clear singleton runtime state."""
    close_database_runtime()
    for mod_name, attr in (
        ("lib.auth_store", "_cached_auth_repository"),
        ("lib.settings_store", "_cached_settings_repository"),
        ("lib.audit", "_cached_audit_repository"),
        ("lib.tasks_store", "_cached_tasks_repository"),
    ):
        try:
            mod = __import__(mod_name, fromlist=[attr])
            cached = getattr(mod, attr, None)
            if cached is not None and hasattr(cached, "cache_clear"):
                cached.cache_clear()
        except Exception:
            pass
    try:
        from lib import core_store
        core_store.clear_core_caches()
    except Exception:
        pass
    try:
        from lib import data_store
        data_store.clear_data_caches()
    except Exception:
        pass
    try:
        from lib import agents_store
        agents_store.clear_agents_caches()
    except Exception:
        pass
    try:
        from lib import apk_store
        apk_store.clear_apk_caches()
    except Exception:
        pass
    try:
        from lib import hub_store
        hub_store.clear_hub_caches()
    except Exception:
        pass

    try:
        from lib.agent_limiter import reset_agent_limiter_for_tests
        reset_agent_limiter_for_tests()
    except Exception:
        pass


get_database_runtime.cache_clear = get_database_runtime.cache_clear  # type: ignore[attr-defined]
