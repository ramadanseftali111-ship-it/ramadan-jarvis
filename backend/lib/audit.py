"""Append-only audit trail. Every mutating route calls record(); there is no update/delete API for events."""

from contextvars import ContextVar
from functools import lru_cache
from typing import Any

from lib.audit_postgres import AuditPostgresRepository
from lib.audit_sqlite import AuditSQLiteRepository
from lib.repo_provider import get_repo_provider
from models.core import AuditEvent

# Set by the auth dependency for each request; "dashboard" placeholders are attributed to the signed-in user.
current_actor: ContextVar[str | None] = ContextVar("current_actor", default=None)

AuditRepository = AuditSQLiteRepository | AuditPostgresRepository


@lru_cache(maxsize=1)
def _cached_audit_repository() -> AuditRepository:
    provider = get_repo_provider(initialize=True)
    return provider.audit()


def get_audit_repository() -> AuditRepository:
    return _cached_audit_repository()


def _clear_cache() -> None:
    _cached_audit_repository.cache_clear()
    try:
        from lib.db_backend import reset_database_runtime_for_tests
        reset_database_runtime_for_tests()
    except Exception:
        pass


get_audit_repository.cache_clear = _clear_cache  # type: ignore[attr-defined]


async def record(
    *,
    actor: str,
    event: str,
    entity_type: str,
    entity_id: str,
    summary: str,
    details: dict[str, Any] | None = None,
) -> AuditEvent:
    if actor == "dashboard":
        actor = current_actor.get() or actor
    entry = AuditEvent(
        actor=actor,
        event=event,
        entity_type=entity_type,
        entity_id=entity_id,
        summary=summary,
        details=details or {},
    )
    get_audit_repository().append(entry.model_dump(mode="json"))
    return entry
