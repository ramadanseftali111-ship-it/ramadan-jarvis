"""Expert agent handlers: what each operation REALLY does, using live connectors, peer agents and the AI model.

Ctx gives a handler: progress(), fetch(source) [live connector], request(peer, op) [inline, logged agent→agent
request/response], handoff(to, op) [queued child task], propose(op) [approval-gated write], llm() [default model].
Results: {"summary", "metrics", "items", "draft"?, "notes"} — summary is what MERIS reports to the user.
"""

import re
from datetime import datetime, timezone

from lib.auth_store import get_auth_repository
from lib.hub_sqlite import HubSQLiteRepository
from lib.hub import connectors as cx
from lib.hub import engine as en
from lib.hub.catalog import AGENTS, BY_SLUG, ECOMMERCE, op_def
from lib.llm import LlmError, complete, provider_key
from lib.model_router import candidates
from lib.redact import redact
from lib.settings_store import get_system
from models.core import utcnow


class Ctx:
    def __init__(self, task: dict):
        self.task, self.slug, self.op, self.inp = task, task["agent_slug"], task["op"], task.get("input", {}) or {}
        self.platform = BY_SLUG[self.slug]
        self.cfg: dict = {}
        self.sec: dict = {}
        self.agent: dict = {}
        self.method = ""

    async def load(self) -> None:
        c = await en.get_conn(self.slug)
        self.cfg, self.sec = c.get("config", {}), en.unseal(c.get("creds_enc"))
        self.agent = await en.get_agent(self.slug)

    async def progress(self, pct: int, note: str) -> None:
        await en._progress(self.task["id"], pct, note)

    async def fetch(self, source: str):
        fn = cx.LIVE.get(self.slug, {}).get(source)
        if not fn:
            raise en.HubError(f"{self.platform['name']} için '{source}' canlı bağlayıcısı yok")
        self.method = "rest" if self.slug == "custom_site" else "api"
        return await fn(self.cfg, self.sec, self.inp)

    async def request(self, peer: str, op: str, inp: dict | None = None) -> dict:
        """Synchronous agent→agent request (child task recorded, request + response logged)."""
        ok, why = await en.runnable(peer, op)
        if not ok:
            raise en.HubError(f"{AGENTS[peer]['name']}: {why}")
        child = en.HubTask(agent_slug=peer, op=op, op_name=op_def(peer, op).name, input=inp or {}, origin="handoff", status="running",
                           parent_id=self.task["id"], run_id=self.task.get("run_id"), created_by=self.slug, started_at=utcnow(), data_mode="live")
        HubSQLiteRepository(get_auth_repository().runtime).upsert_task(child.model_dump())
        await en.note_handoff(self.slug, peer, "request", f"{AGENTS[self.slug]['name']} → {AGENTS[peer]['name']}: {child.op_name}", self.task["id"], child.id)
        sub = Ctx(child.model_dump())
        await sub.load()
        try:
            res = await execute(sub)
        except Exception as exc:
            await en.finish(child.model_dump(), error=str(exc)[:300], method=sub.method)
            raise
        await en.finish(child.model_dump(), result=res, method=sub.method)
        await en.note_handoff(peer, self.slug, "response", res.get("summary", "")[:300], self.task["id"], child.id)
        return res

    async def handoff(self, to: str, op: str, inp: dict, why: str) -> str | None:
        try:
            child, _dup = await en.enqueue(to, op, inp, origin="handoff", actor=self.slug, parent_id=self.task["id"], run_id=self.task.get("run_id"))
        except en.HubError as exc:
            await en.log("handoff.refused", f"{AGENTS[to]['name']} görevi alamadı: {exc}", agent=self.slug, task_id=self.task["id"], level="warn")
            return None
        await en.note_handoff(self.slug, to, "handoff", why, self.task["id"], child.id)
        return child.id

    async def propose(self, agent: str, op: str, inp: dict, preview: str) -> str | None:
        try:
            t, _ = await en.enqueue(agent, op, inp, origin="handoff", actor=self.slug, parent_id=self.task["id"], run_id=self.task.get("run_id"), preview=preview)
            return t.approval_id
        except en.HubError as exc:
            await en.log("proposal.refused", f"Onaya sunulamadı: {exc}", agent=self.slug, task_id=self.task["id"], level="warn")
            return None

    async def llm(self, prompt: str, max_sentences: int = 5) -> str:
        """Default model through the router (complex task). Empty string when no model is usable — caller falls back to rules."""
        default = (await get_system()).ai_default
        from lib.data_sqlite import AIProvidersSQLiteRepository
        doc = AIProvidersSQLiteRepository(get_auth_repository().runtime).get_id(default.provider_id) if default.provider_id else None
        if doc and (not doc.get("enabled", True) or not provider_key(doc)):
            doc = None
        mem = await en.recent_memory(self.slug, 5)
        system = (self.agent.get("instructions", "") + f"\n\nEn fazla {max_sentences} cümle, Türkçe, düz metin (markdown yok)."
                  + ("\nSon çalışmalarından notlar:\n- " + "\n- ".join(mem) if mem else ""))
        for d, m, _t in await candidates("complex", doc, default.model or (doc or {}).get("model", "")):
            try:
                return redact((await complete(d, m, system, [{"role": "user", "content": redact(prompt)[0]}], timeout=45, source="hub")).strip())[0]
            except LlmError:
                continue
        return ""


