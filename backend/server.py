import asyncio
from contextlib import asynccontextmanager
from fastapi import FastAPI, APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from dotenv import load_dotenv
from starlette.middleware.cors import CORSMiddleware
import os
import logging
from pathlib import Path
from pydantic import BaseModel, Field
from typing import List
import uuid
from datetime import datetime
from routers.report import router as report_router
from routers.tasks import router as tasks_router
from routers.agents import router as agents_router
from routers.actions import router as actions_router
from routers.audit import router as audit_router
from routers.plugins import router as plugins_router
from routers.system import router as system_router
from routers.auth import router as auth_router
from routers.security import router as security_router
from routers.meta import ensure_instance, router as meta_router
from routers.settings import router as settings_router
from routers.ai import ensure_ai_providers, router as ai_router
from routers.memory import router as memory_router
from routers.ai_agents import router as ai_agents_router
from routers.automations import cron_router, router as automations_router
from routers.apks import router as apks_router
from routers.chat import router as chat_router
from routers.machine import router as machine_router
from routers.assistant import router as assistant_router
from routers.capabilities import router as capabilities_router
from routers.voice_providers import router as voice_providers_router
from routers.desktop_release import router as desktop_release_router
from routers.hub import desktop_router as hub_desktop_router, public_router as hub_public_router, router as hub_router
from lib.hub.engine import ensure_agents as ensure_hub_agents, worker_loop as hub_worker_loop


ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')

# SQLite data access for the desktop application
from lib.audit import record
from lib.auth_store import cleanup_auth_loop, get_auth_repository
from lib.config import production_warnings, validate_db_backend
from lib.db_backend import close_database_runtime, initialize_runtime_for_app
from lib.http_security import SecurityHeadersMiddleware
from lib.security import allowed_origins, client_ip, ensure_admin, origin_allowed, require_admin, require_user


async def _bootstrap() -> None:
    from lib.hub import netguard
    if netguard.test_allow_env_set():  # ignored outside pytest anyway (fail-closed); flag the misconfiguration loudly
        logging.getLogger(__name__).error("HUB_NETGUARD_TEST_ALLOW is set in the server environment; it is IGNORED outside tests. Remove it.")
    for _issue in production_warnings():
        logging.getLogger(__name__).warning("Sunucu yapılandırma uyarısı: %s", _issue)
    # MongoDB startup seeding and index creation are removed.
    await ensure_instance()
    await ensure_admin()
    # AI and Hub seeds use SQLite repositories during startup.

# Startup runs before the yield, shutdown after it. Add your own setup/teardown here.
@asynccontextmanager
async def lifespan(app: FastAPI):
    backend = validate_db_backend()
    # Central runtime bootstrap before traffic.
    # SQLite: schema/index bootstrap (idempotent). PostgreSQL: apply migrations (controlled, fail-fast).
    runtime = initialize_runtime_for_app(apply_postgres_migrations=(backend == "postgres"))
    from lib.backup import backup_loop

    app.state.index_task = asyncio.create_task(_bootstrap())  # background: a big index build must not block boot
    app.state.hub_worker = asyncio.create_task(hub_worker_loop())  # expert-agent task queue + scheduler
    app.state.auth_cleanup = asyncio.create_task(cleanup_auth_loop())
    app.state.backup_task = asyncio.create_task(backup_loop(get_auth_repository().runtime))
    try:
        yield
    finally:
        for task in (app.state.auth_cleanup, app.state.backup_task, getattr(app.state, "hub_worker", None)):
            if task is not None:
                task.cancel()
        for task in (app.state.auth_cleanup, app.state.backup_task, getattr(app.state, "hub_worker", None)):
            if task is not None:
                try:
                    await task
                except asyncio.CancelledError:
                    pass
        try:
            close_database_runtime()
        except Exception:
            pass


# Create the main app without a prefix
app = FastAPI(lifespan=lifespan)

# Create a router with the /api prefix
api_router = APIRouter(prefix="/api")


# Define Models
class StatusCheck(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    client_name: str
    timestamp: datetime = Field(default_factory=datetime.utcnow)

class StatusCheckCreate(BaseModel):
    client_name: str

# Add your routes to the router instead of directly to app
@api_router.get("/")
async def root():
    return {"message": "Hello World"}

@api_router.post("/status", response_model=StatusCheck, dependencies=[Depends(require_admin)])
async def create_status_check(input: StatusCheckCreate):
    status_dict = input.model_dump()
    status_obj = StatusCheck(**status_dict)
    from lib.core_store import get_status_checks_repository
    get_status_checks_repository().create(status_obj.model_dump(mode="json"))
    return status_obj

@api_router.get("/status", response_model=List[StatusCheck], dependencies=[Depends(require_admin)])
async def get_status_checks():
    from lib.core_store import get_status_checks_repository
    status_checks = get_status_checks_repository().list(1000)
    return [StatusCheck(**status_check) for status_check in status_checks]

app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=allowed_origins(),  # explicit list from backend/.env; "*" is ignored
    allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
    allow_headers=["Content-Type", "X-CSRF-Token", "X-Enrollment-Key", "X-Agent-Token"],
)
# Outermost middleware: every response (including CORS/error responses) carries the baseline headers.
app.add_middleware(SecurityHeadersMiddleware)


@app.middleware("http")
async def reject_foreign_origins(request: Request, call_next):
    """Browsers attach Origin to cross-site requests: anything not on the allow-list never reaches a route."""
    origin = request.headers.get("origin")
    if request.url.path.startswith("/api") and origin and not origin_allowed(request, origin):
        await record(actor="anonymous", event="security.origin_rejected", entity_type="request", entity_id="-",
                     summary=f"İzin verilmeyen kaynaktan istek engellendi: {origin} → {request.method} {request.url.path}",
                     details={"ip": client_ip(request)})
        return JSONResponse(status_code=403, content={"detail": "Bu kaynaktan gelen isteklere izin verilmiyor"})
    return await call_next(request)

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Include all routers last so every endpoint remains under /api.
signed_in = [Depends(require_user)]
api_router.include_router(meta_router)  # public: version/mode/instance id (desktop shell readiness, future clients)
api_router.include_router(auth_router)
api_router.include_router(security_router)  # admin-only (route-level require_admin)
api_router.include_router(agents_router)  # per-route auth: register/heartbeat use agent credentials, management needs admin
api_router.include_router(cron_router)  # platform cron webhook: Bearer WEBHOOK_CRON_SECRET, no session
api_router.include_router(hub_public_router)  # platform webhooks (secret URL + HMAC) and OAuth callback (one-time state)
api_router.include_router(hub_desktop_router)  # Windows agent task protocol: X-Agent-Token
api_router.include_router(desktop_release_router)  # public: desktop app update manifest + installer download (SHA-256 verified by the app)
for _r in (report_router, tasks_router, actions_router, audit_router, plugins_router, system_router,
           settings_router, ai_router, memory_router, ai_agents_router, automations_router, apks_router,
           chat_router, machine_router, assistant_router, capabilities_router, voice_providers_router, hub_router):
    api_router.include_router(_r, dependencies=signed_in)
app.include_router(api_router)
