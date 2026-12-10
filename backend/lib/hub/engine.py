"""Hub engine: Agent Registry/Manager, Connection Manager, Credential Vault, Permission Manager, Task Queue + background
worker, Task Scheduler, environment router (cloud ↔ Windows desktop), Activity Logger / Error Handler, Agent Memory, Health.

Rules
- An agent whose platform is not connected stays on standby: enqueue() refuses (owner decision, no sample data).
- An op runs only if real code exists for it (connectors.live_ops / handler needs); otherwise it is refused, never faked.
- Approval-gated ops wait in `awaiting_approval` until an admin approves them in the Onay Merkezi panel.
- Central de-duplication: `active_key` (unique while queued/running/awaiting) — the same task can never run twice.
- Agents are isolated: every task runs in its own try/except + timeout; one failing agent never blocks the others.
"""

import asyncio
import hashlib
import json
import logging
import time
from datetime import timedelta
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from lib.audit import record
from lib.db import db
from lib.hub import connectors as cx
from lib.hub import netguard as ng
from lib.hub.catalog import AGENTS, BY_SLUG, DESKTOP_ONLY, URL_FIELDS, admin_only, default_instructions, op_def
from lib.secrets_box import decrypt, encrypt, mask
from models.core import utcnow
from models.hub import ActivityEntry, AgentSchedule, AgentStats, Approval, HandoffEntry, HubTask

logger = logging.getLogger(__name__)
ACTIVE = ["queued", "running", "awaiting_approval"]
CONCURRENCY = 4
TASK_TIMEOUT = 150
APPROVAL_TTL = timedelta(hours=24)
_state = {"heartbeat": None, "started": False}


class HubError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


# ---------- activity logger / error handler ----------
async def log(event: str, message: str, *, agent: str = "", platform: str = "", task_id: str | None = None, level: str = "info", sensitive: bool = False) -> None:
    """sensitive=True → message may contain customer/PC data; operators only see a placeholder."""
    entry = {**ActivityEntry(agent_slug=agent, platform_slug=platform or agent, task_id=task_id, level=level, event=event, message=message[:600]).model_dump(), "sensitive": sensitive}
    await db.hub_activity.insert_one(dict(entry))
    if level == "error":
        await db.hub_errors.insert_one(dict(entry))


# ---------- credential vault ----------
def seal(values: dict[str, str]) -> str:
    return encrypt(json.dumps(values))


def unseal(token: str | None) -> dict[str, str]:
    raw = decrypt(token) if token else None
    return json.loads(raw) if raw else {}


# ---------- connection manager ----------
async def get_conn(slug: str) -> dict:
    return await db.hub_connections.find_one({"platform_slug": slug}, {"_id": 0}) or {"platform_slug": slug, "status": "test_mode", "config": {}, "secret_masks": {}}


async def desktop_online() -> list[dict]:
    from routers.agents import online_cutoff
    return await db.agents.find({"hub_last_poll_at": {"$gte": online_cutoff()}, "revoked": {"$ne": True}}, {"_id": 0, "token_hash": 0}).to_list(20)


async def conn_state(slug: str) -> tuple[str, str]:
    """(status, note). status: test_mode = not connected (UI: 'Bağlı değil'), configured, connected, error, needs_user."""
    p = BY_SLUG[slug]
    if p["live_support"] == "internal":
        return "connected", "Dahili ajan — platform bağlantısı gerekmez"
    if slug in DESKTOP_ONLY:
        online = await desktop_online()
        return ("connected", f"{len(online)} Windows ajanı çevrimiçi: " + ", ".join(a["name"] for a in online)) if online else ("test_mode", "Windows ajanı çevrimiçi değil")
    c = await get_conn(slug)
    return c.get("status", "test_mode"), c.get("last_error") or c.get("status_note", "")


