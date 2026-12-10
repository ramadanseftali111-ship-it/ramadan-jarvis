"""Central AI model router: every chat message is classified into a task and answered by that task's model.

simple   → fast model (greetings, small talk, short questions, commands)
complex  → strong reasoning model (analysis, planning, "neden/nasıl", long messages)
coding   → coding model (code, errors, SQL, scripts)
research → broad-knowledge model (araştır, karşılaştır, kapsamlı rapor)
Order of attempts: task route → (escalate) stronger routes → default model. Unusable routes (disabled provider, no key,
missing model) are skipped and reported, never pretended. History + memory come from our DB, so a switch keeps context.
"""

import re

from lib.db import db
from lib.llm import provider_key
from lib.settings_store import get_system
from models.settings import AiRoute, AiRouteStatus

_CODING = re.compile(r"(\bkod|python|javascript|typescript|\bjava\b|c\+\+|c#|\bsql\b|regex|fonksiyon|\bscript|betik|derle|compile|"
                     r"traceback|exception|hata ayıkla|debug|\bbug\b|api endpoint|react|fastapi|html|css|```)", re.I)
_RESEARCH = re.compile(r"(araştır|kapsamlı|karşılaştır|kaynak|literatür|piyasa|pazar araştırması|rakip analizi|rapor hazırla|trend|istatistik)", re.I)
_COMPLEX = re.compile(r"(analiz|neden|niçin|strateji|planla|plan yap|değerlendir|detaylı|ayrıntılı|adım adım|hesapla|"
                      r"artı(ları)? ve eksi|avantaj|dezavantaj|öner(i|ir misin)|derinlemesine|daha iyi düşün)", re.I)
ORDER = ["simple", "complex", "coding", "research"]
STRONGER = {"simple": ["complex"], "coding": ["complex"], "research": ["complex"], "complex": []}
REASON = {"simple": "kısa sohbet / komut → hızlı model", "complex": "analiz / planlama → güçlü model",
          "coding": "kodlama görevi → kodlama modeli", "research": "araştırma / kapsamlı analiz → araştırma modeli"}


def classify(message: str) -> tuple[str, str]:
    """(task, human-readable reason). Cheap regex + length heuristic, no extra model call."""
    if _CODING.search(message):
        return "coding", REASON["coding"]
    if _RESEARCH.search(message):
        return "research", REASON["research"]
    if _COMPLEX.search(message) or len(message) > 280:
        return "complex", REASON["complex"]
    return "simple", REASON["simple"]


async def _usable(route: AiRoute) -> tuple[dict | None, str, str]:
    if not route.provider_id:
        return None, "", "atanmadı (varsayılan model kullanılır)"
    doc = await db.ai_providers.find_one({"id": route.provider_id}, {"_id": 0})
    if not doc:
        return None, "", "sağlayıcı bulunamadı"
    if not doc.get("enabled", True):
        return None, "", f"{doc['name']} devre dışı"
    if not provider_key(doc):
        return None, "", f"{doc['name']} için API anahtarı yok"
    model = route.model or doc["model"]
    if model not in doc.get("models", []):
        return None, "", f"{model} bu sağlayıcının model listesinde yok"
    return doc, model, ""


async def route_status() -> list[AiRouteStatus]:
    routing = (await get_system()).ai_routing
    out = []
    for task in ORDER:
        route: AiRoute = getattr(routing, task)
        doc, model, reason = await _usable(route)
        name = doc["name"] if doc else ((await db.ai_providers.find_one({"id": route.provider_id}, {"name": 1}) or {}).get("name", "") if route.provider_id else "")
        out.append(AiRouteStatus(task=task, provider_id=route.provider_id, provider_name=name, model=model or route.model, usable=doc is not None, reason=reason))
    return out


async def candidates(task: str, default_doc: dict | None, default_model: str) -> list[tuple[dict, str, str]]:
    """[(provider doc, model, task label)] in the order they should be tried (deduplicated)."""
    routing = (await get_system()).ai_routing
    out: list[tuple[dict, str, str]] = []
    if routing.enabled:
        for t in [task, *(STRONGER[task] if routing.escalate else [])]:
            doc, model, _ = await _usable(getattr(routing, t))
            if doc:
                out.append((doc, model, t))
    if default_doc:
        out.append((default_doc, default_model, "default"))
    seen, uniq = set(), []
    for doc, model, t in out:
        if (doc["id"], model) not in seen:
            seen.add((doc["id"], model))
            uniq.append((doc, model, t))
    return uniq if routing.escalate else uniq[:1]
