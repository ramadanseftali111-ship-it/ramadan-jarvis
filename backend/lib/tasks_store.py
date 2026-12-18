"""Tasks repository access.

Centralized through RepoProvider. SQLite default preserved.
"""

from functools import lru_cache

from lib.repo_provider import get_repo_provider
from lib.tasks_postgres import TasksPostgresRepository
from lib.tasks_sqlite import TasksSQLiteRepository

TasksRepository = TasksSQLiteRepository | TasksPostgresRepository


@lru_cache(maxsize=1)
def _cached_tasks_repository() -> TasksRepository:
    provider = get_repo_provider(initialize=True)
    return provider.tasks()


def get_tasks_repository() -> TasksRepository:
    return _cached_tasks_repository()


def _clear_cache() -> None:
    _cached_tasks_repository.cache_clear()
    try:
        from lib.db_backend import reset_database_runtime_for_tests
        reset_database_runtime_for_tests()
    except Exception:
        pass


get_tasks_repository.cache_clear = _clear_cache  # type: ignore[attr-defined]
