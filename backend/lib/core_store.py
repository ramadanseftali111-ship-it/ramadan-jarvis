"""Core repository access (Actions/Chat/AIAgents/StatusChecks/DiagnosticRuns/ModelUsage/AssistantPending/VoiceProviders).

Centralized through RepoProvider. SQLite default preserved.
"""

from functools import lru_cache

from lib.repo_provider import get_repo_provider
from lib.core_postgres import (
    ActionsPostgresRepository, AIAgentsPostgresRepository, AssistantPendingPostgresRepository,
    ChatPostgresRepository, DiagnosticRunsPostgresRepository, ModelUsagePostgresRepository,
    StatusChecksPostgresRepository, VoiceProvidersPostgresRepository,
)
from lib.core_sqlite import (
    ActionsSQLiteRepository, AIAgentsSQLiteRepository, AssistantPendingSQLiteRepository,
    ChatSQLiteRepository, DiagnosticRunsSQLiteRepository, ModelUsageSQLiteRepository,
    StatusChecksSQLiteRepository, VoiceProvidersSQLiteRepository,
)

ActionsRepository = ActionsSQLiteRepository | ActionsPostgresRepository
ChatRepository = ChatSQLiteRepository | ChatPostgresRepository
AIAgentsRepository = AIAgentsSQLiteRepository | AIAgentsPostgresRepository
StatusChecksRepository = StatusChecksSQLiteRepository | StatusChecksPostgresRepository
DiagnosticRunsRepository = DiagnosticRunsSQLiteRepository | DiagnosticRunsPostgresRepository
ModelUsageRepository = ModelUsageSQLiteRepository | ModelUsagePostgresRepository
AssistantPendingRepository = AssistantPendingSQLiteRepository | AssistantPendingPostgresRepository
VoiceProvidersRepository = VoiceProvidersSQLiteRepository | VoiceProvidersPostgresRepository


def _provider():
    return get_repo_provider(initialize=True)


@lru_cache(maxsize=1)
def get_actions_repository() -> ActionsRepository:
    return _provider().actions()

@lru_cache(maxsize=1)
def get_chat_repository() -> ChatRepository:
    return _provider().chat()

@lru_cache(maxsize=1)
def get_ai_agents_repository() -> AIAgentsRepository:
    return _provider().ai_agents()

@lru_cache(maxsize=1)
def get_status_checks_repository() -> StatusChecksRepository:
    return _provider().status_checks()

@lru_cache(maxsize=1)
def get_diagnostic_runs_repository() -> DiagnosticRunsRepository:
    return _provider().diagnostic_runs()

@lru_cache(maxsize=1)
def get_model_usage_repository() -> ModelUsageRepository:
    return _provider().model_usage()

@lru_cache(maxsize=1)
def get_assistant_pending_repository() -> AssistantPendingRepository:
    return _provider().assistant_pending()

@lru_cache(maxsize=1)
def get_voice_providers_repository() -> VoiceProvidersRepository:
    return _provider().voice_providers()


def _clear_caches_only() -> None:
    for fn in (
        get_actions_repository, get_chat_repository, get_ai_agents_repository,
        get_status_checks_repository, get_diagnostic_runs_repository, get_model_usage_repository,
        get_assistant_pending_repository, get_voice_providers_repository,
    ):
        fn.cache_clear()


def _clear_cache() -> None:
    _clear_caches_only()
    try:
        from lib.db_backend import reset_database_runtime_for_tests
        reset_database_runtime_for_tests()
    except Exception:
        pass


# module-level clear hook used by db_backend reset (no runtime reset to avoid recursion)
clear_core_caches = _clear_caches_only