async def save_connection(slug: str, values: dict[str, str], clear: list[str], browser_allowed: bool | None, actor: str) -> None:
    p = BY_SLUG[slug]
    fields = {f.key: f for f in p["fields"]}
    c = await get_conn(slug)
    cfg, sec, masks = dict(c.get("config", {})), unseal(c.get("creds_enc")), dict(c.get("secret_masks", {}))
    for k in clear:
        cfg.pop(k, None), sec.pop(k, None), masks.pop(k, None)
    for k, v in values.items():
        if k not in fields:
            raise HubError(f"Bilinmeyen alan: {k}")
        v = v.strip()
        if k in URL_FIELDS and v:
            try:
                await ng.resolve_public(v)
            except ng.BlockedURL as exc:
                raise HubError(f"{fields[k].label}: {exc}") from exc
        if fields[k].secret:
            if v:
                sec[k], masks[k] = v, mask(v)
        else:
            cfg[k] = v[:300]
    upd = {"platform_slug": slug, "config": cfg, "creds_enc": seal(sec) if sec else None, "secret_masks": masks, "updated_at": utcnow(),
           "status": "configured" if (cfg or sec) else "test_mode", "last_error": "", "status_note": "Bilgiler kaydedildi; bağlantıyı test edin"}
    if browser_allowed is not None:
        upd["browser_allowed"] = browser_allowed
    await db.hub_connections.update_one({"platform_slug": slug}, {"$set": upd, "$setOnInsert": {"created_at": utcnow()}}, upsert=True)
    await record(actor=actor, event="hub.connection_saved", entity_type="hub_connection", entity_id=slug,
                 summary=f"{p['name']} bağlantı bilgileri kaydedildi", details={"fields": sorted([*cfg.keys(), *[f"{k} (gizli)" for k in sec]]), "cleared": clear})
    await log("connection.saved", f"{p['name']} bağlantı bilgileri güncellendi (gizli değerler şifreli kasada)", platform=slug)


async def test_connection(slug: str, actor: str) -> tuple[bool, str, str, list[str], str]:
    p = BY_SLUG[slug]
    c = await get_conn(slug)
    cfg, sec = c.get("config", {}), unseal(c.get("creds_enc"))
    fn = cx.TESTS.get(slug)
    status, method, scopes = "error", "api", []
    if slug in DESKTOP_ONLY or p["live_support"] == "internal":
        status, msg = await conn_state(slug)
        return status == "connected", status, msg, [], "desktop" if slug in DESKTOP_ONLY else "internal"
    if not fn:
        msg = f"{p['name']} için canlı bağlayıcı henüz yazılmadı; bilgiler saklandı ama ajan beklemede kalır."
        status = "configured" if (cfg or sec) else "test_mode"
    elif not (cfg or sec):
        msg, status = "Önce bağlantı bilgilerini girin", "test_mode"
    else:
        try:
            msg, scopes = await fn(cfg, sec)
            status = "connected"
            method = "rest" if slug in ("custom_site", "rest_api") else "api"
        except cx.NeedsUser as exc:
            msg, status = str(exc), "needs_user"
        except cx.ConnectorError as exc:
            msg = str(exc)
        except Exception as exc:  # unexpected payload shapes must not leak secrets
            msg = cx.scrub(f"Beklenmeyen hata: {type(exc).__name__}: {str(exc)[:160]}", *sec.values())
    await db.hub_connections.update_one({"platform_slug": slug}, {"$set": {"platform_slug": slug, "status": status, "last_error": "" if status == "connected" else msg,
                                                                        "status_note": msg, "granted_scopes": scopes, "last_tested_at": utcnow(), "method": method}}, upsert=True)
    await log("connection.tested", f"{p['name']} bağlantı testi: {msg}", platform=slug, level="info" if status == "connected" else "warn" if status in ("configured", "test_mode") else "error")
    await record(actor=actor, event="hub.connection_tested", entity_type="hub_connection", entity_id=slug, summary=f"{p['name']} bağlantı testi: {status}")
    return status == "connected", status, msg, scopes, method


async def disconnect(slug: str, actor: str) -> None:
    await db.hub_connections.delete_one({"platform_slug": slug})
    await db.hub_tasks.update_many({"agent_slug": slug, "status": {"$in": ["queued", "awaiting_approval"]}},
                                   {"$set": {"status": "cancelled", "error": "Bağlantı kesildi", "finished_at": utcnow()}, "$unset": {"active_key": ""}})
    await db.hub_approvals.update_many({"agent_slug": slug, "status": "pending"}, {"$set": {"status": "rejected", "note": "Bağlantı kesildi", "decided_at": utcnow()}})
    await record(actor=actor, event="hub.connection_removed", entity_type="hub_connection", entity_id=slug, summary=f"{BY_SLUG[slug]['name']} bağlantısı kesildi, kimlik bilgileri silindi")
    await log("connection.removed", "Bağlantı kesildi; şifreli kimlik bilgileri silindi, bekleyen görevler iptal edildi", platform=slug, level="warn")