def _hours_since(iso: str) -> float:
    try:
        dt = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
        dt = dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        return (utcnow() - dt).total_seconds() / 3600
    except Exception:
        return 0.0


def _pct(a: float, b: float) -> float:
    return round(a / b * 100, 2) if b else 0.0


# ---------- e-commerce ----------
async def orders_check(ctx: Ctx) -> dict:
    await ctx.progress(20, "Siparişler platformdan okunuyor")
    orders = await ctx.fetch("orders")
    await ctx.progress(70, "Siparişler sınıflandırılıyor")
    by: dict[str, int] = {}
    for o in orders:
        by[o["status"]] = by.get(o["status"], 0) + 1
    new24 = [o for o in orders if _hours_since(o["created_at"]) <= 24]
    late = [o for o in orders if o["status"] in ("paid", "pending") and o["fulfillment"] != "fulfilled" and _hours_since(o["created_at"]) > 48]
    to_ship = [o for o in orders if o["status"] == "paid" and o["fulfillment"] != "fulfilled"]
    summary = (f"{len(orders)} sipariş okundu: son 24 saatte {len(new24)} yeni, kargolanmayı bekleyen {len(to_ship)}, 48 saati geçip hâlâ gönderilmeyen {len(late)}."
               + (f" Geciken: {', '.join(o['number'] for o in late[:5])}." if late else ""))
    return {"summary": summary, "metrics": {"toplam": len(orders), "yeni_24s": len(new24), "kargo_bekleyen": len(to_ship), "geciken": len(late), **{f"durum_{k}": v for k, v in by.items()}},
            "items": orders[:30], "to_ship": to_ship[:30]}


async def orders_lookup(ctx: Ctx) -> dict:
    q = str(ctx.inp.get("query") or ctx.inp.get("order_ref") or ctx.inp.get("customer") or "").strip()
    if not q:
        raise en.HubError("Sorgu için sipariş numarası veya müşteri adı gerekli")
    orders = await ctx.fetch("orders")
    digits = re.sub(r"\D", "", q)
    hits = [o for o in orders if (digits and re.sub(r"\D", "", o["number"]) == digits) or q.lower() in o["customer"].lower()]
    if not hits:
        return {"summary": f"'{q}' ile eşleşen sipariş bulunamadı ({len(orders)} sipariş tarandı).", "metrics": {"eslesen": 0}, "items": []}
    o = hits[0]
    st = {"paid": "ödendi, kargoya hazırlanıyor", "pending": "ödeme/onay bekliyor", "shipped": "kargoya verildi", "delivered": "teslim edildi", "cancelled": "iptal edildi", "refunded": "iade edildi"}
    return {"summary": f"{o['number']} ({o['customer']}): {st.get(o['status'], o['status'])}, tutar {o['total']} {o['currency']}.", "metrics": {"eslesen": len(hits)}, "items": hits[:5], "order": o}


