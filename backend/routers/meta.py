"""Public instance identity: used by the desktop shell (readiness), and later by the cloud bridge / mobile app."""

import platform
import uuid

from fastapi import APIRouter

from lib.auth_store import get_auth_repository
from lib.config import API_VERSION, APP_NAME, APP_VERSION, mode
from models.core import utcnow
from models.meta import AppMeta, HealthStatus

router = APIRouter(tags=["meta"])


async def ensure_instance() -> str:
    """Stable id of this installation (one per PC / cloud deployment); future sync tags records with it."""
    return get_auth_repository().ensure_instance_id()


@router.get("/meta", response_model=AppMeta)
async def get_meta() -> AppMeta:
    return AppMeta(app=APP_NAME, version=APP_VERSION, api_version=API_VERSION, mode=mode(),
                   instance_id=await ensure_instance(), platform=platform.system().lower(),
                   server_time=utcnow())


@router.get("/health", response_model=HealthStatus)
async def health() -> HealthStatus:
    """Readiness probe for the desktop shell, load balancers and monitoring: no auth, no heavy work."""
    database = "ok"
    try:
        with get_auth_repository().runtime.connect() as connection:
            connection.execute("SELECT 1").fetchone()
    except Exception:
        database = "error"
    return HealthStatus(status="ok" if database == "ok" else "degraded", app=APP_NAME, version=APP_VERSION,
                        api_version=API_VERSION, database=database, server_time=utcnow())
