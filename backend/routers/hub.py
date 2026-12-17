"""Uygulama Merkezi + Uzman Ajan Yönetim Merkezi API.

router         (session): platforms, connections, OAuth start, agents, tasks, approvals, logs, health, JARVIS orchestration
public_router  (no session): webhook listener (token/HMAC verified) and OAuth callback
desktop_router (X-Agent-Token): Windows agent claims desktop tasks, reports progress and results
"""

import base64
import hashlib
import hmac
import json
import logging
import secrets
from datetime import timedelta

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from fastapi.responses import PlainTextResponse, RedirectResponse

from lib.audit import record
from lib.agent_limiter import enforce_agent_limit
from lib.auth_store import get_auth_repository
from lib.capabilities import capability
from lib.auth_store import get_auth_repository
from lib.hub_sqlite import HubSQLiteRepository
from lib.agents_sqlite import AgentsSQLiteRepository
from lib.hub_sqlite import HubSQLiteRepository
from lib.hub import connectors as cx
from lib.hub import engine as en
from lib.hub import netguard as ng
from lib.hub import webhook_guard as wg
from lib.hub.catalog import AGENTS, BY_SLUG, CATEGORY_NAME, PLATFORMS, WEBHOOK_SECRET_KEYS, admin_only, op_def
from lib.hub.orchestrator import orchestrate
from lib.redact import redact
from lib.secrets_box import decrypt, encrypt
from lib.security import origin_allowed, require_admin, require_user
from models.core import utcnow
from models.hub import (ActivityEntry, AgentControl, AgentMemoryEntry, AgentUpdate, AgentView, Approval, ApprovalDecision, ConnectionTestResult, ConnectionUpdate,
                        HandoffEntry, HubHealth, HubSecurityCheck, HubRun, HubTask, HubTaskCreate, MethodState, OAuthStart, OrchestrateReply, OrchestrateRequest, PlatformCard,
                        PlatformDetail, WebhookEvent, WebhookSecretState)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/hub", tags=["hub"])
public_router = APIRouter(prefix="/hub", tags=["hub-public"])
desktop_router = APIRouter(prefix="/hub/desktop", tags=["hub-desktop"])


def _p(slug: str) -> dict:
    if slug not in BY_SLUG:
        raise HTTPException(status_code=404, detail="Platform bulunamadı")
    return BY_SLUG[slug]


def _http(exc: en.HubError) -> HTTPException:
    return HTTPException(status_code=exc.status, detail=str(exc))


async def _card(p: dict) -> PlatformCard:
    status, note = await en.conn_state(p["slug"])
    c = await en.get_conn(p["slug"])
    hub_repository = HubSQLiteRepository(get_auth_repository().runtime)
    agent = hub_repository.get_hub_agent(p["slug"]) if p.get("agent") else None
    state = None
    if agent:
        state = "disabled" if not agent.get("enabled", True) else agent.get("state", "idle")
    return PlatformCard(slug=p["slug"], name=p["name"], category=p["category"], icon=p["icon"], color=p["color"], methods=p["methods"], auth=p["auth"],
                        live_support=p["live_support"], live_note=p["live_note"], platform_limits=p["limits"], docs_url=p.get("docs", ""),
                        agent_slug=p["slug"] if p.get("agent") else None, agent_state=state, agent_enabled=bool(agent and agent.get("enabled", True)),
                        status=status, status_note=note, last_tested_at=c.get("last_tested_at"))


def _ops(slug: str) -> list:
    live = cx.live_ops(slug)
    return [o.model_copy(update={"live": o.key in live or en.NEEDS.get(o.key) not in (None, "desktop"), "admin_only": admin_only(o)}) for o in AGENTS[slug]["ops"]] if slug in AGENTS else []


# ---------- least-privilege views for operators ----------
HIDDEN = "Ayrıntı yalnızca yöneticiye açık"


def _is_admin(user: dict) -> bool:
    return user.get("role") == "admin"


def _task_for(user: dict, doc: dict) -> HubTask:
    t = en.public_task(doc)
    if _is_admin(user):
        return t
    d = op_def(t.agent_slug, t.op)
    if t.created_by != user["username"]:
        t.input = {}
    if t.result:
        t.result = {"summary": HIDDEN if d and admin_only(d) else t.result.get("summary", ""), "metrics": t.result.get("metrics", {})}
    return t


def _approval_for(user: dict, a: dict) -> Approval:
    ap = Approval(**a)
    if not _is_admin(user):
        ap.summary, ap.payload = HIDDEN, {}
    return ap


def _activity_for(user: dict, rows: list[dict]) -> list[ActivityEntry]:
    out = []
    for a in rows:
        e = ActivityEntry(**{k: v for k, v in a.items() if k in ActivityEntry.model_fields})
        if a.get("sensitive") and not _is_admin(user):
            e.message = HIDDEN
        out.append(e)
    return out


