from fastapi import APIRouter, Query

from lib.db import db
from models.core import AuditEvent

router = APIRouter(prefix="/audit", tags=["audit"])


@router.get("", response_model=list[AuditEvent])
async def list_audit(
    entity_type: str | None = Query(default=None),
    entity_id: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
) -> list[AuditEvent]:
    query: dict = {}
    if entity_type:
        query["entity_type"] = entity_type
    if entity_id:
        query["entity_id"] = entity_id
    docs = await db.audit_events.find(query, {"_id": 0}).sort("timestamp", -1).to_list(limit)
    return [AuditEvent(**doc) for doc in docs]