async def products_read(ctx: Ctx) -> dict:
    ps = await ctx.fetch("products")
    out = [p for p in ps if p["stock"] <= 0]
    low = [p for p in ps if 0 < p["stock"] < 5]
    return {"summary": f"{len(ps)} ürün: {len(out)} tükendi, {len(low)} kritik stokta." + (f" Tükenen: {', '.join(p['name'] for p in out[:5])}." if out else ""),
            "metrics": {"urun": len(ps), "tukenen": len(out), "kritik_stok": len(low)}, "items": ps[:40]}


async def customers_read(ctx: Ctx) -> dict:
    cs = sorted(await ctx.fetch("customers"), key=lambda c: -c["total_spent"])
    return {"summary": f"{len(cs)} müşteri okundu." + (f" En değerli: {cs[0]['name']} ({cs[0]['total_spent']:.0f})." if cs else ""), "metrics": {"musteri": len(cs)}, "items": cs[:30]}


async def write_op(ctx: Ctx) -> dict:
    if not ctx.task.get("approved"):
        raise en.HubError("Onaylanmamış yazma işlemi çalıştırılamaz")
    await ctx.progress(40, "Onaylı işlem platformda uygulanıyor")
    res = await ctx.fetch(cx.OP_SOURCE[ctx.op])
    return {"summary": res["message"], "metrics": {}, "items": []}


# ---------- social ----------
NEG = re.compile(r"(kötü|bozuk|iade|gelmedi|şikayet|çalışmıyor|rezalet|berbat|geç kaldı|sorun|hasarlı)", re.I)
POS = re.compile(r"(harika|güzel|süper|teşekkür|mükemmel|uygun|bayıldım|👏|😍)", re.I)
ORDER_Q = re.compile(r"(sipariş|kargo|teslim|#\s?\d{3,})", re.I)


async def content_analyze(ctx: Ctx) -> dict:
    posts = await ctx.fetch("posts")
    if not posts:
        return {"summary": "Hesapta analiz edilecek içerik bulunamadı.", "metrics": {"icerik": 0}, "items": []}
    for p in posts:
        p["engagement"] = p["likes"] + p["comments"]
        p["rate"] = _pct(p["engagement"], p["reach"]) if p.get("reach") else None
    ranked = sorted(posts, key=lambda p: -p["engagement"])
    avg = sum(p["engagement"] for p in posts) / len(posts)
    s = f"{len(posts)} içerik analiz edildi; ortalama etkileşim {avg:.0f}. En iyi: \"{ranked[0]['caption'][:60]}\" ({ranked[0]['engagement']}), en zayıf: \"{ranked[-1]['caption'][:60]}\" ({ranked[-1]['engagement']})."
    tip = await ctx.llm(f"Bu içerik performans verisine bakarak 2 cümlelik somut öneri ver:\n{[(p['caption'][:80], p['engagement'], p['rate']) for p in ranked[:10]]}", 2)
    return {"summary": s + (f" Öneri: {tip}" if tip else ""), "metrics": {"icerik": len(posts), "ort_etkilesim": round(avg, 1)}, "items": ranked[:20]}


async def comments_review(ctx: Ctx) -> dict:
    cs = await ctx.fetch("comments")
    for c in cs:
        c["sentiment"] = "negative" if NEG.search(c["text"]) else "positive" if POS.search(c["text"]) else "neutral"
        c["needs_reply"] = c["sentiment"] == "negative" or "?" in c["text"]
    neg = [c for c in cs if c["sentiment"] == "negative"]
    reply = [c for c in cs if c["needs_reply"]]
    return {"summary": f"{len(cs)} yorum incelendi: {len(neg)} olumsuz, {len(reply)} yanıt bekliyor." + (f" Örnek şikâyet: \"{neg[0]['text'][:80]}\"." if neg else ""),
            "metrics": {"yorum": len(cs), "olumsuz": len(neg), "yanit_bekleyen": len(reply)}, "items": cs[:40]}


