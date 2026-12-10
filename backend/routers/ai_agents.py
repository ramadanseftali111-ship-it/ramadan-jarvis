"""AI agent profiles (definitions only — no execution engine yet) + live stats for registered Windows agents."""

from fastapi import APIRouter, Depends, HTTPException

from lib.audit import record
from lib.db import db
from lib.security import require_admin
from models.core import utcnow
from models.settings import AiAgent, AiAgentCreate, AiAgentUpdate, MachineAgentStats
from routers.agents import to_view

router = APIRouter(prefix="/ai-agents", tags=["ai-agents"])


async def _check_provider(provider_id: str | None) -> None:
    if provider_id and not await db.ai_providers.find_one({"id": provider_id}):
        raise HTTPException(status_code=400, detail="Seçilen yapay zekâ sağlayıcısı bulunamadı")


@router.get("", response_model=list[AiAgent])
async def list_agents() -> list[AiAgent]:
    return [AiAgent(**d) for d in await db.ai_agents.find({}, {"_id": 0}).sort("created_at", 1).to_list(200)]


@router.get("/machines", response_model=list[MachineAgentStats])
async def machine_stats() -> list[MachineAgentStats]:
    counts: dict[str, dict] = {}
    async for row in db.actions.aggregate([{"$group": {"_id": {"a": "$agent_id", "s": "$status"}, "n": {"$sum": 1}, "last": {"$max": "$created_at"}}}]):
        c = counts.setdefault(row["_id"]["a"], {"last": None})
        c[row["_id"]["s"]] = row["n"]
        c["last"] = max(filter(None, [c["last"], row["last"]]), default=None)
    out = []
    for doc in await db.agents.find({}, {"_id": 0, "token_hash": 0}).sort("registered_at", -1).to_list(200):
        v = to_view(doc)
        c = counts.get(v.id, {})
        out.append(MachineAgentStats(
            agent_id=v.id, name=v.name, hostname=v.hostname, status=v.status, revoked=v.revoked,
            last_heartbeat_at=v.last_heartbeat_at, heartbeat_count=v.heartbeat_count,
            actions_total=sum(n for k, n in c.items() if k != "last"), pending=c.get("pending_approval", 0),
            approved=c.get("approved", 0), rejected=c.get("rejected", 0), expired=c.get("expired", 0),
            last_action_at=c.get("last")))
    return out


@router.post("", response_model=AiAgent, status_code=201)
async def create_agent(body: AiAgentCreate, user: dict = Depends(require_admin)) -> AiAgent:
    await _check_provider(body.provider_id)
    agent = AiAgent(**body.model_dump())
    await db.ai_agents.insert_one(agent.model_dump())
    await record(actor=user["username"], event="ai_agent.created", entity_type="ai_agent", entity_id=agent.id,
                 summary=f"Ajan profili oluşturuldu: {agent.name}")
    return agent


@router.patch("/{agent_id}", response_model=AiAgent)
async def update_agent(agent_id: str, body: AiAgentUpdate, user: dict = Depends(require_admin)) -> AiAgent:
    if not await db.ai_agents.find_one({"id": agent_id}):
        raise HTTPException(status_code=404, detail="Ajan bulunamadı")
    changes = body.model_dump(exclude_unset=True)
    if "provider_id" in changes:
        await _check_provider(changes["provider_id"])
    await db.ai_agents.update_one({"id": agent_id}, {"$set": {**changes, "updated_at": utcnow()}})
    await record(actor=user["username"], event="ai_agent.updated", entity_type="ai_agent", entity_id=agent_id,
                 summary="Ajan profili güncellendi", details={"fields": sorted(changes)})
    return AiAgent(**await db.ai_agents.find_one({"id": agent_id}, {"_id": 0}))


@router.delete("/{agent_id}", status_code=204)
async def delete_agent(agent_id: str, user: dict = Depends(require_admin)) -> None:
    doc = await db.ai_agents.find_one({"id": agent_id}, {"_id": 0, "name": 1})
    if not doc:
        raise HTTPException(status_code=404, detail="Ajan bulunamadı")
    await db.ai_agents.delete_one({"id": agent_id})
    await record(actor=user["username"], event="ai_agent.deleted", entity_type="ai_agent", entity_id=agent_id,
                 summary=f"Ajan profili silindi: {doc['name']}")