# ---------- agent registry / manager ----------
def _default_permissions(slug: str) -> dict[str, bool]:
    return {o.key: True for o in AGENTS[slug]["ops"]}


async def ensure_agents() -> None:
    for slug, a in AGENTS.items():
        await db.hub_agents.update_one({"slug": slug}, {"$setOnInsert": {
            "slug": slug, "enabled": True, "state": "idle", "instructions": default_instructions(slug), "permissions": _default_permissions(slug),
            "schedule": AgentSchedule().model_dump(), "stats": AgentStats().model_dump(), "created_at": utcnow()}}, upsert=True)


async def get_agent(slug: str) -> dict:
    if slug not in AGENTS:
        raise HubError("Böyle bir uzman ajan yok", 404)
    doc = await db.hub_agents.find_one({"slug": slug}, {"_id": 0})
    if not doc:
        await ensure_agents()
        doc = await db.hub_agents.find_one({"slug": slug}, {"_id": 0})
    return doc


# op → what it needs to really run (checked at enqueue time, with an honest reason when missing)
NEEDS = {"inbox.check": "webhook", "content.draft": "llm", "customer.answer_order_question": "peers", "customers.summary": "internal",
         "shipments.prepare": "peers", "invoices.check": "peers", "site.inspect": "site_url", "panel.read": "panel_url",
         "files.list": "desktop", "files.read": "desktop", "browser.open": "desktop", "app.open": "desktop"}


async def runnable(slug: str, op: str) -> tuple[bool, str]:
    """Permission Manager + readiness: may `op` run on agent `slug` right now, and if not, why."""
    d = op_def(slug, op)
    if not d:
        return False, "Bu ajan bu işlemi tanımıyor"
    agent = await get_agent(slug)
    if not agent.get("enabled", True):
        return False, "Ajan devre dışı"
    if not agent.get("permissions", {}).get(op, False):
        return False, f"Ajanın '{d.name}' izni kapalı"
    status, note = await conn_state(slug)
    if status != "connected":
        return False, f"Ajan beklemede: {BY_SLUG[slug]['name']} bağlı değil" + (f" ({note})" if note else "")
    need = NEEDS.get(op)
    cfg = (await get_conn(slug)).get("config", {})
    if need == "site_url" and not cfg.get("site_url"):
        return False, "Site adresi girilmemiş"
    if need == "panel_url" and not cfg.get("panel_url"):
        return False, "Panel adresi girilmemiş (Bağlantı Ayarları)"
    if need is None and op not in cx.live_ops(slug):
        return False, f"{BY_SLUG[slug]['name']} için '{d.name}' canlı bağlayıcısı henüz yazılmadı"
    if d.kind == "write" and op not in cx.live_ops(slug):
        return False, f"'{d.name}' bu platformda canlı uygulanamıyor (bağlayıcı yok)"
    return True, ""


def environment_for(slug: str, op: str, desktop_up: bool) -> str:
    """Environment router: API first (cloud). Desktop for PC ops; panel reading prefers the user's open sessions on the PC."""
    if slug in DESKTOP_ONLY:
        return "desktop"
    if op == "panel.read" and desktop_up:
        return "desktop"
    return "cloud"


def _active_key(slug: str, op: str, inp: dict) -> str:
    return hashlib.sha1(f"{slug}|{op}|{json.dumps(inp, sort_keys=True, default=str)}".encode()).hexdigest()


async def validate_input(op: str, inp: dict) -> None:
    """Server-side input checks before anything reaches a connector or the Windows agent."""
    if len(json.dumps(inp, default=str)) > 8000:
        raise HubError("Görev girdisi çok büyük")
    if op == "browser.open":
        url = str(inp.get("url", ""))
        try:
            await ng.resolve_public(url)
        except ng.BlockedURL as exc:
            raise HubError(f"Bu adres açılamaz: {exc}") from exc
    if op in ("files.list", "files.read", "app.open"):
        v = str(inp.get("app" if op == "app.open" else "path", ""))
        if (op != "files.list" and not v) or len(v) > 500 or "\x00" in v:
            raise HubError("Geçersiz yol / uygulama adı")