async def _detail(p: dict, request: Request, admin: bool = True) -> PlatformDetail:
    card = await _card(p)
    c = await en.get_conn(p["slug"])
    cfg = c.get("config", {})
    sec = en.unseal(c.get("creds_enc"))
    desktop = await en.desktop_online()
    browser = await cx.browser_ready()
    token = decrypt(c.get("webhook_token_enc")) if c.get("webhook_token_enc") else ""
    origin = f"{request.headers.get('x-forwarded-proto', request.url.scheme)}://{request.headers.get('x-forwarded-host') or request.headers.get('host', '')}"
    states = []
    for m in p["methods"]:
        if m in ("api", "rest"):
            states.append(MethodState(method=m, available=p["slug"] in cx.TESTS and card.status == "connected", note="canlı bağlayıcı" if p["slug"] in cx.TESTS else "bağlayıcı yazılmadı"))
        elif m == "oauth":
            states.append(MethodState(method=m, available=bool(cfg.get("client_id") and sec.get("client_secret")), note="Client ID + Secret gerekli" if not cfg.get("client_id") else "hazır"))
        elif m == "webhook":
            states.append(MethodState(method=m, available=bool(token), note="adres oluşturuldu" if token else "adres oluşturulmadı"))
        elif m == "browser":
            states.append(MethodState(method=m, available=browser or bool(desktop), note=("bulut tarayıcı hazır" if browser else "bulut tarayıcı yok") + (" · Windows ajanı çevrimiçi" if desktop else "")))
        elif m == "desktop":
            states.append(MethodState(method=m, available=bool(desktop), note=f"{len(desktop)} Windows ajanı çevrimiçi" if desktop else "Windows ajanı çevrimiçi değil"))
        else:
            states.append(MethodState(method=m, available=True, note="dahili"))
    # operators never see connection values, secret masks or the secret webhook URL
    return PlatformDetail(**card.model_dump(), fields=p["fields"], config=cfg if admin else {}, secret_masks=c.get("secret_masks", {}) if admin else {},
                          granted_scopes=c.get("granted_scopes", []),
                          oauth_ready=bool(p.get("oauth") and cfg.get("client_id") and sec.get("client_secret")), oauth_connected=bool(c.get("oauth_connected")),
                          webhook_url=f"{origin}/api/hub/webhooks/{p['slug']}/{token}" if token and admin else "", browser_allowed=bool(c.get("browser_allowed")),
                          method_states=states, ops=_ops(p["slug"]))


# ---------- platforms & connections ----------
@router.get("/platforms", response_model=list[PlatformCard])
async def platforms() -> list[PlatformCard]:
    return [await _card(p) for p in PLATFORMS]


@router.get("/categories")
async def categories() -> list[dict]:
    return [{"id": k, "name": v} for k, v in CATEGORY_NAME.items()]


@router.get("/platforms/{slug}", response_model=PlatformDetail)
async def platform(slug: str, request: Request, user: dict = Depends(require_user)) -> PlatformDetail:
    return await _detail(_p(slug), request, _is_admin(user))


@router.put("/platforms/{slug}/connection", response_model=PlatformDetail)
async def save_connection(slug: str, body: ConnectionUpdate, request: Request, admin: dict = Depends(require_admin)) -> PlatformDetail:
    p = _p(slug)
    if p["live_support"] == "internal" or not p["fields"]:
        raise HTTPException(status_code=400, detail="Bu platformun bağlantı bilgisi yok")
    try:
        await en.save_connection(slug, body.values, body.clear, body.browser_allowed, admin["username"])
    except en.HubError as exc:
        raise _http(exc)
    return await _detail(p, request)


@router.post("/platforms/{slug}/test", response_model=ConnectionTestResult)
async def test_connection(slug: str, admin: dict = Depends(require_admin)) -> ConnectionTestResult:
    _p(slug)
    ok, status, msg, scopes, method = await en.test_connection(slug, admin["username"])
    return ConnectionTestResult(ok=ok, status=status, message=msg, method=method, granted_scopes=scopes)


@router.delete("/platforms/{slug}/connection", status_code=204)
async def disconnect(slug: str, admin: dict = Depends(require_admin)) -> None:
    _p(slug)
    await en.disconnect(slug, admin["username"])


@router.post("/platforms/{slug}/webhook", response_model=PlatformDetail)
async def make_webhook(slug: str, request: Request, admin: dict = Depends(require_admin)) -> PlatformDetail:
    p = _p(slug)
    if "webhook" not in p["methods"]:
        raise HTTPException(status_code=400, detail="Bu platform webhook desteklemiyor")
    hub_repository = HubSQLiteRepository(get_auth_repository().runtime)
    connection = hub_repository.get_connection(slug) or {}
    connection.update({"platform_slug": slug, "webhook_token_enc": encrypt(secrets.token_urlsafe(24)), "status": "test_mode", "config": {}, "secret_masks": {}})
    hub_repository.upsert_connection(slug, connection)
    await record(actor=admin["username"], event="hub.webhook_created", entity_type="hub_connection", entity_id=slug, summary=f"{p['name']} webhook adresi (yeniden) oluşturuldu")
    return await _detail(p, request)


@router.post("/platforms/{slug}/oauth/start", response_model=OAuthStart)
async def oauth_start(slug: str, request: Request, admin: dict = Depends(require_admin)) -> OAuthStart:
    p = _p(slug)
    c = await en.get_conn(slug)
    sec = en.unseal(c.get("creds_enc"))
    if not p.get("oauth"):
        raise HTTPException(status_code=400, detail="Bu platform OAuth kullanmıyor")
    if not (c.get("config", {}).get("client_id") and sec.get("client_secret")):
        raise HTTPException(status_code=409, detail="Önce geliştirici uygulamanızın Client ID ve Client Secret değerlerini kaydedin")
    origin = request.headers.get("origin", "")
    if not origin or not origin_allowed(request, origin):
        raise HTTPException(status_code=400, detail="Geçersiz kaynak")
    state = secrets.token_urlsafe(24)
    redirect = cx.redirect_join(origin)
    HubSQLiteRepository(get_auth_repository().runtime).create_oauth_state(
        state_hash=hashlib.sha256(state.encode()).hexdigest(), slug=slug, redirect_uri=redirect,
        actor=admin["username"], created_at=utcnow(), expires_at=utcnow() + timedelta(minutes=10))
    return OAuthStart(authorize_url=cx.oauth_authorize_url(p["oauth"], c["config"]["client_id"], redirect, state))


