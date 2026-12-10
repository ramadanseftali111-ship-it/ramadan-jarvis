"""Long-term memory entries (per user) + memory overview/search over entries and tasks."""

import re

from fastapi import APIRouter, Depends, HTTPException, Query

from lib.audit import record
from lib.db import db
from lib.security import require_user
from models.core import Task, utcnow
from models.settings import MemoryCreate, MemoryEntry, MemoryKind, MemoryOverview, MemorySearchResult, MemoryUpdate

router = APIRouter(prefix="/memory", tags=["memory"])


@router.get("/overview", response_model=MemoryOverview)
async def overview(user: dict = Depends(require_user)) -> MemoryOverview:
    by_kind: dict[str, int] = {}
    async for row in db.memory_entries.aggregate([{"$match": {"user_id": user["id"]}}, {"$group": {"_id": "$kind", "n": {"$sum": 1}}}]):
        by_kind[row["_id"]] = row["n"]
    return MemoryOverview(entries_total=sum(by_kind.values()), by_kind=by_kind,
                          tasks_total=await db.tasks.count_documents({}),
                          tasks_open=await db.tasks.count_documents({"status": {"$in": ["todo", "in_progress"]}}),
                          tasks_done=await db.tasks.count_documents({"status": "done"}))


@router.get("", response_model=list[MemoryEntry])
async def list_entries(kind: MemoryKind | None = Query(default=None), user: dict = Depends(require_user)) -> list[MemoryEntry]:
    query: dict = {"user_id": user["id"], **({"kind": kind} if kind else {})}
    docs = await db.memory_entries.find(query, {"_id": 0}).sort("created_at", -1).to_list(500)
    return [MemoryEntry(**d) for d in docs]


@router.get("/search", response_model=MemorySearchResult)
async def search(q: str = Query(min_length=1, max_length=100), user: dict = Depends(require_user)) -> MemorySearchResult:
    rx = {"$regex": re.escape(q.strip()), "$options": "i"}
    entries = await db.memory_entries.find({"user_id": user["id"], "$or": [{"content": rx}, {"tags": rx}]}, {"_id": 0}).sort("created_at", -1).to_list(50)
    tasks = await db.tasks.find({"$or": [{"title": rx}, {"description": rx}]}, {"_id": 0}).sort("created_at", -1).to_list(50)
    return MemorySearchResult(entries=[MemoryEntry(**d) for d in entries], tasks=[Task(**t) for t in tasks])


@router.post("", response_model=MemoryEntry, status_code=201)
async def create_entry(body: MemoryCreate, user: dict = Depends(require_user)) -> MemoryEntry:
    entry = MemoryEntry(user_id=user["id"], **body.model_dump())
    await db.memory_entries.insert_one(entry.model_dump())
    await record(actor=user["username"], event="memory.created", entity_type="memory", entity_id=entry.id,
                 summary=f"Hafıza kaydı eklendi ({entry.kind})")
    return entry


async def _own(entry_id: str, user: dict) -> dict:
    doc = await db.memory_entries.find_one({"id": entry_id, "user_id": user["id"]}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=404, detail="Hafıza kaydı bulunamadı")
    return doc


@router.patch("/{entry_id}", response_model=MemoryEntry)
async def update_entry(entry_id: str, body: MemoryUpdate, user: dict = Depends(require_user)) -> MemoryEntry:
    await _own(entry_id, user)
    changes = {k: v for k, v in body.model_dump().items() if v is not None}
    await db.memory_entries.update_one({"id": entry_id}, {"$set": {**changes, "updated_at": utcnow()}})
    await record(actor=user["username"], event="memory.updated", entity_type="memory", entity_id=entry_id, summary="Hafıza kaydı güncellendi")
    return MemoryEntry(**await _own(entry_id, user))


@router.delete("/{entry_id}", status_code=204)
async def delete_entry(entry_id: str, user: dict = Depends(require_user)) -> None:
    await _own(entry_id, user)
    await db.memory_entries.delete_one({"id": entry_id})
    await record(actor=user["username"], event="memory.deleted", entity_type="memory", entity_id=entry_id, summary="Hafıza kaydı silindi")


@router.delete("", status_code=204)
async def clear_entries(user: dict = Depends(require_user)) -> None:
    res = await db.memory_entries.delete_many({"user_id": user["id"]})
    await record(actor=user["username"], event="memory.cleared", entity_type="memory", entity_id=user["id"],
                 summary=f"Tüm hafıza kayıtları silindi ({res.deleted_count})")