async def enqueue(slug: str, op: str, inp: dict | None = None, *, origin: str = "user", actor: str = "", parent_id: str | None = None,
                  run_id: str | None = None, preview: str = "", role: str = "system") -> tuple[HubTask, bool]:
    """Returns (task, deduplicated). Raises HubError with the honest reason when the task cannot run.
    role: 'admin' | 'operator' for user-initiated tasks; 'system' for webhook/schedule/handoff (already gated upstream)."""
    inp = inp or {}
    d = op_def(slug, op)
    if d and role == "operator" and admin_only(d):
        raise HubError("Bu işlem müşteri / dosya verisi içerdiği veya yazma işlemi olduğu için yalnızca yönetici tarafından başlatılabilir", 403)
    ok, reason = await runnable(slug, op)
    if not ok:
        raise HubError(reason, 409)
    await validate_input(op, inp)
    env = environment_for(slug, op, bool(await desktop_online()))
    task = HubTask(agent_slug=slug, op=op, op_name=d.name, input=inp, origin=origin, created_by=actor, parent_id=parent_id, run_id=run_id,
                   requires_approval=d.approval, status="awaiting_approval" if d.approval else "queued", data_mode="internal" if BY_SLUG[slug]["live_support"] == "internal" else "live")
    task.environment = env
    doc = {**task.model_dump(), "active_key": _active_key(slug, op, inp)}
    try:
        await db.hub_tasks.insert_one(doc)
    except DuplicateKeyError:
        existing = await db.hub_tasks.find_one({"active_key": doc["active_key"]}, {"_id": 0})
        await log("task.deduplicated", f"Aynı görev zaten {existing['status']} durumunda; ikinci kez çalıştırılmadı", agent=slug, task_id=existing["id"], level="warn")
        return HubTask(**existing), True
    if d.approval:
        ap = Approval(task_id=task.id, agent_slug=slug, op=op, title=f"{AGENTS[slug]['name']}: {d.name}", summary=preview or json.dumps(inp, ensure_ascii=False)[:400],
                      risk=d.risk, payload=inp, data_mode=task.data_mode, expires_at=utcnow() + APPROVAL_TTL)
        await db.hub_approvals.insert_one(ap.model_dump())
        await db.hub_tasks.update_one({"id": task.id}, {"$set": {"approval_id": ap.id}})
        task.approval_id = ap.id
        await log("approval.requested", f"Onay bekliyor: {d.name} — {ap.summary[:160]}", agent=slug, task_id=task.id, level="warn", sensitive=True)
    else:
        await log("task.queued", f"Görev kuyruğa alındı: {d.name} ({'Windows ajanı' if env == 'desktop' else 'bulut'})", agent=slug, task_id=task.id)
    return task, False


async def decide(approval_id: str, decision: str, note: str, actor: str) -> Approval:
    ap = await db.hub_approvals.find_one_and_update({"id": approval_id, "status": "pending", "expires_at": {"$gt": utcnow()}},
                                                    {"$set": {"status": decision, "decided_by": actor, "decided_at": utcnow(), "note": note}}, return_document=ReturnDocument.AFTER)
    if not ap:
        cur = await db.hub_approvals.find_one({"id": approval_id}, {"_id": 0})
        if not cur:
            raise HubError("Onay kaydı bulunamadı", 404)
        raise HubError("Bu onay zaten sonuçlandı veya süresi doldu", 409)
    if decision == "approved":
        await db.hub_tasks.update_one({"id": ap["task_id"], "status": "awaiting_approval"}, {"$set": {"status": "queued", "approved": True}})
    else:
        await db.hub_tasks.update_one({"id": ap["task_id"]}, {"$set": {"status": "rejected", "error": note or "Kullanıcı reddetti", "finished_at": utcnow()}, "$unset": {"active_key": ""}})
    await record(actor=actor, event=f"hub.approval_{decision}", entity_type="hub_approval", entity_id=approval_id, summary=f"{ap['title']} → {decision}", details={"risk": ap["risk"]})
    await log(f"approval.{decision}", f"{ap['title']}: {'onaylandı' if decision == 'approved' else 'reddedildi'} ({actor})", agent=ap["agent_slug"], task_id=ap["task_id"],
              level="info" if decision == "approved" else "warn")
    return Approval(**{k: v for k, v in ap.items() if k != "_id"})


async def expire_approvals() -> None:
    async for ap in db.hub_approvals.find({"status": "pending", "expires_at": {"$lte": utcnow()}}, {"_id": 0}):
        await db.hub_approvals.update_one({"id": ap["id"]}, {"$set": {"status": "expired"}})
        await db.hub_tasks.update_one({"id": ap["task_id"]}, {"$set": {"status": "cancelled", "error": "Onay süresi doldu", "finished_at": utcnow()}, "$unset": {"active_key": ""}})


