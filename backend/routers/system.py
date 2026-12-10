"""Live system summary computed from MongoDB. External services are reported as not connected — never active."""

from fastapi import APIRouter, Depends

from lib.automation import run_due_safely
from lib.dates import today_iso
from lib.db import db
from models.core import ExternalService, SystemStatus, utcnow
from lib.security import require_user
from routers.agents import online_cutoff
from routers.chat import resolve_default

router = APIRouter(prefix="/system", tags=["system"])


async def _services(user: dict) -> list[ExternalService]:
    """The LLM row reflects the real default-model configuration; the rest are still not connected."""
    doc, model, reason = await resolve_default(user["id"])
    llm = ExternalService(key="llm", name="Yapay zekâ modeli", state="connected", note=f"{doc['name']} · {model}") if doc \
        else ExternalService(key="llm", name="Yapay zekâ modeli (OpenAI / Claude / Gemini)", state="not_connected", note=reason)
    return [llm, *[s for s in EXTERNAL_SERVICES if s.key != "llm"]]

EXTERNAL_SERVICES = [
    ExternalService(key="llm", name="Yapay zekâ modeli (OpenAI / Claude / Gemini)", state="not_connected", note="Bu fazda bağlanmadı"),
    ExternalService(key="firebase", name="Firebase sipariş verisi", state="not_connected", note="Bu fazda bağlanmadı"),
    ExternalService(key="voice", name="Mikrofon / ses tanıma", state="not_connected", note="Bu fazda bağlanmadı"),
    ExternalService(key="camera", name="Kamera / ekran paylaşımı", state="not_connected", note="Bu fazda bağlanmadı"),
    ExternalService(key="telephony", name="Müşteri arama sistemi", state="not_connected", note="Bu fazda bağlanmadı"),
]


@router.get("/status", response_model=SystemStatus)
async def system_status(user: dict = Depends(require_user)) -> SystemStatus:
    await run_due_safely()  # polled every 15 s while the app is open: due automations add their tasks promptly
    try:
        await db.command("ping")
        database = "connected"
    except Exception:
        database = "error"
    plugins = await db.plugins.find({}, {"_id": 0, "enabled": 1, "capabilities": 1}).to_list(1000)
    return SystemStatus(
        server_time=utcnow(),
        today=today_iso(),
        database=database,
        tasks_total=await db.tasks.count_documents({}),
        tasks_open=await db.tasks.count_documents({"status": {"$in": ["todo", "in_progress"]}}),
        tasks_done=await db.tasks.count_documents({"status": "done"}),
        agents_total=await db.agents.count_documents({}),
        agents_online=await db.agents.count_documents({"last_heartbeat_at": {"$gte": online_cutoff()}}),
        actions_pending=await db.actions.count_documents({"status": "pending_approval", "expires_at": {"$gte": utcnow()}}),
        plugins_total=len(plugins),
        plugins_enabled=sum(1 for p in plugins if p.get("enabled")),
        capabilities_total=sum(len(p.get("capabilities", [])) for p in plugins),
        audit_total=await db.audit_events.count_documents({}),
        computer_control_enabled=False,
        external_services=await _services(user),
    )
