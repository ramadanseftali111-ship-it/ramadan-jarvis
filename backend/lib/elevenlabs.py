"""ElevenLabs over plain REST (httpx). The key is the admin's, stored Fernet-encrypted in Mongo (never returned)."""

import httpx

from lib.secrets_box import scrub

BASE = "https://api.elevenlabs.io"


class ElevenError(Exception):
    pass


def _err(res: httpx.Response, key: str) -> ElevenError:
    try:
        detail = res.json().get("detail")
        msg = detail.get("message") if isinstance(detail, dict) else str(detail or "")
    except Exception:
        msg = res.text[:200]
    hint = {401: "API anahtarı geçersiz", 403: "anahtarın bu işlem için izni yok", 429: "kota / hız sınırı aşıldı"}.get(res.status_code, f"HTTP {res.status_code}")
    return ElevenError(scrub(f"ElevenLabs: {hint}" + (f" — {msg[:160]}" if msg else ""), key))


async def list_voices(key: str) -> list[dict]:
    async with httpx.AsyncClient(timeout=httpx.Timeout(20, connect=8)) as c:
        res = await c.get(f"{BASE}/v1/voices", headers={"xi-api-key": key})
    if res.status_code != 200:
        raise _err(res, key)
    out = []
    for v in res.json().get("voices", []):
        labels = v.get("labels") or {}
        out.append({"id": v.get("voice_id", ""), "name": v.get("name", ""), "gender": str(labels.get("gender", "")).lower(),
                    "accent": labels.get("accent", ""), "age": labels.get("age", ""), "description": labels.get("description", "") or v.get("description") or "",
                    "category": v.get("category", ""), "preview_url": v.get("preview_url") or ""})
    return out


async def synthesize(key: str, voice_id: str, text: str, model_id: str) -> bytes:
    async with httpx.AsyncClient(timeout=httpx.Timeout(30, connect=8)) as c:
        res = await c.post(f"{BASE}/v1/text-to-speech/{voice_id}", params={"output_format": "mp3_44100_128"},
                           headers={"xi-api-key": key, "accept": "audio/mpeg"}, json={"text": text, "model_id": model_id})
    if res.status_code != 200:
        raise _err(res, key)
    return res.content