# ---------- agent memory ----------
async def remember(slug: str, content: str, kind: str = "result", task_id: str | None = None) -> None:
    from models.hub import AgentMemoryEntry
    await db.hub_agent_memory.insert_one(AgentMemoryEntry(agent_slug=slug, kind=kind, content=content[:800], task_id=task_id).model_dump())


async def recent_memory(slug: str, n: int = 8) -> list[str]:
    return [m["content"] for m in await db.hub_agent_memory.find({"agent_slug": slug}, {"_id": 0, "content": 1}).sort("created_at", -1).to_list(n)]


# ---------- handoffs ----------
async def note_handoff(frm: str, to: str, kind: str, summary: str, task_id: str | None, child: str | None = None) -> None:
    await db.hub_messages.insert_one(HandoffEntry(from_agent=frm, to_agent=to, kind=kind, task_id=task_id, child_task_id=child, summary=summary[:400]).model_dump())


# ---------- execution ----------
async def _progress(task_id: str, pct: int, note: str) -> None:
    await db.hub_tasks.update_one({"id": task_id}, {"$set": {"progress": max(0, min(100, pct)), "progress_note": note[:200]}})


async def finish(task: dict, *, result: dict | None = None, error: str = "", status: str | None = None, method: str = "") -> None:
    now = utcnow()
    started = task.get("started_at") or now
    started = started.replace(tzinfo=now.tzinfo) if started.tzinfo is None else started
    ms = int((now - started).total_seconds() * 1000)
    final = status or ("failed" if error else "succeeded")
    await db.hub_tasks.update_one({"id": task["id"]}, {"$set": {"status": final, "result": result, "error": error[:600], "finished_at": now, "duration_ms": ms,
                                                               "progress": 100 if final == "succeeded" else task.get("progress", 0), "method": method or task.get("method", "")},
                                                      "$unset": {"active_key": ""}})
    slug = task["agent_slug"]
    agent = await get_agent(slug)
    st = agent.get("stats", {})
    total, ok_n = st.get("tasks_total", 0) + 1, st.get("succeeded", 0) + (final == "succeeded")
    avg = int(((st.get("avg_ms", 0) * (total - 1)) + ms) / total)
    state = "error" if final == "failed" else "idle"
    if agent.get("state") == "stopped":
        state = "stopped"
    await db.hub_agents.update_one({"slug": slug}, {"$set": {"stats": {"tasks_total": total, "succeeded": ok_n, "failed": st.get("failed", 0) + (final == "failed"), "avg_ms": avg,
                                                                      "last_run_at": now, "last_error": error[:300] if error else st.get("last_error", "")}, "state": state}})
    if final == "succeeded" and result:
        await remember(slug, result.get("summary", ""), task_id=task["id"])
        d = op_def(slug, task["op"])
        await log("task.succeeded", f"{task.get('op_name', task['op'])}: {result.get('summary', '')[:300]}", agent=slug, task_id=task["id"], sensitive=bool(d and admin_only(d)))
    elif final == "failed":
        await log("task.failed", f"{task.get('op_name', task['op'])} başarısız: {error[:300]}", agent=slug, task_id=task["id"], level="error")


async def run_task(task: dict) -> None:
    from lib.hub.handlers import Ctx, execute
    slug = task["agent_slug"]
    await db.hub_agents.update_one({"slug": slug, "state": {"$ne": "stopped"}}, {"$set": {"state": "running"}})
    ctx = Ctx(task)
    try:
        await ctx.load()
        result = await asyncio.wait_for(execute(ctx), timeout=TASK_TIMEOUT)
        if result is None:  # handed to another environment (desktop) — not finished here
            return
        await finish(task, result=result, method=ctx.method)
    except cx.NeedsUser as exc:
        await db.hub_connections.update_one({"platform_slug": slug}, {"$set": {"status_note": str(exc)}})
        await log("task.needs_user", str(exc), agent=slug, task_id=task["id"], level="warn")
        await finish(task, error=f"Kullanıcı yardımı gerekiyor: {exc}", method=ctx.method)
    except asyncio.TimeoutError:
        await finish(task, error=f"Zaman aşımı ({TASK_TIMEOUT} sn)", method=ctx.method)
    except (cx.ConnectorError, HubError) as exc:
        await finish(task, error=str(exc), method=ctx.method)
    except Exception as exc:  # isolated: one agent failing never stops the worker or other agents
        logger.exception("hub task %s failed", task["id"])
        await finish(task, error=cx.scrub(f"Beklenmeyen hata: {type(exc).__name__}: {str(exc)[:200]}", *ctx.sec.values()), method=ctx.method)