@public_router.get("/oauth/callback")
async def oauth_callback(state: str = "", code: str = "", error: str = "") -> RedirectResponse:
    doc = HubSQLiteRepository(get_auth_repository().runtime).claim_oauth_state(hashlib.sha256(state.encode()).hexdigest(), utcnow()) if state else None
    if not doc:
        return RedirectResponse("/uygulamalar?oauth=gecersiz", status_code=303)
    slug = doc["slug"]
    if error or not code:
        await en.log("oauth.denied", f"OAuth yetkilendirmesi reddedildi: {error[:100]}", platform=slug, level="warn")
        return RedirectResponse(f"/uygulamalar/{slug}?oauth=reddedildi", status_code=303)
    c = await en.get_conn(slug)
    sec = en.unseal(c.get("creds_enc"))
    try:
        tok = await cx.oauth_exchange(BY_SLUG[slug]["oauth"], c["config"]["client_id"], sec.get("client_secret", ""), code, doc["redirect_uri"])
    except cx.ConnectorError as exc:
        await en.log("oauth.failed", f"OAuth belirteç değişimi başarısız: {exc}", platform=slug, level="error")
        return RedirectResponse(f"/uygulamalar/{slug}?oauth=hata", status_code=303)
    sec["access_token"] = tok["access_token"]
    if tok.get("refresh_token"):
        sec["refresh_token"] = tok["refresh_token"]
    masks = {**c.get("secret_masks", {}), "access_token": "OAuth ile alındı"}
    HubSQLiteRepository(get_auth_repository().runtime).upsert_connection(slug, {
        "creds_enc": en.seal(sec), "secret_masks": masks, "oauth_connected": True,
        "status": "configured", "status_note": "OAuth tamamlandı; bağlantıyı test edin"})
    await record(actor=doc["actor"], event="hub.oauth_connected", entity_type="hub_connection", entity_id=slug, summary=f"{BY_SLUG[slug]['name']} OAuth ile yetkilendirildi")
    await en.log("oauth.connected", "OAuth yetkilendirmesi tamamlandı; erişim belirteci şifreli kasaya kaydedildi", platform=slug)
    return RedirectResponse(f"/uygulamalar/{slug}?oauth=tamam", status_code=303)


# ---------- webhook listener ----------
async def _webhook_conn(slug: str, token: str) -> dict:
    c = HubSQLiteRepository(get_auth_repository().runtime).get_connection(slug)
    expected = decrypt(c.get("webhook_token_enc")) if c and c.get("webhook_token_enc") else ""
    if not expected or not hmac.compare_digest(token, expected):
        raise HTTPException(status_code=404, detail="Bulunamadı")
    return c


@public_router.get("/webhooks/{slug}/{token}")
async def webhook_verify(slug: str, token: str, request: Request) -> PlainTextResponse:
    """Meta (Instagram/Facebook/WhatsApp) subscription handshake: echo hub.challenge when hub.verify_token matches."""
    c = await _webhook_conn(slug, token)
    q = request.query_params
    verify = en.unseal(c.get("creds_enc")).get("verify_token") or token
    if q.get("hub.mode") == "subscribe" and hmac.compare_digest(q.get("hub.verify_token", ""), verify):
        return PlainTextResponse(q.get("hub.challenge", ""))
    raise HTTPException(status_code=403, detail="Doğrulama başarısız")


def _webhook_secret(slug: str, sec: dict) -> str:
    return next((sec[k] for k in WEBHOOK_SECRET_KEYS.get(slug, ()) if sec.get(k)), "")


def _signature_ok(slug: str, body: bytes, headers, secret: str) -> bool:
    if not secret:
        return False
    digest = hmac.new(secret.encode(), body, hashlib.sha256).digest()
    if slug == "shopify":
        return hmac.compare_digest(base64.b64encode(digest).decode(), headers.get("x-shopify-hmac-sha256", ""))
    if slug == "woocommerce":
        return hmac.compare_digest(base64.b64encode(digest).decode(), headers.get("x-wc-webhook-signature", ""))
    if slug in ("instagram", "facebook", "whatsapp"):
        return hmac.compare_digest("sha256=" + digest.hex(), headers.get("x-hub-signature-256", ""))
    # custom site / REST (our own scheme): HMAC-SHA256(secret, "<X-Jarvis-Timestamp>.<X-Jarvis-Event-Id>.<body>") hex —
    # time and event id are signed, so neither can be altered to replay an old body.
    signed = f"{headers.get('x-jarvis-timestamp', '')}.{headers.get('x-jarvis-event-id', '')}.".encode() + body
    expected = hmac.new(secret.encode(), signed, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, headers.get("x-jarvis-signature", "").removeprefix("sha256="))


