"""Read/write helpers for user + system settings. Missing fields fall back to the model defaults."""

from functools import lru_cache
from typing import Any

from lib.repo_provider import get_repo_provider
from lib.settings_postgres import SettingsPostgresRepository
from lib.settings_sqlite import SettingsSQLiteRepository
from models.settings import SystemSettings, UserSettings

SYSTEM_ID = "global"

SettingsRepository = SettingsSQLiteRepository | SettingsPostgresRepository


@lru_cache(maxsize=1)
def _cached_settings_repository() -> SettingsRepository:
    provider = get_repo_provider(initialize=True)
    return provider.settings()


def get_settings_repository() -> SettingsRepository:
    return _cached_settings_repository()


def _clear_cache() -> None:
    _cached_settings_repository.cache_clear()
    try:
        from lib.db_backend import reset_database_runtime_for_tests
        reset_database_runtime_for_tests()
    except Exception:
        pass


get_settings_repository.cache_clear = _clear_cache  # type: ignore[attr-defined]


async def get_system() -> SystemSettings:
    doc = get_settings_repository().get_system()
    return SystemSettings(**{k: v for k, v in doc.items() if k in SystemSettings.model_fields})


async def set_system_section(section: str, value: dict[str, Any]) -> None:
    get_settings_repository().set_system(section, value)


async def get_user(user_id: str) -> UserSettings:
    doc = get_settings_repository().get_user(user_id)
    return UserSettings(**{k: v for k, v in doc.items() if k in UserSettings.model_fields})


async def set_user_section(user_id: str, section: str, value: dict[str, Any]) -> None:
    get_settings_repository().set_user(user_id, section, value)
