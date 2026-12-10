"""Append-only audit trail. Every mutating route calls record(); there is no update/delete API for events."""

from contextvars import ContextVar
from typing import Any

from lib.db import db
from models.core import AuditEvent

# Set by the auth dependency for each request; "dashboard" placeholders are attributed to the signed-in user.
current_actor: ContextVar[str | None] = ContextVar("current_actor", default=None)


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
    await db.audit_events.insert_one(entry.model_dump())
    return entry
