"""Read/write helpers for user + system settings. Missing fields fall back to the model defaults."""

from typing import Any

from lib.db import db
from models.core import utcnow
from models.settings import SystemSettings, UserSettings

SYSTEM_ID = "global"


async def get_system() -> SystemSettings:
    doc = await db.system_settings.find_one({"_id": SYSTEM_ID}) or {}
    return SystemSettings(**{k: v for k, v in doc.items() if k in SystemSettings.model_fields})


async def set_system_section(section: str, value: dict[str, Any]) -> None:
    await db.system_settings.update_one({"_id": SYSTEM_ID}, {"$set": {section: value, "updated_at": utcnow()}}, upsert=True)


async def get_user(user_id: str) -> UserSettings:
    doc = await db.user_settings.find_one({"user_id": user_id}) or {}
    return UserSettings(**{k: v for k, v in doc.items() if k in UserSettings.model_fields})


async def set_user_section(user_id: str, section: str, value: dict[str, Any]) -> None:
    await db.user_settings.update_one({"user_id": user_id}, {"$set": {section: value, "updated_at": utcnow()}}, upsert=True)
