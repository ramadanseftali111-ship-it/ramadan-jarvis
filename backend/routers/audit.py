from fastapi import APIRouter, Query

from lib.audit import get_audit_repository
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
    docs = get_audit_repository().list_events(limit, entity_type, entity_id)
    return [AuditEvent(**doc) for doc in docs]
