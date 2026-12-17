"""Main JARVIS as orchestrator: understands the request, picks expert agents + operations, dispatches them through the
central queue, collects the results (including handoff children) and writes one spoken Turkish report."""

import json
import re

from lib.auth_store import get_auth_repository
from lib.data_sqlite import AIProvidersSQLiteRepository
from lib.hub_sqlite import HubSQLiteRepository
from lib.hub import engine as en
from lib.hub.catalog import AGENTS, BY_SLUG, admin_only, op_def
from lib.llm import LlmError, complete, provider_key
from lib.model_router import candidates
from lib.redact import redact
from lib.settings_store import get_system
from models.hub import HubRun, PlanStep

HUB_INTENT = re.compile(r"(ajan|instagram|facebook|whatsapp|tiktok|youtube|reklam|kampanya|roas|bütçe öneri|shopify|woocommerce|trendyol|hepsiburada|"
                        r"sipariş|kargo|gönderi|fatura|ödeme|müşteri sor|web site|sitemi|siteyi|yorum|içerik perform|stok|ürünler)", re.I)
RULES = [
    (r"sipariş|order", [("ecommerce", "orders.check")]), (r"stok|ürün", [("ecommerce", "products.read")]), (r"müşteri", [("ecommerce", "customers.read")]),
    (r"kargo|gönderi", [("cargo", "shipments.prepare")]), (r"fatura", [("einvoice", "invoices.check")]), (r"ödeme|bakiye", [("payments", "payments.reconcile")]),
    (r"reklam|kampanya|roas|cpa|ctr", [("ads", "campaigns.analyze")]), (r"bütçe", [("ads", "budget.recommend")]),
    (r"yorum", [("social", "comments.review")]), (r"içerik|gönderi perform|etkileşim", [("social", "content.analyze")]), (r"mesaj", [("social", "inbox.check")]),
    (r"site", [("custom_site", "site.inspect")]),
]
GROUPS = {"ecommerce": ["shopify", "woocommerce", "trendyol", "hepsiburada", "custom_site"], "ads": ["meta_ads", "tiktok_ads", "google_ads"],
          "social": ["instagram", "facebook", "tiktok", "youtube", "whatsapp"]}


def is_hub_request(message: str) -> bool:
    return bool(HUB_INTENT.search(message))


async def _llm_doc():
    default = (await get_system()).ai_default
    doc = AIProvidersSQLiteRepository(get_auth_repository().runtime).get_id(default.provider_id) if default.provider_id else None
    if doc and (not doc.get("enabled", True) or not provider_key(doc)):
        doc = None
    return await candidates("complex", doc, default.model or (doc or {}).get("model", ""))


async def _ready_ops(role: str = "admin") -> dict[str, list[str]]:
    """Ops JARVIS may plan for this user: never approval ops, and for operators never admin-only (write / PII / PC) ops."""
    out: dict[str, list[str]] = {}
    for slug, a in AGENTS.items():
        ops = [o.key for o in a["ops"] if not o.approval and not (role != "admin" and admin_only(o)) and (await en.runnable(slug, o.key))[0]]
        if ops:
            out[slug] = ops
    return out


def _mentioned(message: str) -> list[str]:
    low = message.lower()
    names = {"meta_ads": "meta ads", "tiktok_ads": "tiktok ads", "google_ads": "google ads", "custom_site": "web site", "whatsapp": "whatsapp", "crm": "müşteri ilişkileri"}
    return [s for s in AGENTS if names.get(s, BY_SLUG[s]["name"].lower()) in low or s in low]


def rule_plan(message: str, ready: dict[str, list[str]]) -> list[PlanStep]:
    named = _mentioned(message)
    steps: list[PlanStep] = []
    for rx, wants in RULES:
        if not re.search(rx, message, re.I):
            continue
        for group, op in wants:
            pool = [group] if group in AGENTS else GROUPS[group]
            for slug in [s for s in pool if (not named or s in named)]:
                if op in ready.get(slug, []):
                    steps.append(PlanStep(agent_slug=slug, op=op, reason=f"'{rx.split('|')[0]}' isteği"))
    if not steps and named:
        for slug in named:
            for op in ready.get(slug, [])[:1]:
                steps.append(PlanStep(agent_slug=slug, op=op, reason="ajan adı geçti"))
    uniq = {(s.agent_slug, s.op): s for s in steps}
    return list(uniq.values())[:6]


