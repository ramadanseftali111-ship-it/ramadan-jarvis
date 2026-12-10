"""Settings Center: per-user (general, voice, profile) and system-wide (permissions, internet, security) settings."""

from fastapi import APIRouter, Depends

from lib.audit import record
from lib.config import mode
from lib.db import db
from lib.secrets_box import encryption_ready
from lib.security import FAILURE_WINDOW, MAX_IP_FAILURES, MAX_USER_FAILURES, idle_minutes, max_hours, require_admin, require_user
from lib.settings_store import get_system, get_user, set_system_section, set_user_section
from models.core import utcnow
from models.settings import (ConversationSettings, GeneralSettings, InternetSettings, PermissionSettings, ProfileUpdate, RuntimeInfo,
                             SecurityPrefs, SettingsBundle, VoiceSettings)
from routers.actions import ttl_minutes

router = APIRouter(prefix="/settings", tags=["settings"])


@router.get("", response_model=SettingsBundle)
async def get_settings(user: dict = Depends(require_user)) -> SettingsBundle:
    runtime = RuntimeInfo(mode=mode(), session_idle_minutes=idle_minutes(), session_max_hours=max_hours(),
                          max_user_failures=MAX_USER_FAILURES, max_ip_failures=MAX_IP_FAILURES,
                          failure_window_minutes=int(FAILURE_WINDOW.total_seconds() // 60),
                          approval_ttl_minutes=ttl_minutes(), encryption_ready=encryption_ready())
    return SettingsBundle(user=await get_user(user["id"]), system=await get_system(), runtime=runtime,
                          can_edit_system=user["role"] == "admin")


async def _save_user(user: dict, section: str, body) -> None:
    await set_user_section(user["id"], section, body.model_dump())
    await record(actor=user["username"], event=f"settings.{section}_updated", entity_type="settings",
                 entity_id=user["id"], summary=f"Ayarlar güncellendi: {section}")


async def _save_system(user: dict, section: str, body) -> None:
    await set_system_section(section, body.model_dump())
    await record(actor=user["username"], event=f"settings.{section}_updated", entity_type="settings",
                 entity_id="global", summary=f"Sistem ayarları güncellendi: {section}", details=body.model_dump())


@router.put("/general", response_model=GeneralSettings)
async def put_general(body: GeneralSettings, user: dict = Depends(require_user)) -> GeneralSettings:
    await _save_user(user, "general", body)
    return body


@router.put("/voice", response_model=VoiceSettings)
async def put_voice(body: VoiceSettings, user: dict = Depends(require_user)) -> VoiceSettings:
    await _save_user(user, "voice", body)
    return body


@router.put("/conversation", response_model=ConversationSettings)
async def put_conversation(body: ConversationSettings, user: dict = Depends(require_user)) -> ConversationSettings:
    await _save_user(user, "conversation", body)
    return body


@router.patch("/profile", response_model=ProfileUpdate)
async def patch_profile(body: ProfileUpdate, user: dict = Depends(require_user)) -> ProfileUpdate:
    name = body.display_name.strip()
    await db.users.update_one({"id": user["id"]}, {"$set": {"display_name": name, "updated_at": utcnow()}})
    await record(actor=user["username"], event="user.profile_updated", entity_type="user", entity_id=user["id"],
                 summary=f"Görünen ad güncellendi: {name}")
    return ProfileUpdate(display_name=name)


@router.put("/permissions", response_model=PermissionSettings)
async def put_permissions(body: PermissionSettings, user: dict = Depends(require_admin)) -> PermissionSettings:
    await _save_system(user, "permissions", body)
    return body


@router.put("/internet", response_model=InternetSettings)
async def put_internet(body: InternetSettings, user: dict = Depends(require_admin)) -> InternetSettings:
    await _save_system(user, "internet", body)
    return body


@router.put("/security", response_model=SecurityPrefs)
async def put_security(body: SecurityPrefs, user: dict = Depends(require_admin)) -> SecurityPrefs:
    await _save_system(user, "security", body)
    return body
