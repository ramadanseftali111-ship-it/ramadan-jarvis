"""Public instance identity: used by the desktop shell (readiness), and later by the cloud bridge / mobile app."""

import platform
import uuid

from fastapi import APIRouter

from lib.config import API_VERSION, APP_NAME, APP_VERSION, mode
from lib.db import db
from models.core import utcnow
from models.meta import AppMeta

router = APIRouter(tags=["meta"])


async def ensure_instance() -> str:
    """Stable id of this installation (one per PC / cloud deployment); future sync tags records with it."""
    await db.instance.update_one(
        {"_id": "self"},
        {"$setOnInsert": {"instance_id": str(uuid.uuid4()), "created_at": utcnow(), "setup_done": False}},
        upsert=True,
    )
    doc = await db.instance.find_one({"_id": "self"})
    return doc["instance_id"]


@router.get("/meta", response_model=AppMeta)
async def get_meta() -> AppMeta:
    return AppMeta(app=APP_NAME, version=APP_VERSION, api_version=API_VERSION, mode=mode(),
                   instance_id=await ensure_instance(), platform=platform.system().lower(),
                   server_time=utcnow())