async def inbox_check(ctx: Ctx) -> dict:
    """Messages arrive by webhook (Meta does not offer polling for DMs). Unprocessed message events are read here."""
    ctx.method = "webhook"
    evs = HubSQLiteRepository(get_auth_repository().runtime).list_unprocessed_events(ctx.slug, 50)
    handed = 0
    for e in evs:
        msg = e.get("message") or {}
        if ORDER_Q.search(msg.get("text", "")):
            ref = re.search(r"#?\s?(\d{3,})", msg.get("text", ""))
            if await ctx.handoff("crm", "customer.answer_order_question", {"customer": msg.get("from", ""), "message": msg.get("text", "")[:500], "order_ref": ref.group(1) if ref else "",
                                                                         "source_agent": ctx.slug, "recipient_id": msg.get("from_id", "")}, "Müşteri sipariş sorusu → Müşteri İlişkileri Ajanı"):
                handed += 1
        HubSQLiteRepository(get_auth_repository().runtime).mark_event_processed(e["id"])
    return {"summary": f"{len(evs)} yeni mesaj işlendi; {handed} sipariş sorusu Müşteri İlişkileri Ajanına aktarıldı." if evs else "Webhook ile gelen yeni mesaj yok.",
            "metrics": {"mesaj": len(evs), "aktarilan": handed}, "items": [e.get("message", {}) for e in evs][:30]}


async def content_draft(ctx: Ctx) -> dict:
    topic = str(ctx.inp.get("topic") or "markanın bu haftaki öne çıkan ürünü")
    text = await ctx.llm(f"{ctx.platform['name']} için şu konuda paylaşım metni taslağı yaz (hashtag'lerle birlikte): {topic}", 6)
    if not text:
        raise en.HubError("Taslak için kullanılabilir yapay zekâ modeli yok (Ayarlar › Model Yönetimi)")
    ctx.method = "ai"
    return {"summary": f"'{topic}' için taslak hazır. Yayınlama bağlayıcısı olmadığı için taslak yalnızca kaydedildi.", "metrics": {}, "items": [], "draft": text}


# ---------- ads ----------
def _metrics(c: dict) -> dict:
    return {"ctr": _pct(c["clicks"], c["impressions"]), "cpa": round(c["spend"] / c["conversions"], 2) if c["conversions"] else None,
            "roas": round(c["revenue"] / c["spend"], 2) if c["spend"] else 0.0, "cvr": _pct(c["conversions"], c["clicks"])}


async def campaigns_analyze(ctx: Ctx) -> dict:
    cs = await ctx.fetch("campaigns")
    drops = []
    for c in cs:
        c["m"], c["m_prev"] = _metrics(c), _metrics(c["prev"]) if c.get("prev") else None
        if c["m_prev"]:
            for k in ("roas", "ctr", "cvr"):
                if c["m_prev"][k] and c["m"][k] < c["m_prev"][k] * 0.8:
                    drops.append(f"{c['name']}: {k.upper()} %{round((1 - c['m'][k] / c['m_prev'][k]) * 100)} düştü")
    spend = sum(c["spend"] for c in cs)
    rev = sum(c["revenue"] for c in cs)
    conv = sum(c["conversions"] for c in cs)
    tot = {"harcama": round(spend, 2), "gelir": round(rev, 2), "roas": round(rev / spend, 2) if spend else 0, "cpa": round(spend / conv, 2) if conv else None,
           "ctr": _pct(sum(c["clicks"] for c in cs), sum(c["impressions"] for c in cs)), "donusum_orani": _pct(conv, sum(c["clicks"] for c in cs)), "kampanya": len(cs)}
    return {"summary": f"{len(cs)} kampanya (son 7 gün): ROAS {tot['roas']}, CPA {tot['cpa']}, CTR %{tot['ctr']}, dönüşüm oranı %{tot['donusum_orani']}."
                       + (f" Düşüşler: {'; '.join(drops[:4])}." if drops else " Belirgin performans düşüşü yok."), "metrics": tot, "items": cs, "drops": drops}


