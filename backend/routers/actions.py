"""Safe action proposals + explicit user approval.

Phase 1 contract: an approved action is recorded but NEVER dispatched to an agent (execution_status stays
"not_executed"). High/critical actions require the approver to retype the exact target.
"""

import os
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query

from lib.audit import record
from lib.security import actor_name, require_admin
from lib.db import db
from lib.settings_store import get_system
from models.core import ActionCreate, ActionDecision, ActionStatus, RiskLevel, SafeAction, utcnow

router = APIRouter(prefix="/actions", tags=["actions"])

RISK_BY_KIND: dict[str, RiskLevel] = {
    "fs.read": "low",
    "browser.navigate": "medium",
    "fs.write": "high",
    "process.start": "high",
    "process.stop": "high",
    "fs.delete": "critical",
}


# Settings Center > Yetkiler: an action kind whose permission is off cannot even be proposed.
PERMISSION_BY_KIND = {
    "fs.read": "file_read", "fs.write": "file_write", "fs.delete": "file_delete",
    "process.start": "app_management", "process.stop": "app_management", "browser.navigate": "browser",
}


def ttl_minutes() -> int:
    return int(os.environ.get("ACTION_APPROVAL_TTL_MINUTES", "15"))


async def expire_stale() -> None:
    now = utcnow()
    stale = await db.actions.find({"status": "pending_approval", "expires_at": {"$lt": now}}, {"_id": 0, "id": 1}).to_list(500)
    if not stale:
        return
    ids = [doc["id"] for doc in stale]
    await db.actions.update_many({"id": {"$in": ids}, "status": "pending_approval"}, {"$set": {"status": "expired", "decided_at": now}})
    for action_id in ids:
        await record(actor="system", event="action.expired", entity_type="action", entity_id=action_id,
                     summary="Onay süresi doldu; eylem otomatik olarak geçersiz sayıldı")


async def load(action_id: str) -> SafeAction:
    doc = await db.actions.find_one({"id": action_id}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=404, detail="Eylem bulunamadı")
    return SafeAction(**doc)


@router.post("", response_model=SafeAction, status_code=201)
async def create_action(body: ActionCreate) -> SafeAction:
    agent = await db.agents.find_one({"id": body.agent_id}, {"_id": 0, "name": 1})
    if not agent:
        raise HTTPException(status_code=404, detail="Ajan bulunamadı")
    permission = PERMISSION_BY_KIND[body.kind]
    if not getattr((await get_system()).permissions, permission):
        await record(actor=actor_name(), event="security.permission_blocked", entity_type="action", entity_id="-",
                     summary=f"İzin kapalı olduğu için eylem engellendi: {body.kind} → {body.target}",
                     details={"permission": permission, "agent_id": body.agent_id})
        raise HTTPException(status_code=403, detail=f"Bu eylem türü Ayarlar > Yetkiler bölümünde kapalı ({permission})")
    risk = RISK_BY_KIND[body.kind]
    action = SafeAction(
        **{**body.model_dump(), "requested_by": actor_name()},
        agent_name=agent["name"],
        risk=risk,
        requires_target_confirmation=risk in ("high", "critical"),
        expires_at=utcnow() + timedelta(minutes=ttl_minutes()),
    )
    await db.actions.insert_one(action.model_dump())
    await record(actor=actor_name(), event="action.requested", entity_type="action", entity_id=action.id,
                 summary=f"Onay bekleyen eylem: {action.kind} → {action.target}",
                 details={"agent_id": action.agent_id, "risk": risk, "reason": action.reason})
    return action


@router.get("", response_model=list[SafeAction])
async def list_actions(status: ActionStatus | None = Query(default=None)) -> list[SafeAction]:
    await expire_stale()
    query = {"status": status} if status else {}
    docs = await db.actions.find(query, {"_id": 0}).sort("created_at", -1).to_list(500)
    return [SafeAction(**doc) for doc in docs]


@router.get("/{action_id}", response_model=SafeAction)
async def get_action(action_id: str) -> SafeAction:
    await expire_stale()
    return await load(action_id)


@router.post("/{action_id}/decision", response_model=SafeAction)
async def decide_action(action_id: str, body: ActionDecision, _: dict = Depends(require_admin)) -> SafeAction:
    await expire_stale()
    action = await load(action_id)
    if action.status != "pending_approval":
        raise HTTPException(status_code=409, detail=f"Eylem artık karar beklemiyor (durum: {action.status})")
    if body.decision == "approved" and action.requires_target_confirmation and body.confirm_target.strip() != action.target:
        raise HTTPException(status_code=400, detail="Yüksek riskli eylem için hedef birebir yazılarak onaylanmalı")
    result = await db.actions.update_one(
        {"id": action_id, "status": "pending_approval"},  # guarded write: a concurrent decision cannot win twice
        {"$set": {"status": body.decision, "decided_at": utcnow(), "decided_by": actor_name(), "decision_note": body.note}},
    )
    if result.modified_count == 0:
        raise HTTPException(status_code=409, detail="Eylem eşzamanlı olarak karara bağlandı")
    await record(actor=actor_name(), event=f"action.{body.decision}", entity_type="action", entity_id=action_id,
                 summary=f"Eylem {'onaylandı' if body.decision == 'approved' else 'reddedildi'}: {action.kind} → {action.target}",
                 details={"risk": action.risk, "note": body.note, "execution_status": "not_executed"})
    return await load(action_id)
