"""Recurring automations that add tasks to the task list when due, plus the platform cron webhook."""

import asyncio
import hmac
import os

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from lib.audit import record
from lib.automation import create_task_for, next_run, run_due, run_due_safely
from lib.auth_store import get_auth_repository
from lib.data_store import get_automation_repository
from lib.security import require_user
from models.core import utcnow
from models.settings import Automation, AutomationCreate, AutomationEnabledUpdate, AutomationRun

router = APIRouter(prefix="/automations", tags=["automations"])
cron_router = APIRouter(prefix="/cron", tags=["cron"])


async def _load(automation_id: str) -> Automation:
    doc = get_automation_repository().get(automation_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Otomasyon bulunamadı")
    return Automation(**doc)


def _schedule(a: Automation) -> Automation:
    a.next_run_at = next_run(a, utcnow()) if a.enabled else None
    if a.enabled and a.next_run_at is None:
        raise HTTPException(status_code=400, detail="Seçilen tarih ve saat geçmişte kalıyor")
    return a


async def _load_owned(automation_id: str, user: dict) -> Automation:
    """Mutations are limited to the automation's creator or an admin."""
    a = await _load(automation_id)
    if user["role"] != "admin" and a.created_by != user["username"]:
        await record(actor=user["username"], event="authz.denied", entity_type="automation", entity_id=automation_id,
                     summary=f"Başkasına ait otomasyonu değiştirme girişimi engellendi: {a.title}", details={"owner": a.created_by})
        raise HTTPException(status_code=403, detail="Bu otomasyon size ait değil; yalnızca oluşturan kişi veya yönetici değiştirebilir")
    return a


@router.get("", response_model=list[Automation])
async def list_automations() -> list[Automation]:
    await run_due()
    docs = get_automation_repository().list()
    return [Automation(**d) for d in docs]


@router.get("/runs", response_model=list[AutomationRun])
async def list_runs(limit: int = Query(default=30, ge=1, le=200)) -> list[AutomationRun]:
    docs = get_automation_repository().list_runs(limit)
    return [AutomationRun(**d) for d in docs]


@router.post("", response_model=Automation, status_code=201)
async def create_automation(body: AutomationCreate, user: dict = Depends(require_user)) -> Automation:
    a = _schedule(Automation(**body.model_dump(), created_by=user["username"]))
    get_automation_repository().create(a.model_dump(mode="json"))
    await record(actor=user["username"], event="automation.created", entity_type="automation", entity_id=a.id,
                 summary=f"Otomasyon oluşturuldu: {a.title}", details={"schedule": a.schedule_type, "time": a.time})
    return a


@router.put("/{automation_id}", response_model=Automation)
async def replace_automation(automation_id: str, body: AutomationCreate, user: dict = Depends(require_user)) -> Automation:
    old = await _load_owned(automation_id, user)
    a = _schedule(Automation(**{**old.model_dump(), **body.model_dump(), "updated_at": utcnow()}))
    get_automation_repository().replace(a.model_dump(mode="json"))
    await record(actor=user["username"], event="automation.updated", entity_type="automation", entity_id=a.id,
                 summary=f"Otomasyon güncellendi: {a.title}")
    return a


@router.patch("/{automation_id}/enabled", response_model=Automation)
async def set_enabled(automation_id: str, body: AutomationEnabledUpdate, user: dict = Depends(require_user)) -> Automation:
    a = await _load_owned(automation_id, user)
    a.enabled = body.enabled
    a = _schedule(a)
    get_automation_repository().set_enabled(automation_id, a.enabled, a.next_run_at.isoformat(timespec="seconds") if a.next_run_at else None, utcnow())
    await record(actor=user["username"], event="automation.enabled" if a.enabled else "automation.disabled",
                 entity_type="automation", entity_id=a.id, summary=f"Otomasyon {'açıldı' if a.enabled else 'durduruldu'}: {a.title}")
    return await _load(automation_id)


@router.post("/{automation_id}/run", response_model=AutomationRun)
async def run_now(automation_id: str, user: dict = Depends(require_user)) -> AutomationRun:
    a = await _load_owned(automation_id, user)
    run = await create_task_for(a, "manual")
    get_automation_repository().touch_run(a.id, run.run_at)
    await record(actor=user["username"], event="automation.run_manual", entity_type="automation", entity_id=a.id,
                 summary=f"Otomasyon elle çalıştırıldı: {a.title}")
    return run


@router.delete("/{automation_id}", status_code=204)
async def delete_automation(automation_id: str, user: dict = Depends(require_user)) -> None:
    a = await _load_owned(automation_id, user)
    get_automation_repository().delete(automation_id)
    await record(actor=user["username"], event="automation.deleted", entity_type="automation", entity_id=a.id,
                 summary=f"Otomasyon silindi: {a.title}")


@cron_router.post("/automations", status_code=202)
async def cron_automations(request: Request) -> dict:
    # Cron endpoints must ack 2xx immediately; enqueue/background the actual work.
    secret = os.environ.get("WEBHOOK_CRON_SECRET", "")
    auth = request.headers.get("authorization", "")
    token = auth[7:] if auth.lower().startswith("bearer ") else ""
    if not secret or not token or not hmac.compare_digest(token, secret):
        raise HTTPException(status_code=401, detail="Yetkisiz")
    try:
        envelope = await request.json()
    except Exception:
        envelope = None
    if envelope is not None and not isinstance(envelope, dict):
        raise HTTPException(status_code=400, detail="Geçersiz gövde")
    run_id = request.headers.get("x-webhook-id") or (envelope or {}).get("run_id") or ""
    if run_id:
        try:
            if not get_automation_repository().note_cron(run_id, utcnow()):
                return {"accepted": True, "duplicate": True}
        except DuplicateKeyError:
            return {"accepted": True, "duplicate": True}
    asyncio.create_task(run_due_safely())
    return {"accepted": True, "duplicate": False}


from lib.capabilities import capability  # noqa: E402


@capability("automations", "Zamanlanmış otomasyonlar", "Görevler", "Belirli saatlerde kendiliğinden görev oluşturma", module="automations")
async def _cap_auto(user: dict) -> tuple[str, str]:
    n = get_automation_repository().count_enabled()
    return "active", f"{n} etkin otomasyon"