def _messages(slug: str, data: dict) -> list[dict]:
    out = []
    for entry in data.get("entry", []) if isinstance(data, dict) else []:
        for ch in entry.get("changes", []):  # WhatsApp
            v = ch.get("value", {})
            for m in v.get("messages", []):
                out.append({"from": (v.get("contacts") or [{}])[0].get("profile", {}).get("name", m.get("from", "")), "from_id": m.get("from", ""),
                            "text": (m.get("text") or {}).get("body", ""), "channel": slug})
        for m in entry.get("messaging", []):  # Instagram / Messenger
            if (m.get("message") or {}).get("text") and not m["message"].get("is_echo"):
                out.append({"from": m.get("sender", {}).get("id", ""), "from_id": m.get("sender", {}).get("id", ""), "text": m["message"]["text"], "channel": slug})
    return out


@public_router.post("/webhooks/{slug}/{token}", status_code=202)
async def webhook_receive(slug: str, token: str, request: Request) -> dict:
    c = await _webhook_conn(slug, token)
    body = await request.body()
    if len(body) > 512_000:
        raise HTTPException(status_code=413, detail="Gövde çok büyük")
    sec = en.unseal(c.get("creds_enc"))
    secret = _webhook_secret(slug, sec)
    if not secret:  # signatures are mandatory: no secret configured → nothing is accepted
        await en.log("webhook.rejected", "Webhook reddedildi: imza anahtarı tanımlı değil (imzasız olay kabul edilmez)", platform=slug, level="error")
        raise HTTPException(status_code=401, detail="İmza anahtarı tanımlı değil; imzasız webhook kabul edilmez")
    verified = _signature_ok(slug, body, request.headers, secret)
    if not verified:
        await en.log("webhook.rejected", "İmzasız veya geçersiz imzalı webhook reddedildi", platform=slug, level="error")
        raise HTTPException(status_code=401, detail="İmza geçersiz")
    body_hash = hashlib.sha256(body).hexdigest()
    try:
        data = json.loads(body or b"{}")
    except ValueError:
        raise HTTPException(status_code=400, detail="JSON bekleniyor")
    try:  # platform event id + event time (after the signature): old, future or id-less events are refused
        keys = wg.check(slug, request.headers, data, body_hash)
    except wg.Rejected as exc:
        await en.log("webhook.rejected", f"Webhook reddedildi: {exc}", platform=slug, level="error")
        raise HTTPException(status_code=exc.status, detail=str(exc))
    if not await wg.first_delivery(keys):  # atomic (unique keys, 7-day TTL): replays and provider retries are never processed twice
        await en.log("webhook.duplicate", "Daha önce alınmış webhook (aynı olay kimliği veya içerik) işlenmedi", platform=slug, level="warn")
        # 2xx on purpose: an error code would make Shopify/Meta keep retrying and eventually drop the subscription
        return {"accepted": False, "duplicate": True, "tasks": 0}
    topic = request.headers.get("x-shopify-topic") or request.headers.get("x-wc-webhook-topic") or (data.get("topic") if isinstance(data, dict) else "") or ""
    msgs = _messages(slug, data)
    events = []
    for m in msgs:
        ev = WebhookEvent(platform_slug=slug, topic="message", verified=verified, payload_preview=redact(m["text"])[0][:300])
        events.append({**ev.model_dump(), "message": {**m, "text": redact(m["text"])[0]}, "processed": False, "body_hash": body_hash})
    if not msgs:
        events.append({**WebhookEvent(platform_slug=slug, topic=topic or "event", verified=verified, payload_preview=redact(body.decode(errors="ignore"))[0][:300]).model_dump(),
                       "processed": True, "body_hash": body_hash})
    HubSQLiteRepository(get_auth_repository().runtime).insert_events(events)
    task_ids = []
    try:  # route: messages → platform agent inbox; order events → own orders.check + cargo preparation
        if msgs:
            t, _ = await en.enqueue(slug, "inbox.check", {}, origin="webhook", actor="webhook")
            task_ids.append(t.id)
        elif "order" in topic.lower() or slug == "custom_site":
            t, _ = await en.enqueue(slug, "orders.check", {}, origin="webhook", actor="webhook")
            task_ids.append(t.id)
            try:
                t2, _ = await en.enqueue("cargo", "shipments.prepare", {}, origin="webhook", actor="webhook")
                task_ids.append(t2.id)
            except en.HubError:
                pass
    except en.HubError as exc:
        await en.log("webhook.not_routed", f"Webhook alındı ama ajan çalıştırılamadı: {exc}", platform=slug, level="warn")
    HubSQLiteRepository(get_auth_repository().runtime).set_event_task_ids([e["id"] for e in events], task_ids)
    await en.log("webhook.received", f"Webhook alındı ({topic or 'mesaj'}; imza doğrulandı), {len(task_ids)} görev", platform=slug)
    return {"accepted": True, "tasks": len(task_ids)}


@router.get("/events", response_model=list[WebhookEvent])
async def events(slug: str | None = None, limit: int = Query(default=30, le=200), _admin: dict = Depends(require_admin)) -> list[WebhookEvent]:
    docs = HubSQLiteRepository(get_auth_repository().runtime).list_events(slug, limit)
    return [WebhookEvent(**{k: v for k, v in e.items() if k in WebhookEvent.model_fields}) for e in docs]


