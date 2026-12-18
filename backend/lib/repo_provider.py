"""Central repository provider/factory (composition root helper).

NOT wired into routers/startup yet. This module provides a single place to map
backend selection to repository implementations.

SQLite remains default. PostgreSQL repositories exist but app wiring is not enabled.
"""

from __future__ import annotations

from dataclasses import dataclass

from lib.config import validate_postgres_config
from lib.db_backend import get_database_runtime, initialize_runtime_for_app
from lib.db_runtime import DatabaseRuntime


@dataclass(frozen=True)
class RepoProvider:
    backend: str
    runtime: DatabaseRuntime

    # --- auth ---
    def auth(self):
        if self.backend == "sqlite":
            from lib.auth_sqlite import AuthSQLiteRepository
            return AuthSQLiteRepository(self.runtime)
        from lib.auth_postgres import AuthPostgresRepository
        return AuthPostgresRepository(self.runtime)

    def tasks(self):
        if self.backend == "sqlite":
            from lib.tasks_sqlite import TasksSQLiteRepository
            return TasksSQLiteRepository(self.runtime)
        from lib.tasks_postgres import TasksPostgresRepository
        return TasksPostgresRepository(self.runtime)

    def agents(self):
        if self.backend == "sqlite":
            from lib.agents_sqlite import AgentsSQLiteRepository
            return AgentsSQLiteRepository(self.runtime)
        from lib.agents_postgres import AgentsPostgresRepository
        return AgentsPostgresRepository(self.runtime)

    def plugins(self):
        if self.backend == "sqlite":
            from lib.agents_sqlite import PluginsSQLiteRepository
            return PluginsSQLiteRepository(self.runtime)
        from lib.agents_postgres import PluginsPostgresRepository
        return PluginsPostgresRepository(self.runtime)

    def audit(self):
        if self.backend == "sqlite":
            from lib.audit_sqlite import AuditSQLiteRepository
            return AuditSQLiteRepository(self.runtime)
        from lib.audit_postgres import AuditPostgresRepository
        return AuditPostgresRepository(self.runtime)

    def hub(self):
        if self.backend == "sqlite":
            from lib.hub_sqlite import HubSQLiteRepository
            return HubSQLiteRepository(self.runtime)
        from lib.hub_postgres import HubPostgresRepository
        return HubPostgresRepository(self.runtime)

    def settings(self):
        if self.backend == "sqlite":
            from lib.settings_sqlite import SettingsSQLiteRepository
            return SettingsSQLiteRepository(self.runtime)
        from lib.settings_postgres import SettingsPostgresRepository
        return SettingsPostgresRepository(self.runtime)

    def actions(self):
        if self.backend == "sqlite":
            from lib.core_sqlite import ActionsSQLiteRepository
            return ActionsSQLiteRepository(self.runtime)
        from lib.core_postgres import ActionsPostgresRepository
        return ActionsPostgresRepository(self.runtime)

    def chat(self):
        if self.backend == "sqlite":
            from lib.core_sqlite import ChatSQLiteRepository
            return ChatSQLiteRepository(self.runtime)
        from lib.core_postgres import ChatPostgresRepository
        return ChatPostgresRepository(self.runtime)

    def ai_agents(self):
        if self.backend == "sqlite":
            from lib.core_sqlite import AIAgentsSQLiteRepository
            return AIAgentsSQLiteRepository(self.runtime)
        from lib.core_postgres import AIAgentsPostgresRepository
        return AIAgentsPostgresRepository(self.runtime)

    def status_checks(self):
        if self.backend == "sqlite":
            from lib.core_sqlite import StatusChecksSQLiteRepository
            return StatusChecksSQLiteRepository(self.runtime)
        from lib.core_postgres import StatusChecksPostgresRepository
        return StatusChecksPostgresRepository(self.runtime)

    def diagnostic_runs(self):
        if self.backend == "sqlite":
            from lib.core_sqlite import DiagnosticRunsSQLiteRepository
            return DiagnosticRunsSQLiteRepository(self.runtime)
        from lib.core_postgres import DiagnosticRunsPostgresRepository
        return DiagnosticRunsPostgresRepository(self.runtime)

    def model_usage(self):
        if self.backend == "sqlite":
            from lib.core_sqlite import ModelUsageSQLiteRepository
            return ModelUsageSQLiteRepository(self.runtime)
        from lib.core_postgres import ModelUsagePostgresRepository
        return ModelUsagePostgresRepository(self.runtime)

    def assistant_pending(self):
        if self.backend == "sqlite":
            from lib.core_sqlite import AssistantPendingSQLiteRepository
            return AssistantPendingSQLiteRepository(self.runtime)
        from lib.core_postgres import AssistantPendingPostgresRepository
        return AssistantPendingPostgresRepository(self.runtime)

    def voice_providers(self):
        if self.backend == "sqlite":
            from lib.core_sqlite import VoiceProvidersSQLiteRepository
            return VoiceProvidersSQLiteRepository(self.runtime)
        from lib.core_postgres import VoiceProvidersPostgresRepository
        return VoiceProvidersPostgresRepository(self.runtime)

    def automations(self):
        if self.backend == "sqlite":
            from lib.data_sqlite import AutomationSQLiteRepository
            return AutomationSQLiteRepository(self.runtime)
        from lib.data_postgres import AutomationPostgresRepository
        return AutomationPostgresRepository(self.runtime)

    def memory(self):
        if self.backend == "sqlite":
            from lib.data_sqlite import MemorySQLiteRepository
            return MemorySQLiteRepository(self.runtime)
        from lib.data_postgres import MemoryPostgresRepository
        return MemoryPostgresRepository(self.runtime)

    def ai_providers(self):
        if self.backend == "sqlite":
            from lib.data_sqlite import AIProvidersSQLiteRepository
            return AIProvidersSQLiteRepository(self.runtime)
        from lib.data_postgres import AIProvidersPostgresRepository
        return AIProvidersPostgresRepository(self.runtime)

    def apk(self):
        if self.backend == "sqlite":
            from lib.apk_sqlite import APKSQLiteRepository
            return APKSQLiteRepository(self.runtime)
        from lib.apk_postgres import APKPostgresRepository
        return APKPostgresRepository(self.runtime)


def get_repo_provider(*, initialize: bool = True) -> RepoProvider:
    """Return repository provider for selected backend.

    This is a controlled integration point. It does not wire routers.
    """
    backend = validate_postgres_config()
    runtime = initialize_runtime_for_app() if initialize else get_database_runtime()
    return RepoProvider(backend=backend, runtime=runtime)
