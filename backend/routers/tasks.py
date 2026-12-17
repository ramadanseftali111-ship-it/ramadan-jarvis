from fastapi import APIRouter, Depends, HTTPException, Query

from lib.audit import record
from lib.auth_store import get_auth_repository
from lib.security import require_admin, require_user
from lib.tasks_sqlite import TasksSQLiteRepository
from models.core import PRIORITY_TR, Task, TaskCreate, TaskStatus, TaskStatusUpdate, TaskUpdate, utcnow

router = APIRouter(prefix="/tasks", tags=["tasks"])


def _repo() -> TasksSQLiteRepository:
    return TasksSQLiteRepository(get_auth_repository().runtime)


@router.post("", response_model=Task, status_code=201)
async def create_task(body: TaskCreate, user: dict = Depends(require_user)) -> Task:
    task = Task(**body.model_dump())
    document = task.model_dump(mode="json")
    document["user_id"] = user["id"]  # never taken from the client
    _repo().create(document)
    await record(actor=user["username"], event="task.created", entity_type="task", entity_id=task.id,
                 summary=f"Görev oluşturuldu: {task.title}", details={"priority": task.priority, "due_date": task.due_date})
    return task


@router.get("", response_model=list[Task])
async def list_tasks(status: TaskStatus | None = Query(default=None), user: dict = Depends(require_user)) -> list[Task]:
    docs = _repo().list(user["id"], status)
    return [Task(**doc) for doc in docs]


@router.get("/system", response_model=list[Task])
async def list_system_tasks(_: dict = Depends(require_admin)) -> list[Task]:
    """Tasks created by automations have no owner (user_id NULL). They are kept out of every
    personal list and shown here read-only, admin only."""
    return [Task(**doc) for doc in _repo().list_system()]


@router.get("/{task_id}", response_model=Task)
async def get_task(task_id: str, user: dict = Depends(require_user)) -> Task:
    doc = _repo().get(task_id, user["id"])
    if not doc:
        raise HTTPException(status_code=404, detail="Görev bulunamadı")
    return Task(**doc)


@router.patch("/{task_id}/status", response_model=Task)
async def update_task_status(task_id: str, body: TaskStatusUpdate, user: dict = Depends(require_user)) -> Task:
    repo = _repo()
    current = repo.get(task_id, user["id"])
    if not current:
        raise HTTPException(status_code=404, detail="Görev bulunamadı")
    previous = current["status"]
    if previous == body.status:
        return Task(**current)
    repo.update(task_id, user["id"], {"status": body.status, "updated_at": utcnow().isoformat()})
    await record(actor=user["username"], event="task.status_changed", entity_type="task", entity_id=task_id,
                 summary=f"Görev durumu: {previous} → {body.status}", details={"from": previous, "to": body.status})
    return await get_task(task_id, user)


@router.patch("/{task_id}", response_model=Task)
async def update_task(task_id: str, body: TaskUpdate, user: dict = Depends(require_user)) -> Task:
    repo = _repo()
    current = repo.get(task_id, user["id"])
    if not current:
        raise HTTPException(status_code=404, detail="Görev bulunamadı")
    changes = body.model_dump(exclude_none=True, exclude={"clear_due_date"})
    if body.clear_due_date:
        changes["due_date"] = None
    if not changes:
        raise HTTPException(status_code=400, detail="Değiştirilecek alan yok")
    repo.update(task_id, user["id"], {**changes, "updated_at": utcnow().isoformat()})
    parts = [f"öncelik {PRIORITY_TR[changes['priority']]}" if "priority" in changes else "",
             f"son tarih {changes['due_date'] or 'kaldırıldı'}" if "due_date" in changes else "",
             "başlık" if "title" in changes else ""]
    await record(actor=user["username"], event="task.updated", entity_type="task", entity_id=task_id,
                 summary=f"Görev güncellendi: {current['title']} ({', '.join(p for p in parts if p)})", details=changes)
    return await get_task(task_id, user)


@router.delete("/{task_id}", status_code=204)
async def delete_task(task_id: str, user: dict = Depends(require_user)) -> None:
    repo = _repo()
    current = repo.get(task_id, user["id"])
    if not current:
        raise HTTPException(status_code=404, detail="Görev bulunamadı")
    repo.delete(task_id, user["id"])
    await record(actor=user["username"], event="task.deleted", entity_type="task", entity_id=task_id,
                 summary=f"Görev silindi: {current['title']}")


from lib.capabilities import static  # noqa: E402

static("tasks", "Görev yönetimi", "Görevler", "Görev ekleme, listeleme, geciken ve onay bekleyen görevler", module="tasks", status="active", detail="yazarak veya sesle")