# ---------- agents ----------
async def _agent_view(doc: dict) -> AgentView:
    slug = doc["slug"]
    status, _ = await en.conn_state(slug)
    a = AGENTS[slug]
    queued, pending = HubSQLiteRepository(get_auth_repository().runtime).agent_queue_counts(slug)
    derived = {"ops", "name", "platform_slug", "category", "expertise", "handoff_to", "data_mode", "queued", "pending_approvals"}
    return AgentView(**{k: v for k, v in doc.items() if k in AgentView.model_fields and k not in derived}, name=a["name"], platform_slug=slug, category=BY_SLUG[slug]["category"],
                     expertise=a["expertise"], handoff_to=a["handoff"], ops=_ops(slug),
                     data_mode="internal" if BY_SLUG[slug]["live_support"] == "internal" else ("live" if status == "connected" else "none"),
                     queued=queued, pending_approvals=pending)


@router.get("/agents", response_model=list[AgentView])
async def agents() -> list[AgentView]:
    await en.ensure_agents()
    docs = {d["slug"]: d for d in HubSQLiteRepository(get_auth_repository().runtime).list_hub_agents()}
    return [await _agent_view(docs[s]) for s in AGENTS if s in docs]


@router.get("/agents/{slug}", response_model=AgentView)
async def agent(slug: str) -> AgentView:
    try:
        return await _agent_view(await en.get_agent(slug))
    except en.HubError as exc:
        raise _http(exc)


@router.patch("/agents/{slug}", response_model=AgentView)
async def update_agent(slug: str, body: AgentUpdate, admin: dict = Depends(require_admin)) -> AgentView:
    try:
        doc = await en.get_agent(slug)
    except en.HubError as exc:
        raise _http(exc)
    keys = {o.key for o in AGENTS[slug]["ops"]}
    upd: dict = {}
    if body.enabled is not None:
        upd["enabled"] = body.enabled
        upd["state"] = "idle" if body.enabled else "disabled"
    if body.instructions is not None:
        upd["instructions"] = body.instructions.strip()
    if body.permissions is not None:
        if set(body.permissions) - keys:
            raise HTTPException(status_code=400, detail="Bilinmeyen izin anahtarı")
        upd["permissions"] = {**doc.get("permissions", {}), **body.permissions}
    if body.every_minutes is not None:
        upd["schedule.every_minutes"] = body.every_minutes
    if body.schedule_ops is not None:
        bad = [o for o in body.schedule_ops if o not in keys or op_def(slug, o).approval]
        if bad:
            raise HTTPException(status_code=400, detail="Onay gerektiren veya tanımsız işlemler zamanlanamaz")
        upd["schedule.ops"] = body.schedule_ops
    if body.schedule_enabled is not None:
        upd["schedule.enabled"] = body.schedule_enabled
        upd["schedule.next_run_at"] = utcnow() if body.schedule_enabled else None
    if upd:
        HubSQLiteRepository(get_auth_repository().runtime).update_hub_agent(slug, upd)
        await record(actor=admin["username"], event="hub.agent_updated", entity_type="hub_agent", entity_id=slug, summary=f"{AGENTS[slug]['name']} ayarları güncellendi",
                     details={k: v for k, v in upd.items() if k != "instructions"})
        await en.log("agent.updated", "Ajan ayarları güncellendi: " + ", ".join(upd), agent=slug)
    return await _agent_view(await en.get_agent(slug))


@router.post("/agents/{slug}/control", response_model=AgentView)
async def control_agent(slug: str, body: AgentControl, admin: dict = Depends(require_admin)) -> AgentView:
    try:
        await en.get_agent(slug)
    except en.HubError as exc:
        raise _http(exc)
    if body.action == "stop":
        HubSQLiteRepository(get_auth_repository().runtime).update_hub_agent(slug, {"state": "stopped"})
    else:
        update = {"state": "idle"}
        if body.action == "restart":
            current = HubSQLiteRepository(get_auth_repository().runtime).get_hub_agent(slug) or {}
            stats = dict(current.get("stats", {}))
            stats["last_error"] = ""
            update["stats"] = stats
        HubSQLiteRepository(get_auth_repository().runtime).update_hub_agent(slug, update)
        if body.action == "restart":  # stuck cloud tasks of this agent are re-queued
            HubSQLiteRepository(get_auth_repository().runtime).restart_agent_tasks(slug)
    await record(actor=admin["username"], event=f"hub.agent_{body.action}", entity_type="hub_agent", entity_id=slug, summary=f"{AGENTS[slug]['name']}: {body.action}")
    await en.log(f"agent.{body.action}", {"stop": "Ajan durduruldu (kuyruktaki görevleri bekler)", "start": "Ajan başlatıldı", "restart": "Ajan yeniden başlatıldı"}[body.action], agent=slug,
                 level="warn" if body.action == "stop" else "info")
    return await _agent_view(await en.get_agent(slug))


@router.get("/agents/{slug}/memory", response_model=list[AgentMemoryEntry])
async def agent_memory(slug: str, limit: int = Query(default=40, le=200), _admin: dict = Depends(require_admin)) -> list[AgentMemoryEntry]:
    docs = HubSQLiteRepository(get_auth_repository().runtime).list_agent_memory(slug, limit)
    return [AgentMemoryEntry(**m) for m in docs]


@router.delete("/agents/{slug}/memory", status_code=204)
async def clear_memory(slug: str, admin: dict = Depends(require_admin)) -> None:
    deleted = HubSQLiteRepository(get_auth_repository().runtime).clear_agent_memory(slug)
    await record(actor=admin["username"], event="hub.agent_memory_cleared", entity_type="hub_agent", entity_id=slug, summary=f"Ajan hafızası temizlendi ({deleted} kayıt)")