async def budget_recommend(ctx: Ctx) -> dict:
    base = await campaigns_analyze(ctx)
    recs = []
    for c in base["items"]:
        r = c["m"]["roas"]
        if r >= 3:
            recs.append({"campaign": c["name"], "id": c["id"], "action": "artır", "change_pct": 20, "why": f"ROAS {r}"})
        elif r < 1 and c["spend"] > 0:
            recs.append({"campaign": c["name"], "id": c["id"], "action": "azalt", "change_pct": -30, "why": f"ROAS {r} (zarar)"})
    note = await ctx.llm(f"Kampanya verisi: {[(c['name'], c['m']) for c in base['items']]}. Kural önerileri: {recs}. Kısa bir optimizasyon yorumu yap.", 3)
    live = "budget.change" in cx.live_ops(ctx.slug)
    s = f"{len(recs)} bütçe önerisi hazırlandı: " + "; ".join(f"{r['campaign']} %{r['change_pct']:+d} ({r['why']})" for r in recs) if recs else "Bütçe değişikliği gerektiren kampanya yok."
    s += "" if live or not recs else " Bu platformda bütçe değiştirme bağlayıcısı olmadığı için öneriyi reklam panelinden siz uygulamalısınız."
    return {"summary": s + (f" {note}" if note else ""), "metrics": base["metrics"], "items": recs}


# ---------- CRM / operations (inter-agent) ----------
async def _ecommerce_peers() -> list[str]:
    out = []
    for p in ECOMMERCE:
        if (await en.runnable(p, "orders.check"))[0]:
            out.append(p)
    return out


async def answer_order_question(ctx: Ctx) -> dict:
    peers = await _ecommerce_peers()
    if not peers:
        raise en.HubError("Sipariş bilgisi için bağlı bir e-ticaret ajanı yok")
    q = ctx.inp.get("order_ref") or ctx.inp.get("customer") or ""
    found, src = None, ""
    for i, p in enumerate(peers):
        await ctx.progress(15 + i * 15, f"{AGENTS[p]['name']}'ndan sipariş isteniyor")
        res = await ctx.request(p, "orders.lookup", {"query": q})
        if res.get("order"):
            found, src = res, p
            break
    status_line = found["summary"] if found else f"'{q}' için siparişe ulaşılamadı."
    draft = await ctx.llm(f"Müşteri mesajı: \"{ctx.inp.get('message', '')}\". Sipariş bilgisi: {status_line}. Müşteriye kibar, kısa bir yanıt taslağı yaz. "
                          "Kesin teslim tarihi, indirim veya iade sözü verme.", 3) or f"Merhaba, siparişinizi kontrol ettim: {status_line} Başka bir sorunuz olursa buradayım."
    source = ctx.inp.get("source_agent", "")
    approval = None
    if source and ctx.inp.get("recipient_id") and "messages.reply" in cx.live_ops(source):
        approval = await ctx.propose(source, "messages.reply", {"recipient_id": ctx.inp["recipient_id"], "text": draft}, f"{ctx.inp.get('customer', 'Müşteri')} için yanıt: {draft[:300]}")
    s = f"Müşteri sorusu yanıtlandı (taslak). {status_line}" + (" Gönderim Onay Merkezi'nde onay bekliyor." if approval else " Otomatik gönderim yok; taslağı siz gönderin.")
    return {"summary": s, "metrics": {"siparis_bulundu": bool(found)}, "items": [found.get("order")] if found else [], "draft": draft, "source": src}


