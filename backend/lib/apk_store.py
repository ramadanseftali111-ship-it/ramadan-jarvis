"""APK repository access.

Centralized through RepoProvider. SQLite default preserved.
NOTE: APKPostgresRepository uses a different file-path policy than APKSQLiteRepository
(JARVIS_APK_FILES_DIR/JARVIS_DATA_DIR/cwd fallback vs sqlite runtime DB parent). This is
reported as a risk; no silent path-policy change is made here.
"""

from functools import lru_cache

from lib.apk_postgres import APKPostgresRepository
from lib.apk_sqlite import APKSQLiteRepository
from lib.repo_provider import get_repo_provider

APKRepository = APKSQLiteRepository | APKPostgresRepository


@lru_cache(maxsize=1)
def _cached_apk_repository() -> APKRepository:
    provider = get_repo_provider(initialize=True)
    return provider.apk()


def get_apk_repository() -> APKRepository:
    return _cached_apk_repository()


def _clear_caches_only() -> None:
    _cached_apk_repository.cache_clear()


def _clear_cache() -> None:
    _clear_caches_only()
    try:
        from lib.db_backend import reset_database_runtime_for_tests
        reset_database_runtime_for_tests()
    except Exception:
        pass


get_apk_repository.cache_clear = _clear_cache  # type: ignore[attr-defined]
clear_apk_caches = _clear_caches_only