# ---------- tasks ----------
@router.get("/tasks", response_model=list[HubTask])
async def tasks(agent: str | None = None, status: str | None = None, run_id: str | None = None, limit: int = Query(default=50, le=300),
                user: dict = Depends(require_user)) -> list[HubTask]:
    q: dict = {}
    if agent:
        q["agent_slug"] = agent
    if status:
        q["status"] = {"$in": status.split(",")}
    if run_id:
        q["run_id"] = run_id
    docs = HubSQLiteRepository(get_auth_repository().runtime).list_tasks(
        agent=agent, status=status, run_id=run_id, limit=limit)
    return [_task_for(user, d) for d in docs]


@router.post("/tasks", response_model=HubTask, status_code=201)
async def create_task(body: HubTaskCreate, user: dict = Depends(require_user)) -> HubTask:
    d = op_def(body.agent_slug, body.op)
    if not d:
        raise HTTPException(status_code=404, detail="Ajan veya işlem bulunamadı")
    if admin_only(d) and user["role"] != "admin":
        raise HTTPException(status_code=403, detail="Bu işlemi yalnızca yönetici başlatabilir (yazma veya müşteri / dosya verisi)")
    try:
        task, _dup = await en.enqueue(body.agent_slug, body.op, body.input, origin="user", actor=user["username"], role=user["role"])
    except en.HubError as exc:
        raise _http(exc)
    await record(actor=user["username"], event="hub.task_created", entity_type="hub_task", entity_id=task.id, summary=f"{AGENTS[body.agent_slug]['name']}: {d.name}")
    return _task_for(user, task.model_dump())


@router.post("/tasks/{task_id}/cancel", response_model=HubTask)
async def cancel_task(task_id: str, admin: dict = Depends(require_admin)) -> HubTask:
    doc = HubSQLiteRepository(get_auth_repository().runtime).cancel_task(task_id, "Kullanıcı iptal etti", utcnow())
    if not doc:
        raise HTTPException(status_code=409, detail="Yalnızca sırada veya onay bekleyen görev iptal edilebilir")
    HubSQLiteRepository(get_auth_repository().runtime).reject_task_approvals(task_id, "Görev iptal edildi", utcnow())
    await en.log("task.cancelled", f"Görev iptal edildi: {doc['op_name']}", agent=doc["agent_slug"], task_id=task_id, level="warn")
    return en.public_task(doc)


# ---------- approvals ----------
@router.get("/approvals", response_model=list[Approval])
async def approvals(status: str = "pending", limit: int = Query(default=50, le=200), user: dict = Depends(require_user)) -> list[Approval]:
    await en.expire_approvals()
    docs = HubSQLiteRepository(get_auth_repository().runtime).list_approvals(status, limit)
    return [_approval_for(user, a) for a in docs]


@router.post("/approvals/{approval_id}/decision", response_model=Approval)
async def decide(approval_id: str, body: ApprovalDecision, admin: dict = Depends(require_admin)) -> Approval:
    try:
        return await en.decide(approval_id, body.decision, body.note, admin["username"])
    except en.HubError as exc:
        raise _http(exc)


# ---------- logs / health / environments ----------
@router.get("/activity", response_model=list[ActivityEntry])
async def activity(agent: str | None = None, level: str | None = None, limit: int = Query(default=60, le=300), user: dict = Depends(require_user)) -> list[ActivityEntry]:
    q: dict = {}
    if agent:
        q["$or"] = [{"agent_slug": agent}, {"platform_slug": agent}]
    if level:
        q["level"] = level
    docs = HubSQLiteRepository(get_auth_repository().runtime).list_activity(agent, level, limit)
    return _activity_for(user, docs)


@router.get("/errors", response_model=list[ActivityEntry])
async def errors(agent: str | None = None, limit: int = Query(default=40, le=200), user: dict = Depends(require_user)) -> list[ActivityEntry]:
    docs = HubSQLiteRepository(get_auth_repository().runtime).list_errors(agent, limit)
    return _activity_for(user, docs)


@router.get("/handoffs", response_model=list[HandoffEntry])
async def handoffs(limit: int = Query(default=40, le=200), _admin: dict = Depends(require_admin)) -> list[HandoffEntry]:
    docs = HubSQLiteRepository(get_auth_repository().runtime).list_handoffs(limit)
    return [HandoffEntry(**h) for h in docs]


@router.get("/health", response_model=HubHealth)
async def health() -> HubHealth:
    hb = en.worker_heartbeat()
    statuses = [await en.conn_state(p["slug"]) for p in PLATFORMS if p["live_support"] != "internal"]
    hub_repository = HubSQLiteRepository(get_auth_repository().runtime)
    health_counts = hub_repository.health_counts()
    ag = health_counts["agents"]
    return HubHealth(worker_alive=bool(hb and (utcnow() - hb).total_seconds() < 15), worker_heartbeat_at=hb, browser_engine="ready" if await cx.browser_ready() else "missing",
                     queue_depth=health_counts["queue_depth"], running=health_counts["running"],
                     awaiting_approval=health_counts["pending"],
                     failed_24h=HubSQLiteRepository(get_auth_repository().runtime).count_failed_since(utcnow() - timedelta(hours=24)),
                     agents_total=len(ag), agents_enabled=sum(1 for a in ag if a.get("enabled", True)), agents_error=sum(1 for a in ag if a.get("state") == "error"),
                     connections_live=sum(1 for s, _ in statuses if s == "connected"), connections_test=sum(1 for s, _ in statuses if s in ("test_mode", "configured")),
                     connections_error=sum(1 for s, _ in statuses if s in ("error", "needs_user")))