async def customers_summary(ctx: Ctx) -> dict:
    since = utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    qs, pend = HubSQLiteRepository(get_auth_repository().runtime).customer_summary_counts(since)
    return {"summary": f"Bugün {qs} müşteri sorusu işlendi; {pend} yanıt gönderim onayı bekliyor.", "metrics": {"bugun_soru": qs, "onay_bekleyen_yanit": pend}, "items": []}


async def shipments_prepare(ctx: Ctx) -> dict:
    peers = await _ecommerce_peers()
    if not peers:
        raise en.HubError("Gönderi hazırlamak için bağlı bir e-ticaret ajanı yok")
    drafts = []
    for i, p in enumerate(peers):
        await ctx.progress(10 + i * 20, f"{AGENTS[p]['name']}'ndan yeni siparişler isteniyor")
        res = await ctx.request(p, "orders.check")
        for o in res.get("to_ship", []):
            drafts.append({"platform": p, "order": o["number"], "customer": o["customer"], "address": o["address"], "city": o["city"],
                           "parcels": 1, "desi_estimate": max(1, sum(int(i.get("qty", 1)) for i in o.get("items", []))), "carrier": ctx.cfg.get("carrier", "")})
    s = f"{len(drafts)} sipariş için kargo bilgisi hazırlandı." + (" Kargo firması API bağlayıcısı olmadığından gönderi açma/barkod alma canlı yapılamaz; bilgiler panelde hazır." if drafts else "")
    return {"summary": s, "metrics": {"hazirlanan": len(drafts)}, "items": drafts}


async def invoices_check(ctx: Ctx) -> dict:
    peers = await _ecommerce_peers()
    if not peers:
        raise en.HubError("Fatura kontrolü için bağlı bir e-ticaret ajanı yok")
    rows = []
    for p in peers:
        res = await ctx.request(p, "orders.check")
        rows += [{"platform": p, "order": o["number"], "customer": o["customer"], "total": o["total"], "status": o["status"]} for o in res.get("items", []) if o["status"] in ("paid", "shipped", "delivered")]
    return {"summary": f"Faturalandırılması gereken {len(rows)} sipariş bulundu. Entegratör bağlı olmadığı için kesilmiş fatura durumu doğrulanamadı.", "metrics": {"faturalanacak": len(rows)}, "items": rows[:50]}


async def payments_reconcile(ctx: Ctx) -> dict:
    d = await ctx.fetch("payments")
    ch = d["charges"]
    failed = [c for c in ch if c["status"] == "failed"]
    refunded = [c for c in ch if c["status"] == "refunded"]
    b = d["balance"]
    return {"summary": f"Kullanılabilir bakiye {b['available']:.2f} {b['currency']}, bekleyen {b['pending']:.2f}. Son {len(ch)} ödemede {len(failed)} başarısız, {len(refunded)} iade.",
            "metrics": {"bakiye": b["available"], "bekleyen": b["pending"], "basarisiz": len(failed), "iade": len(refunded)}, "items": ch[:30]}


# ---------- browser (cloud) with desktop handoff ----------
async def _to_desktop(ctx: Ctx, why: str) -> None:
    online = await en.desktop_online()
    HubSQLiteRepository(get_auth_repository().runtime).update_task(ctx.task["id"], {"environment": "desktop", "status": "queued", "progress": 10, "progress_note": "Windows ajanına devredildi"})
    await en.note_handoff(ctx.slug, "windows_pc", "handoff", f"Bulut → Windows ({online[0]['name']}): {why}", ctx.task["id"])
    await en.log("task.env_handoff", f"Görev bulut tarayıcıdan Windows ajanına devredildi: {why}", agent=ctx.slug, task_id=ctx.task["id"], level="warn")