async def ai_plan(message: str, ready: dict[str, list[str]]) -> list[PlanStep] | None:
    cands = await _llm_doc()
    if not cands or not ready:
        return None
    menu = "\n".join(f"- {s} ({AGENTS[s]['name']}): " + ", ".join(f"{o} = {op_def(s, o).name}" for o in ops) for s, ops in ready.items())
    system = ("Sen MERIS'in görev planlayıcısısın. Kullanıcının isteğini yalnızca aşağıdaki HAZIR ajan işlemleriyle karşıla. "
              'Sadece JSON döndür: {"steps":[{"agent_slug":"...","op":"...","input":{},"reason":"kısa"}]}. En fazla 6 adım. '
              "orders.lookup için input {\"query\": \"sipariş no veya müşteri\"}, content.draft için {\"topic\": \"...\"}. Uygun işlem yoksa steps boş.\n\nHAZIR İŞLEMLER:\n" + menu)
    for d, m, _t in cands[:2]:
        try:
            raw = await complete(d, m, system, [{"role": "user", "content": redact(message)[0]}], timeout=25, source="hub-planner")
            data = json.loads(re.search(r"\{.*\}", raw, re.S).group(0))
            steps = [PlanStep(**s) for s in data.get("steps", [])[:6] if isinstance(s, dict)]
            return [s for s in steps if s.op in ready.get(s.agent_slug, [])]
        except (LlmError, AttributeError, ValueError, TypeError):
            continue
    return None


async def report(message: str, tasks: list[dict]) -> str:
    lines = []
    for t in tasks:
        name = AGENTS.get(t["agent_slug"], {}).get("name", t["agent_slug"])
        if t["status"] == "succeeded":
            lines.append(f"{name} ({t['op_name']}): {(t.get('result') or {}).get('summary', '')}")
        elif t["status"] == "awaiting_approval":
            lines.append(f"{name} ({t['op_name']}): Onay Merkezi'nde onayınızı bekliyor")
        elif t["status"] in ("queued", "running"):
            lines.append(f"{name} ({t['op_name']}): hâlâ çalışıyor")
        else:
            lines.append(f"{name} ({t['op_name']}): başarısız — {t.get('error', '')}")
    plain = " ".join(lines)
    cands = await _llm_doc()
    for d, m, _t in cands[:2]:
        try:
            return redact((await complete(d, m, "Sen MERIS'sin. Uzman ajanlarının sonuçlarını kullanıcıya sesli, doğal Türkçe ile en fazla 5 cümlede raporla. "
                                          "Rakamları koru, uydurma, markdown kullanma. Başarısız veya onay bekleyenleri açıkça söyle.",
                                          [{"role": "user", "content": f"İstek: {message}\nSonuçlar: {plain}"}], timeout=25, source="hub")).strip())[0]
        except LlmError:
            continue
    return plain


async def orchestrate(message: str, user: dict, wait_seconds: int) -> tuple[bool, str, HubRun | None, list[dict]]:
    ready = await _ready_ops(user.get("role", "operator"))
    if not ready:
        return True, ("Şu an çalışmaya hazır uzman ajan yok: hiçbir platform bağlı değil. Uygulama Merkezi'nden bir platformun bağlantı bilgilerini girip "
                      "testi geçtiğinde ilgili ajan devreye girer."), None, []
    plan = await ai_plan(message, ready)
    planner = "ai" if plan else "rules"
    if not plan:
        plan = rule_plan(message, ready)
    if not plan:
        names = ", ".join(AGENTS[s]["name"] for s in ready)
        return True, f"Bu isteği hazır ajanlarla karşılayamadım. Şu an çalışabilen ajanlar: {names}.", None, []
    run = HubRun(message=redact(message)[0], planner=planner, plan=plan, created_by=user["username"])
    ids, refused = [], []
    for s in plan:
        try:
            t, _dup = await en.enqueue(s.agent_slug, s.op, s.input, origin="jarvis", actor=user["username"], run_id=run.id, role=user.get("role", "operator"))
            ids.append(t.id)
        except en.HubError as exc:
            refused.append(f"{AGENTS[s.agent_slug]['name']}: {exc}")
    run.task_ids = ids
    HubSQLiteRepository(get_auth_repository().runtime).append_hub_run(run.model_dump(mode="json"))
    await en.log("jarvis.dispatched", f"MERIS görevi dağıttı ({planner}): " + ", ".join(f"{s.agent_slug}/{s.op}" for s in plan))
    tasks = await en.wait_for(ids, wait_seconds) if ids else []
    reply = await report(message, tasks) if tasks else ""
    if refused:
        reply = (reply + " " if reply else "") + "Çalıştıramadıklarım: " + "; ".join(refused) + "."
    done = all(t["status"] not in ("queued", "running") for t in tasks)
    HubSQLiteRepository(get_auth_repository().runtime).update_hub_run(run.id, "done" if done else "partial", reply)
    run.status, run.summary = ("done" if done else "partial"), reply
    if not done:
        reply += " Kalan görevler arka planda sürüyor; Uygulama Merkezi'nden takip edebilirsin."
    return True, reply, run, tasks
