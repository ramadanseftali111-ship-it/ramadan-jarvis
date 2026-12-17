"""Long-term memory entries (per user) + memory overview/search over entries and tasks."""

import re

from fastapi import APIRouter, Depends, HTTPException, Query

from lib.audit import record
from lib.auth_store import get_auth_repository
from lib.data_sqlite import MemorySQLiteRepository
from lib.security import require_user
from lib.tasks_sqlite import TasksSQLiteRepository
from models.core import Task, utcnow
from models.settings import MemoryCreate, MemoryEntry, MemoryKind, MemoryOverview, MemorySearchResult, MemoryUpdate

router = APIRouter(prefix="/memory", tags=["memory"])


@router.get("/overview", response_model=MemoryOverview)
async def overview(user: dict = Depends(require_user)) -> MemoryOverview:
    by_kind = MemorySQLiteRepository(get_auth_repository().runtime).count_by_kind(user["id"])
    tasks = TasksSQLiteRepository(get_auth_repository().runtime)
    tasks_total, tasks_open, tasks_done = tasks.count(user["id"]), tasks.count(user["id"], ("todo", "in_progress")), tasks.count(user["id"], ("done",))
    return MemoryOverview(entries_total=sum(by_kind.values()), by_kind=by_kind,
                          tasks_total=tasks_total, tasks_open=tasks_open, tasks_done=tasks_done)


@router.get("", response_model=list[MemoryEntry])
async def list_entries(kind: MemoryKind | None = Query(default=None), user: dict = Depends(require_user)) -> list[MemoryEntry]:
    docs = MemorySQLiteRepository(get_auth_repository().runtime).list(user["id"], kind)
    return [MemoryEntry(**d) for d in docs]


@router.get("/search", response_model=MemorySearchResult)
async def search(q: str = Query(min_length=1, max_length=100), user: dict = Depends(require_user)) -> MemorySearchResult:
    entries = MemorySQLiteRepository(get_auth_repository().runtime).search(user["id"], q)
    tasks = TasksSQLiteRepository(get_auth_repository().runtime).search(q, user["id"])
    return MemorySearchResult(entries=[MemoryEntry(**d) for d in entries], tasks=[Task(**t) for t in tasks])


@router.post("", response_model=MemoryEntry, status_code=201)
async def create_entry(body: MemoryCreate, user: dict = Depends(require_user)) -> MemoryEntry:
    entry = MemoryEntry(user_id=user["id"], **body.model_dump())
    MemorySQLiteRepository(get_auth_repository().runtime).create(entry.model_dump(mode="json"))
    await record(actor=user["username"], event="memory.created", entity_type="memory", entity_id=entry.id,
                 summary=f"Hafıza kaydı eklendi ({entry.kind})")
    return entry


async def _own(entry_id: str, user: dict) -> dict:
    doc = MemorySQLiteRepository(get_auth_repository().runtime).get(entry_id, user["id"])
    if not doc:
        raise HTTPException(status_code=404, detail="Hafıza kaydı bulunamadı")
    return doc


@router.patch("/{entry_id}", response_model=MemoryEntry)
async def update_entry(entry_id: str, body: MemoryUpdate, user: dict = Depends(require_user)) -> MemoryEntry:
    await _own(entry_id, user)
    changes = {k: v for k, v in body.model_dump().items() if v is not None}
    MemorySQLiteRepository(get_auth_repository().runtime).update(entry_id, user["id"], changes, utcnow())
    await record(actor=user["username"], event="memory.updated", entity_type="memory", entity_id=entry_id, summary="Hafıza kaydı güncellendi")
    return MemoryEntry(**await _own(entry_id, user))


@router.delete("/{entry_id}", status_code=204)
async def delete_entry(entry_id: str, user: dict = Depends(require_user)) -> None:
    await _own(entry_id, user)
    MemorySQLiteRepository(get_auth_repository().runtime).delete(entry_id, user["id"])
    await record(actor=user["username"], event="memory.deleted", entity_type="memory", entity_id=entry_id, summary="Hafıza kaydı silindi")


@router.delete("", status_code=204)
async def clear_entries(user: dict = Depends(require_user)) -> None:
    deleted = MemorySQLiteRepository(get_auth_repository().runtime).clear(user["id"])
    await record(actor=user["username"], event="memory.cleared", entity_type="memory", entity_id=user["id"],
                 summary=f"Tüm hafıza kayıtları silindi ({deleted})")
