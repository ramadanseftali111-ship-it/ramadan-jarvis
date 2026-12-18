"""Hub repository access.

Centralized through RepoProvider. SQLite default preserved.
Hub uses the same backend runtime as agents (provider-managed).
"""

from functools import lru_cache

from lib.hub_postgres import HubPostgresRepository
from lib.hub_sqlite import HubSQLiteRepository
from lib.repo_provider import get_repo_provider

HubRepository = HubSQLiteRepository | HubPostgresRepository


@lru_cache(maxsize=1)
def _cached_hub_repository() -> HubRepository:
    provider = get_repo_provider(initialize=True)
    return provider.hub()


def get_hub_repository() -> HubRepository:
    return _cached_hub_repository()


def _clear_caches_only() -> None:
    _cached_hub_repository.cache_clear()


def _clear_cache() -> None:
    _clear_caches_only()
    try:
        from lib.db_backend import reset_database_runtime_for_tests
        reset_database_runtime_for_tests()
    except Exception:
        pass


get_hub_repository.cache_clear = _clear_cache  # type: ignore[attr-defined]
clear_hub_caches = _clear_caches_only
