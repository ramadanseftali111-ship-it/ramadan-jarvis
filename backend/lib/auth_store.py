"""Auth repository access.

Centralized through db_backend composition root. Default remains SQLite.
Auth repository selection is backend-aware via RepoProvider.
PostgreSQL startup fail-fast remains enforced by server validate_db_backend().
"""

import asyncio
import logging
import threading
from datetime import datetime, timezone
from functools import lru_cache

from lib.auth_postgres import AuthPostgresRepository
from lib.auth_sqlite import AuthSQLiteRepository
from lib.repo_provider import get_repo_provider
from lib.sqlite_schema import apply_schema, apply_source_indexes

AuthRepository = AuthSQLiteRepository | AuthPostgresRepository


@lru_cache(maxsize=1)
def _cached_auth_repository() -> AuthRepository:
    provider = get_repo_provider(initialize=True)
    repo = provider.auth()
    # Backward-compat: keep schema bootstrap symbols/hooks observable for existing tests/callers.
    # initialize_runtime_for_app() already bootstraps SQLite once; these calls are idempotent.
    if isinstance(repo, AuthSQLiteRepository):
        apply_schema(repo.runtime)
        apply_source_indexes(repo.runtime)
    return repo


_initialization_lock = threading.Lock()


def get_auth_repository() -> AuthRepository:
    with _initialization_lock:
        return _cached_auth_repository()


def _clear_cache() -> None:
    _cached_auth_repository.cache_clear()
    # Keep tests/callers that only clear auth cache from reusing a stale runtime singleton.
    try:
        from lib.db_backend import reset_database_runtime_for_tests
        reset_database_runtime_for_tests()
    except Exception:
        pass


get_auth_repository.cache_clear = _clear_cache  # type: ignore[attr-defined]


async def cleanup_auth_loop() -> None:
    from lib.security import idle_minutes

    while True:
        try:
            await asyncio.to_thread(get_auth_repository().cleanup_expired_auth, datetime.now(timezone.utc), idle_minutes())
        except Exception:
            logging.getLogger(__name__).exception("SQLite auth TTL cleanup failed")
        await asyncio.sleep(60)