@router.get("/security-check", response_model=HubSecurityCheck)
async def security_check(_admin: dict = Depends(require_admin)) -> HubSecurityCheck:
    """Production readiness of the hub's network / webhook defences (read-only)."""
    rows = []
    for p in PLATFORMS:
        if "webhook" not in p["methods"]:
            continue
        c = HubSQLiteRepository(get_auth_repository().runtime).get_connection(p["slug"]) or {}
        url_made, secret = bool(c.get("webhook_token_enc")), bool(_webhook_secret(p["slug"], en.unseal(c.get("creds_enc"))))
        state = "ready" if url_made and secret else "blocked" if url_made else "not_configured"
        rows.append(WebhookSecretState(slug=p["slug"], name=p["name"], webhook_url_created=url_made, secret_set=secret, state=state))
    return HubSecurityCheck(netguard_test_allow_env=ng.test_allow_env_set(), netguard_test_allow_effective=bool(ng._test_allow()),
                            browser_engine="ready" if await cx.browser_ready() else "missing", webhooks=rows)


@router.get("/environments")
async def environments() -> list[dict]:
    hb = en.worker_heartbeat()
    desktop = await en.desktop_online()
    out = []
    for env in ("cloud", "desktop"):
        counts, last_err = HubSQLiteRepository(get_auth_repository().runtime).environment_counts(env, utcnow())
        if env == "cloud":
            online, note = bool(hb and (utcnow() - hb).total_seconds() < 15), f"Arka plan işçisi · tarayıcı {'hazır' if await cx.browser_ready() else 'kurulu değil'}"
        else:
            online, note = bool(desktop), (", ".join(f"{a['name']} ({a['hostname']})" for a in desktop) or "Windows ajanı çevrimiçi değil — desktop/agent/jarvis_agent.py")
        out.append({"id": env, "name": "Bulut sunucusu" if env == "cloud" else "Windows masaüstü ajanı", "online": online, "note": note, "counts": counts,
                    "last_error": (last_err or {}).get("error", "")})
    return out


# ---------- main JARVIS orchestration ----------
@router.post("/orchestrate", response_model=OrchestrateReply)
async def orchestrate_route(body: OrchestrateRequest, user: dict = Depends(require_user)) -> OrchestrateReply:
    handled, reply, run, docs = await orchestrate(body.message, user, body.wait_seconds)
    return OrchestrateReply(handled=handled, reply=reply, run=run, tasks=[_task_for(user, d) for d in docs])


@router.get("/runs", response_model=list[HubRun])
async def runs(limit: int = Query(default=15, le=100), _admin: dict = Depends(require_admin)) -> list[HubRun]:
    runs = HubSQLiteRepository(get_auth_repository().runtime).list_runs(limit)
    return [HubRun(**r) for r in runs]


# ---------- Windows desktop agent protocol ----------
async def _machine(agent_id: str, token: str) -> dict:
    doc = AgentsSQLiteRepository(get_auth_repository().runtime).get_agent(agent_id)
    if not doc or doc.get("revoked") or not token or not doc.get("token_hash") or not hmac.compare_digest(hashlib.sha256(token.encode()).hexdigest(), doc["token_hash"]):
        raise HTTPException(status_code=401, detail="Ajan kimlik doğrulaması başarısız")
    from lib.agent_tokens import is_expired

    if is_expired(doc.get("expires_at")):
        raise HTTPException(status_code=401, detail="Ajan kimlik doğrulaması başarısız")
    return doc


@desktop_router.post("/{agent_id}/claim")
async def desktop_claim(agent_id: str, request: Request, response: Response, x_agent_token: str = Header(default="")) -> dict:
    m = await _machine(agent_id, x_agent_token)
    enforce_agent_limit(request, agent_id)
    from lib.agent_tokens import mint, needs_renewal, new_token_expiry

    if needs_renewal(m.get("expires_at")):
        # Seamless renewal: the old token stays valid until its expiry, the client
        # stores the new one from this header. Atomic compare-and-swap on the hash.
        new_token, new_hash = mint()
        if AgentsSQLiteRepository(get_auth_repository().runtime).renew_token(agent_id, m["token_hash"], new_hash, new_token_expiry()):
            response.headers["X-Agent-Token-Renewed"] = new_token
    now = utcnow()
    AgentsSQLiteRepository(get_auth_repository().runtime).heartbeat(agent_id, now.isoformat(timespec="seconds"), None)
    with_agents = HubSQLiteRepository(get_auth_repository().runtime)
    stopped = [a["slug"] for a in HubSQLiteRepository(get_auth_repository().runtime).list_hub_agents()
               if a.get("state") == "stopped" or not a.get("enabled", True)]
    doc = HubSQLiteRepository(get_auth_repository().runtime).claim_desktop_task(agent_id, stopped, now)
    if not doc:
        return {"task": None}
    c = await en.get_conn(doc["agent_slug"])
    payload = {"id": doc["id"], "agent": doc["agent_slug"], "op": doc["op"], "input": doc.get("input", {}), "approved": doc.get("approved", False),
               "url": c.get("config", {}).get("panel_url") or c.get("config", {}).get("site_url", "")}
    await en.log("desktop.claimed", f"{m['name']} görevi aldı: {doc['op_name']}", agent=doc["agent_slug"], task_id=doc["id"])
    return {"task": payload}


