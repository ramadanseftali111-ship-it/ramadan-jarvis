"""Data repository access (Automation/Memory/AIProviders).

Centralized through RepoProvider. SQLite default preserved.
"""

from functools import lru_cache

from lib.data_postgres import AIProvidersPostgresRepository, AutomationPostgresRepository, MemoryPostgresRepository
from lib.data_sqlite import AIProvidersSQLiteRepository, AutomationSQLiteRepository, MemorySQLiteRepository
from lib.repo_provider import get_repo_provider

AutomationRepository = AutomationSQLiteRepository | AutomationPostgresRepository
MemoryRepository = MemorySQLiteRepository | MemoryPostgresRepository
AIProvidersRepository = AIProvidersSQLiteRepository | AIProvidersPostgresRepository


def _provider():
    return get_repo_provider(initialize=True)


@lru_cache(maxsize=1)
def get_automation_repository() -> AutomationRepository:
    return _provider().automations()


@lru_cache(maxsize=1)
def get_memory_repository() -> MemoryRepository:
    return _provider().memory()


@lru_cache(maxsize=1)
def get_ai_providers_repository() -> AIProvidersRepository:
    return _provider().ai_providers()


def _clear_caches_only() -> None:
    for fn in (get_automation_repository, get_memory_repository, get_ai_providers_repository):
        fn.cache_clear()


def _clear_cache() -> None:
    _clear_caches_only()
    try:
        from lib.db_backend import reset_database_runtime_for_tests
        reset_database_runtime_for_tests()
    except Exception:
        pass


clear_data_caches = _clear_caches_only
