"""Live model tracking: which AI model REALLY produced each answer, as reported by the provider's own response.

- requested_model: what JARVIS asked for (route / default / e.g. "route-llm").
- served_model: the model name the provider returned in its response (OpenAI-compatible `model` field, LiteLLM raw
  response `.model`). None when the provider did not report one → shown as "Model bilgisi doğrulanamadı", never guessed.
- Persona is separate: JARVIS's name, character, style and memory live in our prompts/DB, not in the model.
"""

import re

from lib.db import db
from models.core import utcnow
from models.settings import ActiveModel, ModelUse

# sources whose model produced text the user actually sees / hears (connection tests and internal parsers are excluded)
ANSWER_SOURCES = ["chat", "greeting", "hub", "model-check"]
UNVERIFIED = "Model bilgisi doğrulanamadı."

MODEL_Q = re.compile(
    r"((hangi|ne|nasıl bir|which|what)\b[^.?!]{0,40}(yapay\s*zek|model|llm|dil modeli|ai\b))"
    r"|((model|yapay\s*zek\S*)[^.?!]{0,25}(hangisi|nedir|ne\b|adın|ismin))"
    r"|(\b(gpt|claude|gemini|chatgpt|llama|grok)\S*\s*(mi|mı|misin|mısın|musun)\b)"
    r"|(seni\s+(hangi|ne)[^.?!]{0,30}(çalıştır|yönet|üret|besle))", re.I)
_NOT_MODEL_Q = re.compile(r"(model(ler)?i? listele|hangi modeller var|modelleri göster|seçmeli|kullanmalı|önerir|öner\b|tavsiye|daha iyi|karşılaştır|\b(yap|değiştir|seç|ayarla|olsun|geç)\s*[.!]?\s*$)", re.I)


def is_model_question(text: str) -> bool:
    t = text.strip()
    return bool(MODEL_Q.search(t)) and not _NOT_MODEL_Q.search(t)


def served_name(value) -> str | None:
    s = str(value or "").strip()
    return s if s and len(s) <= 120 and "\n" not in s else None


async def record(doc: dict, requested: str, served: str | None, *, source: str, user_id: str | None = None, task: str = "", latency_ms: int = 0) -> None:
    await db.model_usage.insert_one({
        "user_id": user_id, "source": source, "task": task, "provider_id": doc.get("id", ""), "provider_name": doc.get("name", ""),
        "provider_kind": doc.get("kind", ""), "requested_model": requested, "served_model": served, "verified": served is not None,
        "latency_ms": latency_ms, "at": utcnow(),
    })


def _use(d: dict) -> ModelUse:
    return ModelUse(provider_name=d["provider_name"], requested_model=d["requested_model"], served_model=d.get("served_model"),
                    verified=bool(d.get("verified")), task=d.get("task", ""), source=d["source"], at=d["at"])


async def active(user_id: str) -> ActiveModel:
    q = {"source": {"$in": ANSWER_SOURCES}, "$or": [{"user_id": user_id}, {"user_id": None}]}
    rows = await db.model_usage.find(q, {"_id": 0}).sort("at", -1).to_list(10)
    if not rows:
        return ActiveModel(state="none")
    recent = [_use(r) for r in rows]
    distinct = list(dict.fromkeys(r.served_model for r in recent if r.served_model))
    return ActiveModel(state="verified" if recent[0].verified else "unverified", current=recent[0], recent=recent, distinct_recent=distinct)


async def answer_model_question(user: dict) -> tuple[str, str | None]:
    """Spoken answer built from a fresh, provider-verified probe on the model that answers conversation now —
    never from the model's self-description. Returns (text, served model or None)."""
    from lib.llm import LlmError, complete_ex
    from lib.model_router import candidates
    from lib.settings_store import get_system
    from routers.chat import resolve_default
    doc, model, reason = await resolve_default(user["id"])
    cands = await candidates("simple", doc, model)
    if not cands:
        return f"{UNVERIFIED} Şu anda kullanılabilir bir yapay zekâ modeli bağlı değil{': ' + reason if reason else ''}.", None
    served, used = None, None
    for d, m, _t in cands[:2]:
        try:
            _txt, served = await complete_ex(d, m, "Kısa cevap ver.", [{"role": "user", "content": "Sadece OK yaz."}], timeout=20,
                                             source="model-check", user_id=user["id"], task="simple")
            used = (d, m)
            break
        except LlmError:
            continue
    persona = "Model değişse de ben aynı Jarvis'im; adım, karakterim, konuşma tarzım ve hafızam değişmez."
    if not served:
        last = await db.model_usage.find_one({"verified": True, "source": {"$in": ANSWER_SOURCES}, "$or": [{"user_id": user["id"]}, {"user_id": None}]},
                                             {"_id": 0}, sort=[("at", -1)])
        tail = f" Son doğrulanan yanıtım {last['provider_name']} üzerinden {last['served_model']} modelindendi ({last['at']:%d.%m %H:%M} UTC)." if last else ""
        why = " Sağlayıcı yanıtında model adı bildirmedi." if used else " Modele şu an ulaşılamadı."
        return f"{UNVERIFIED}{why}{tail} {persona}", None
    d, m = used
    text = f"Şu anda sohbet yanıtlarımı {d['name']} üzerinden {served} modeli üretiyor; bu adı sağlayıcının kendi yanıtından doğruladım."
    bare = m.split("/", 1)[-1]
    if served.lower() != bare.lower() and not served.lower().startswith(bare.lower()):
        text += f" Ben {m} istedim, sağlayıcı isteği {served} modeline yönlendirdi."
    if (await get_system()).ai_routing.enabled:
        text += " Görev türüne göre model değişebilir; analiz, kodlama ve araştırma isteklerinde başka modeller devreye girebilir ve her yanıtı hangi modelin ürettiğini ayrı ayrı kaydediyorum."
    return f"{text} {persona}", served