@desktop_router.post("/{agent_id}/tasks/{task_id}/progress", status_code=204)
async def desktop_progress(agent_id: str, task_id: str, body: dict, request: Request, x_agent_token: str = Header(default="")) -> Response:
    await _machine(agent_id, x_agent_token)
    enforce_agent_limit(request, agent_id)
    HubSQLiteRepository(get_auth_repository().runtime).update_desktop_progress(
        task_id, agent_id, max(0, min(99, int(body.get("progress", 0)))), str(body.get("note", ""))[:200])
    return Response(status_code=204)


@desktop_router.post("/{agent_id}/tasks/{task_id}/result")
async def desktop_result(agent_id: str, task_id: str, body: dict, request: Request, x_agent_token: str = Header(default="")) -> dict:
    m = await _machine(agent_id, x_agent_token)
    enforce_agent_limit(request, agent_id)
    if len(json.dumps(body, default=str)) > 300_000:
        raise HTTPException(status_code=413, detail="Sonuç çok büyük")
    task = HubSQLiteRepository(get_auth_repository().runtime).get_desktop_task(task_id, agent_id)
    if not task:
        raise HTTPException(status_code=409, detail="Görev bu ajanda çalışmıyor")
    if body.get("needs_user"):
        await en.log("task.needs_user", f"{m['name']}: {str(body.get('error', ''))[:300]}", agent=task["agent_slug"], task_id=task_id, level="warn")
        try:
            await en.finish(task, error=f"Kullanıcı yardımı gerekiyor: {str(body.get('error', ''))[:300]}", method="desktop")
        except Exception as finish_exc:
            logger.exception("desktop_result finish failed after needs_user task=%s", task_id)
            await en.log("task.finish_failed", f"needs_user kapanışı başarısız: {str(finish_exc)[:200]}", agent=task["agent_slug"], task_id=task_id, level="error")
    elif not body.get("ok"):
        first = str(body.get("error") or "bilinmeyen hata").strip().splitlines()[0]
        try:
            await en.finish(task, error=f"Windows ajanı: {first[:300]}", method="desktop")
        except Exception as finish_exc:
            logger.exception("desktop_result finish failed after agent error task=%s", task_id)
            await en.log("task.finish_failed", f"hata kapanışı başarısız: {str(finish_exc)[:200]}", agent=task["agent_slug"], task_id=task_id, level="error")
    else:
        from lib.hub.handlers import finalize_desktop
        try:  # result transfer desktop → cloud (the cloud agent writes the report)
            result = await finalize_desktop(task, body.get("payload") or {})
            await en.note_handoff("windows_pc", task["agent_slug"], "response", f"{m['name']} sonucu buluta aktardı: {task['op_name']}", task_id)
            await en.finish(task, result=result, method="desktop")
        except Exception as exc:
            logger.exception("desktop_result failed task=%s", task_id)
            await en.log("task.result_failed", f"Sonuç işlenemedi: {str(exc)[:200]}", agent=task["agent_slug"], task_id=task_id, level="error")
            try:
                await en.finish(task, error=f"Sonuç işlenemedi: {str(exc)[:200]}", method="desktop")
            except Exception as finish_exc:
                logger.exception("desktop_result finish failed after result error task=%s", task_id)
                await en.log("task.finish_failed", f"Sonuç hatası kapanışı da başarısız: {str(finish_exc)[:200]}", agent=task["agent_slug"], task_id=task_id, level="error")
    return {"ok": True}


# ---------- capability registry ----------
@capability("expert_agents", "Uzman ajanlar", "Ajanlar", "Platform ajanlarına görev dağıtma, sonuçları toplayıp raporlama", module="hub")
async def _cap_agents(user: dict) -> tuple[str, str]:
    live = [AGENTS[s]["name"] for s in AGENTS if (await en.conn_state(s))[0] == "connected" and BY_SLUG[s]["live_support"] != "internal"]
    return ("active", f"{len(live)} ajan canlı: {', '.join(live)}") if live else ("disconnected", f"{len(AGENTS)} ajan hazır ama hiçbir platform bağlı değil (ajanlar beklemede)")


@capability("app_connections", "Uygulama bağlantıları", "Ajanlar", "Shopify, WooCommerce, Trendyol, Hepsiburada, Meta, web sitesi, webhook ve OAuth bağlantıları", module="hub")
async def _cap_conn(user: dict) -> tuple[str, str]:
    st = [(p["name"], (await en.conn_state(p["slug"]))[0]) for p in PLATFORMS if p["live_support"] not in ("internal",) and p["slug"] != "windows_pc"]
    live = [n for n, s in st if s == "connected"]
    return ("active", f"bağlı: {', '.join(live)}") if live else ("disconnected", f"{len(st)} platform tanımlı, bağlı olan yok")


@capability("desktop_agent", "Windows masaüstü ajanı", "Bilgisayar", "Bilgisayarındaki dosyalar, tarayıcı oturumları ve uygulamalar (izinli klasörler, onaylı işlemler)", module="hub")
async def _cap_desktop(user: dict) -> tuple[str, str]:
    on = await en.desktop_online()
    return ("active", ", ".join(a["name"] for a in on)) if on else ("disconnected", "Windows ajanı çevrimiçi değil")
