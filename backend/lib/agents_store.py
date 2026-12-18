"""Agents/Plugins repository access.

Centralized through RepoProvider. SQLite default preserved.
"""

from functools import lru_cache

from lib.agents_postgres import AgentsPostgresRepository, PluginsPostgresRepository
from lib.agents_sqlite import AgentsSQLiteRepository, PluginsSQLiteRepository
from lib.repo_provider import get_repo_provider

AgentsRepository = AgentsSQLiteRepository | AgentsPostgresRepository
PluginsRepository = PluginsSQLiteRepository | PluginsPostgresRepository


def _provider():
    return get_repo_provider(initialize=True)


@lru_cache(maxsize=1)
def get_agents_repository() -> AgentsRepository:
    return _provider().agents()


@lru_cache(maxsize=1)
def get_plugins_repository() -> PluginsRepository:
    return _provider().plugins()


def _clear_caches_only() -> None:
    for fn in (get_agents_repository, get_plugins_repository):
        fn.cache_clear()


def _clear_cache() -> None:
    _clear_caches_only()
    try:
        from lib.db_backend import reset_database_runtime_for_tests
        reset_database_runtime_for_tests()
    except Exception:
        pass


clear_agents_caches = _clear_caches_only