async def site_inspect(ctx: Ctx):
    ctx.method = "browser"
    await ctx.progress(20, "Site bulut tarayıcıda açılıyor")
    try:
        d = await cx.browser_inspect(ctx.cfg["site_url"])
    except cx.NeedsUser as exc:
        if await en.desktop_online():
            await _to_desktop(ctx, str(exc))
            return None
        raise
    issues = [*(["Sayfa başlığı yok"] if not d["title"] else []), *(["Meta açıklaması yok"] if not d["description"] else []), *(["H1 başlığı yok"] if not d["h1"] else []),
              *([f"Yavaş açılış ({d['load_ms']} ms)"] if d["load_ms"] > 3000 else []), *([f"{len(d['broken'])} kırık bağlantı"] if d["broken"] else [])]
    return {"summary": f"{d['url']} açıldı (HTTP {d['http_status']}, {d['load_ms']} ms, motor: {d['engine']}). " + (f"Sorunlar: {'; '.join(issues)}." if issues else "Belirgin sorun yok."),
            "metrics": {"http": d["http_status"], "yukleme_ms": d["load_ms"], "baglanti": d["links_total"], "kirik": len(d["broken"])}, "items": [d]}


async def panel_read(ctx: Ctx):
    ctx.method = "browser"
    try:
        d = await cx.browser_read(ctx.cfg["panel_url"])
    except cx.NeedsUser as exc:
        if await en.desktop_online():
            await _to_desktop(ctx, str(exc))
            return None
        raise
    return await summarize_page(ctx, d)


async def summarize_page(ctx: Ctx, d: dict) -> dict:
    note = await ctx.llm(f"{ctx.platform['name']} panel sayfasının metni aşağıda. Önemli rakamları ve bekleyen işleri 3 cümlede özetle:\n{d.get('text', '')[:5000]}", 3)
    return {"summary": f"{d.get('title') or d.get('url')} okundu ({d.get('engine')}). " + (note or f"Sayfa metni {len(d.get('text', ''))} karakter; özet için yapay zekâ modeli bağlı değil."),
            "metrics": {"karakter": len(d.get("text", ""))}, "items": [{"url": d.get("url"), "title": d.get("title"), "excerpt": d.get("text", "")[:600]}]}


async def finalize_desktop(task: dict, payload: dict) -> dict:
    """Result transfer desktop → cloud: the Windows agent sends raw output, the cloud agent turns it into a report."""
    ctx = Ctx(task)
    await ctx.load()
    op = task["op"]
    if op in ("panel.read", "site.inspect"):
        return await summarize_page(ctx, {**payload, "engine": "windows-browser"})
    if op == "files.list":
        files = payload.get("files", [])
        return {"summary": f"{payload.get('path', '')} klasöründe {len(files)} öğe var.", "metrics": {"oge": len(files)}, "items": files[:100]}
    if op == "files.read":
        text = redact(payload.get("text", ""))[0]
        return {"summary": f"{payload.get('path', '')} okundu ({len(text)} karakter).", "metrics": {"karakter": len(text)}, "items": [{"excerpt": text[:1500]}]}
    return {"summary": payload.get("message") or "Windows ajanı işlemi tamamladı.", "metrics": {}, "items": []}


HANDLERS = {
    "orders.check": orders_check, "orders.lookup": orders_lookup, "products.read": products_read, "customers.read": customers_read,
    "order.cancel": write_op, "order.refund": write_op, "messages.reply": write_op,
    "content.analyze": content_analyze, "comments.review": comments_review, "inbox.check": inbox_check, "content.draft": content_draft,
    "campaigns.analyze": campaigns_analyze, "budget.recommend": budget_recommend,
    "customer.answer_order_question": answer_order_question, "customers.summary": customers_summary,
    "shipments.prepare": shipments_prepare, "invoices.check": invoices_check, "payments.reconcile": payments_reconcile,
    "site.inspect": site_inspect, "panel.read": panel_read,
}


async def execute(ctx: Ctx):
    fn = HANDLERS.get(ctx.op)
    if not fn:
        raise en.HubError(f"'{ctx.op}' için çalıştırıcı yok")
    d = op_def(ctx.slug, ctx.op)
    if d and d.approval and not ctx.task.get("approved"):
        raise en.HubError("Bu işlem kullanıcı onayı olmadan çalıştırılamaz")
    return await fn(ctx)