async def _claim() -> dict | None:
    stopped = [a["slug"] for a in await db.hub_agents.find({"$or": [{"state": "stopped"}, {"enabled": False}]}, {"slug": 1}).to_list(100)]
    return await db.hub_tasks.find_one_and_update(
        {"status": "queued", "environment": "cloud", "agent_slug": {"$nin": stopped}},
        {"$set": {"status": "running", "started_at": utcnow(), "progress": 5, "progress_note": "Başladı"}, "$inc": {"attempts": 1}},
        sort=[("created_at", 1)], projection={"_id": 0}, return_document=ReturnDocument.AFTER)


async def schedule_tick() -> None:
    now = utcnow()
    for a in await db.hub_agents.find({"schedule.enabled": True, "enabled": True, "state": {"$ne": "stopped"},
                                       "$or": [{"schedule.next_run_at": None}, {"schedule.next_run_at": {"$lte": now}}]}, {"_id": 0}).to_list(100):
        nxt = now + timedelta(minutes=a["schedule"].get("every_minutes", 60))
        claimed = await db.hub_agents.update_one({"slug": a["slug"], "schedule.next_run_at": a["schedule"].get("next_run_at")}, {"$set": {"schedule.next_run_at": nxt}})
        if not claimed.modified_count:
            continue
        for op in a["schedule"].get("ops", []):
            d = op_def(a["slug"], op)
            if not d or d.approval:
                continue
            try:
                await enqueue(a["slug"], op, {}, origin="schedule", actor="zamanlayıcı")
            except HubError as exc:
                await log("schedule.skipped", f"Zamanlanmış görev atlandı ({d.name}): {exc}", agent=a["slug"], level="warn")


async def recover() -> None:
    """After a restart, cloud tasks left 'running' are retried once more (max 3 attempts) instead of hanging."""
    async for t in db.hub_tasks.find({"status": "running", "environment": "cloud"}, {"_id": 0}):
        if t.get("attempts", 0) >= 3:
            await finish(t, error="Sunucu yeniden başladı; 3 denemede tamamlanamadı")
        else:
            await db.hub_tasks.update_one({"id": t["id"]}, {"$set": {"status": "queued", "progress_note": "Yeniden kuyruğa alındı (sunucu yeniden başladı)"}})
    await db.hub_agents.update_many({"state": "running"}, {"$set": {"state": "idle"}})


async def worker_loop() -> None:
    """Background worker: claims cloud tasks (≤4 in parallel), runs the scheduler every 30 s, expires stale approvals."""
    _state["started"] = True
    await ensure_agents()
    await recover()
    sem = asyncio.Semaphore(CONCURRENCY)
    last_sched = 0.0
    running: set[asyncio.Task] = set()

    async def guarded(t: dict) -> None:
        async with sem:
            await run_task(t)

    while True:
        try:
            _state["heartbeat"] = utcnow()
            if time.monotonic() - last_sched > 30:
                last_sched = time.monotonic()
                await schedule_tick()
                await expire_approvals()
            while len(running) < CONCURRENCY:
                t = await _claim()
                if not t:
                    break
                job = asyncio.create_task(guarded(t))
                running.add(job)
                job.add_done_callback(running.discard)
        except Exception:
            logger.exception("hub worker loop")
        await asyncio.sleep(1.0)


def worker_heartbeat():
    return _state["heartbeat"]


async def wait_for(task_ids: list[str], seconds: int) -> list[dict]:
    deadline = time.monotonic() + seconds
    while True:
        docs = await db.hub_tasks.find({"id": {"$in": task_ids}}, {"_id": 0, "active_key": 0}).to_list(50)
        # children spawned by these tasks (handoffs) are part of the same job
        kids = await db.hub_tasks.find({"parent_id": {"$in": task_ids}}, {"_id": 0, "active_key": 0}).to_list(50)
        pending = [d for d in [*docs, *kids] if d["status"] in ("queued", "running")]
        if not pending or time.monotonic() > deadline:
            return [*docs, *[k for k in kids if k["id"] not in task_ids]]
        await asyncio.sleep(0.8)


def public_task(doc: dict) -> HubTask:
    return HubTask(**{k: v for k, v in doc.items() if k in HubTask.model_fields})

