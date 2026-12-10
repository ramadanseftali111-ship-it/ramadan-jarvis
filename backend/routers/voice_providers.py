"""External voice providers (ElevenLabs). Admin manages the key (Fernet-encrypted, only a mask is ever returned);
every signed-in user can list voices and pick one. /api/tts falls back to OpenAI natural voice if ElevenLabs fails."""

from fastapi import APIRouter, Depends, HTTPException

from lib.audit import record
from lib.capabilities import capability
from lib.db import db
from lib.elevenlabs import ElevenError, list_voices
from lib.secrets_box import decrypt, encrypt, mask
from lib.security import require_admin, require_user
from models.core import utcnow
from models.settings import VoiceProviderPublic, VoiceProviderUpdate, VoiceProviderVoice

router = APIRouter(prefix="/voice-providers", tags=["voice-providers"])
SLUG = "elevenlabs"
DEFAULT_MODEL = "eleven_multilingual_v2"  # best Turkish quality; eleven_flash_v2_5 = lowest latency


async def load() -> dict:
    doc = await db.voice_providers.find_one({"slug": SLUG}, {"_id": 0})
    if not doc:
        doc = {"slug": SLUG, "name": "ElevenLabs", "api_key_enc": None, "key_mask": "", "status": "untested", "last_error": "",
               "last_tested_at": None, "model_id": DEFAULT_MODEL, "default_voice_id": "", "voices": []}
        await db.voice_providers.insert_one(dict(doc))
    return doc


def eleven_key(doc: dict) -> str | None:
    return decrypt(doc["api_key_enc"]) if doc.get("api_key_enc") else None


def to_public(doc: dict) -> VoiceProviderPublic:
    return VoiceProviderPublic(slug=SLUG, name=doc["name"], configured=bool(doc.get("api_key_enc")), key_mask=doc.get("key_mask", ""),
                               status=doc.get("status", "untested"), last_error=doc.get("last_error", ""), last_tested_at=doc.get("last_tested_at"),
                               model_id=doc.get("model_id", DEFAULT_MODEL), default_voice_id=doc.get("default_voice_id", ""),
                               voices=[VoiceProviderVoice(**v) for v in doc.get("voices", [])])


@router.get("", response_model=list[VoiceProviderPublic])
async def providers(user: dict = Depends(require_user)) -> list[VoiceProviderPublic]:
    return [to_public(await load())]


@router.put(f"/{SLUG}", response_model=VoiceProviderPublic)
async def update(body: VoiceProviderUpdate, user: dict = Depends(require_admin)) -> VoiceProviderPublic:
    doc = await load()
    changes: dict = {}
    if body.clear_key:
        changes.update(api_key_enc=None, key_mask="", status="untested", last_error="", voices=[])
    elif body.api_key:
        changes.update(api_key_enc=encrypt(body.api_key.strip()), key_mask=mask(body.api_key.strip()), status="untested", last_error="")
    if body.model_id:
        changes["model_id"] = body.model_id
    if body.default_voice_id is not None:
        if body.default_voice_id and body.default_voice_id not in {v["id"] for v in doc.get("voices", [])}:
            raise HTTPException(status_code=400, detail="Bu ses listede yok; önce bağlantıyı test edip sesleri yükleyin")
        changes["default_voice_id"] = body.default_voice_id
    await db.voice_providers.update_one({"slug": SLUG}, {"$set": changes})
    await record(actor=user["username"], event="voice_provider.updated", entity_type="voice_provider", entity_id=SLUG,
                 summary="ElevenLabs ayarları güncellendi", details={k: ("***" if k == "api_key_enc" else v) for k, v in changes.items() if k not in ("voices", "key_mask")})
    return to_public(await load())


@router.post(f"/{SLUG}/test", response_model=VoiceProviderPublic)
async def test(user: dict = Depends(require_admin)) -> VoiceProviderPublic:
    """Real connection test: fetches the account's voices with the stored key and caches them."""
    doc = await load()
    key = eleven_key(doc)
    if not key:
        raise HTTPException(status_code=409, detail="ElevenLabs API anahtarı girilmemiş")
    try:
        voices = await list_voices(key)
        changes = {"status": "ok", "last_error": "", "voices": voices}
        if not doc.get("default_voice_id") and voices:
            changes["default_voice_id"] = voices[0]["id"]
    except ElevenError as exc:
        changes = {"status": "error", "last_error": str(exc)}
    except Exception as exc:
        changes = {"status": "error", "last_error": f"ElevenLabs'e ulaşılamadı: {type(exc).__name__}"}
    changes["last_tested_at"] = utcnow()
    await db.voice_providers.update_one({"slug": SLUG}, {"$set": changes})
    await record(actor=user["username"], event="voice_provider.tested", entity_type="voice_provider", entity_id=SLUG,
                 summary=f"ElevenLabs bağlantı testi: {changes['status']}", details={"voices": len(changes.get("voices", []))})
    return to_public(await load())


@capability("voice_eleven", "ElevenLabs sesleri", "Ses", "Harici ElevenLabs sesleriyle konuşma (çalışmazsa doğal sese döner)", module="voice_providers")
async def _cap(user: dict) -> tuple[str, str]:
    doc = await load()
    if not doc.get("api_key_enc"):
        return "disconnected", "API anahtarı girilmedi"
    if doc.get("status") != "ok":
        return "disconnected", doc.get("last_error") or "bağlantı test edilmedi"
    return "active", f"{len(doc.get('voices', []))} ses"
