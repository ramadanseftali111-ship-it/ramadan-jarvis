"""Live system summary computed from SQLite. External services are reported as not connected — never active."""

from fastapi import APIRouter, Depends

from lib.audit_sqlite import AuditSQLiteRepository
from lib.agents_sqlite import AgentsSQLiteRepository, PluginsSQLiteRepository
from lib.auth_store import get_auth_repository
from lib.core_sqlite import ActionsSQLiteRepository
from lib.tasks_sqlite import TasksSQLiteRepository
from lib.automation import run_due_safely
from lib.dates import today_iso
from models.core import ExternalService, SystemStatus, utcnow
from lib.security import require_admin, require_user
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
    runtime = get_auth_repository().runtime
    try:
        with runtime.connect() as connection:
            connection.execute("SELECT 1").fetchone()
        database = "connected"
    except Exception:
        database = "error"
    plugins = PluginsSQLiteRepository(runtime).list(1000)
    tasks = TasksSQLiteRepository(runtime)
    agents = AgentsSQLiteRepository(runtime)
    return SystemStatus(
        server_time=utcnow(),
        today=today_iso(),
        database=database,
        tasks_total=tasks.count(user["id"]),
        tasks_open=tasks.count(user["id"], ("todo", "in_progress")),
        tasks_done=tasks.count(user["id"], ("done",)),
        agents_total=agents.count(),
        agents_online=agents.count_online(online_cutoff()),
        actions_pending=ActionsSQLiteRepository(runtime).count_pending(utcnow()),
        plugins_total=len(plugins),
        plugins_enabled=sum(1 for p in plugins if p.get("enabled")),
        capabilities_total=sum(len(p.get("capabilities", [])) for p in plugins),
        audit_total=AuditSQLiteRepository(runtime).count_events(),
        computer_control_enabled=False,
        external_services=await _services(user),
    )


@router.get("/backups")
async def list_server_backups(_: dict = Depends(require_admin)) -> list[dict]:
    """Database backups kept on this server (newest first)."""
    from lib.backup import list_backups

    return list_backups(get_auth_repository().runtime)


@router.post("/backups", status_code=201)
async def create_server_backup(_: dict = Depends(require_admin)) -> dict:
    """Takes an integrity-checked database backup right now. Restoring is offline-only
    (scripts/restore_backup.py) so the live database is never overwritten under a running server."""
    from fastapi.concurrency import run_in_threadpool

    from lib.backup import create_backup

    path = await run_in_threadpool(create_backup, get_auth_repository().runtime)
    return {"name": path.name}
