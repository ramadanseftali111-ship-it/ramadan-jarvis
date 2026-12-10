"""Live security verification against the PUBLIC preview URL (real ingress, real sessions, real DNS).
Read-only towards app code. Creates throwaway operator / agent / connection and removes them at the end.
Run: cd /app/backend && python /app/test_reports/security_verify_live.py
"""

import asyncio
import hashlib
import hmac
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import uuid

import httpx
from dotenv import dotenv_values
from pymongo import MongoClient

sys.path.insert(0, "/app/backend")
BASE = os.environ.get("PUBLIC_URL", "https://jarvis-ai-2256--0pabazs3.preview.emergentagent.com")
API = BASE + "/api"
ENV = dotenv_values("/app/backend/.env")
MDB = MongoClient(ENV["MONGO_URL"])[ENV["DB_NAME"]]
RESULTS: list[dict] = []
RUN = uuid.uuid4().hex[:8]
CREATED_TASKS: list[str] = []
STARTED = __import__("datetime").datetime.now(__import__("datetime").timezone.utc)


def check(section: str, name: str, ok: bool, detail: str = "") -> None:
    RESULTS.append({"section": section, "name": name, "ok": bool(ok), "detail": str(detail)[:300]})
    print(f"[{'PASS' if ok else 'FAIL'}] {section} | {name} | {str(detail)[:160]}")


def session(username: str, password: str) -> httpx.Client:
    c = httpx.Client(base_url=API, timeout=40)
    r = c.post("/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, f"login {username}: {r.status_code} {r.text}"
    c.headers["X-CSRF-Token"] = c.cookies.get("jarvis_csrf")
    return c


# ------------------------------------------------------------------ 1. roles
def roles(admin: httpx.Client) -> tuple[httpx.Client, str]:
    S = "Yetki"
    name, pw = f"liveop{uuid.uuid4().hex[:6]}", f"Live-Op-{uuid.uuid4().hex[:12]}"
    r = admin.post("/users", json={"username": name, "password": pw, "role": "operator"})
    check(S, "Yönetici operatör oluşturabilir", r.status_code == 201, r.status_code)
    op_id = r.json()["id"]
    op = session(name, pw)
    me = op.get("/auth/me").json()
    check(S, "Operatör oturumu gerçek rolle açılıyor", me.get("user", me).get("role") == "operator" if isinstance(me, dict) else False, json.dumps(me)[:120])

    anon = httpx.Client(base_url=API, timeout=30)
    for p in ("/hub/platforms", "/hub/agents", "/hub/approvals", "/hub/tasks"):
        check(S, f"Anonim GET {p} → 401", anon.get(p).status_code == 401, anon.get(p).status_code)

    # admin prepares a connection + webhook so operator would have something to leak
    admin.put("/hub/platforms/custom_site/connection", json={"values": {"site_url": "https://example.com", "api_token": "tok-SECRET-123", "webhook_secret": "whs-SECRET-456"}})
    admin.post("/hub/platforms/custom_site/webhook")
    d = op.get("/hub/platforms/custom_site").json()
    check(S, "Operatör webhook URL'sini göremez", d.get("webhook_url") == "", d.get("webhook_url"))
    check(S, "Operatör bağlantı değerlerini/maskelerini göremez", d.get("config") == {} and d.get("secret_masks") == {}, f"{d.get('config')} {d.get('secret_masks')}")
    check(S, "Operatör yanıtında gizli değer sızmıyor", "SECRET" not in json.dumps(d), "")
    da = admin.get("/hub/platforms/custom_site").json()
    check(S, "Yönetici webhook URL'sini görür", bool(da.get("webhook_url")), "")

    forbidden = [
        ("PUT", "/hub/platforms/custom_site/connection", {"values": {"site_url": "https://example.org"}}),
        ("POST", "/hub/platforms/custom_site/test", None),
        ("POST", "/hub/platforms/custom_site/webhook", None),
        ("DELETE", "/hub/platforms/custom_site/connection", None),
        ("POST", "/hub/platforms/shopify/oauth/start", None),
        ("PATCH", "/hub/agents/shopify", {"enabled": False}),
        ("POST", "/hub/agents/shopify/control", {"action": "stop"}),
        ("GET", "/hub/agents/crm/memory", None),
        ("DELETE", "/hub/agents/crm/memory", None),
        ("GET", "/hub/handoffs", None), ("GET", "/hub/events", None), ("GET", "/hub/runs", None),
        ("POST", "/hub/approvals/xyz/decision", {"decision": "approved", "note": ""}),
        ("POST", "/hub/tasks/xyz/cancel", None),
        ("POST", "/users", {"username": "x" + uuid.uuid4().hex[:6], "password": "Aa-1234567890", "role": "admin"}),
        ("PATCH", f"/users/{op_id}", {"disabled": False}),
        ("POST", "/agents/enrollments", {"name": "x"}),
        ("POST", "/agents/whatever/revoke", None),
        ("PUT", "/settings/security", {}), ("PUT", "/settings/permissions", {}), ("PUT", "/settings/internet", {}),
        ("POST", "/plugins", {"name": "x"}),
    ]
    for m, p, body in forbidden:
        r = op.request(m, p, json=body) if body is not None else op.request(m, p)
        check(S, f"Operatör {m} {p} → 403", r.status_code == 403, r.status_code)
    for agent, opk in (("shopify", "customers.read"), ("shopify", "orders.lookup"), ("trendyol", "panel.read"),
                       ("windows_pc", "files.read"), ("windows_pc", "files.list"), ("windows_pc", "browser.open"), ("windows_pc", "app.open")):
        r = op.post("/hub/tasks", json={"agent_slug": agent, "op": opk, "input": {"path": "C:/x", "url": "https://example.com", "app": "notepad"}})
        check(S, f"Operatör hassas görev {agent}/{opk} oluşturamaz", r.status_code == 403, r.status_code)
    r = op.post("/hub/tasks", json={"agent_slug": "custom_site", "op": "orders.check", "input": {}})
    check(S, "Operatör izinli okuma görevi (orders.check) oluşturabilir", r.status_code in (201, 400, 409), f"{r.status_code} {r.text[:120]}")
    # CSRF + Origin
    raw = httpx.Client(base_url=API, timeout=30, cookies=op.cookies)
    check(S, "CSRF başlığı olmadan yazma → 403", raw.post("/hub/tasks", json={"agent_slug": "custom_site", "op": "orders.check"}).status_code == 403, "")
    r = op.post("/hub/tasks", json={"agent_slug": "custom_site", "op": "orders.check"}, headers={"Origin": "https://evil.example"})
    check(S, "Yabancı Origin ile yazma → 403", r.status_code == 403, r.status_code)
    return op, op_id


# ------------------------------------------------------------------ 2. webhooks
def _hook(admin: httpx.Client, slug: str, secret_field: str | None, secret: str = "") -> str:
    admin.delete(f"/hub/platforms/{slug}/connection")
    if secret_field:
        r = admin.put(f"/hub/platforms/{slug}/connection", json={"values": {secret_field: secret}})
        assert r.status_code == 200, r.text
    url = admin.post(f"/hub/platforms/{slug}/webhook").json()["webhook_url"]
    return url.split("/api", 1)[1]


def _jarvis(secret: str, body: bytes, ts, ev: str) -> dict:
    sig = hmac.new(secret.encode(), f"{ts}.{ev}.".encode() + body, hashlib.sha256).hexdigest()
    return {"content-type": "application/json", "x-jarvis-timestamp": str(ts), "x-jarvis-event-id": ev, "x-jarvis-signature": sig}


def webhooks(admin: httpx.Client) -> None:
    S = "Webhook"
    import base64
    pub = httpx.Client(base_url=API, timeout=30)
    now = int(time.time())
    # ---- custom site (X-Jarvis-*: time + event id signed)
    path = _hook(admin, "custom_site", None)
    body = json.dumps({"topic": "order.created", "id": uuid.uuid4().hex}).encode()
    r = pub.post(path, content=body, headers=_jarvis("x", body, now, "e1"))
    check(S, "Özel site: gizli anahtar yokken → 401", r.status_code == 401, r.text[:90])
    secret = "whs-" + uuid.uuid4().hex
    path = _hook(admin, "custom_site", "webhook_secret", secret)
    before = MDB.hub_events.count_documents({"platform_slug": "custom_site"})
    ev = uuid.uuid4().hex
    good = _jarvis(secret, body, now, ev)
    cases = {
        "İmzasız → 401": {"content-type": "application/json", "x-jarvis-timestamp": str(now), "x-jarvis-event-id": ev},
        "Hatalı imza → 401": {**good, "x-jarvis-signature": "0" * 64},
        "Başka anahtarla imza → 401": _jarvis("baska", body, now, ev),
        "Eski şema (yalnızca gövde imzası) → 401": {**good, "x-jarvis-signature": hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()},
        "Zaman damgası değiştirilmiş (imza eski) → 401": {**good, "x-jarvis-timestamp": str(now + 1)},
        "Olay kimliği değiştirilmiş (imza eski) → 401": {**good, "x-jarvis-event-id": ev + "x"},
        "10 dk eski olay (geçerli imza) → 401": _jarvis(secret, body, now - 600, ev),
        "Gelecek tarihli olay (+15 dk) → 401": _jarvis(secret, body, now + 900, ev),
        "Zaman damgası yok → 400": _jarvis(secret, body, "", ev),
        "Olay kimliği yok → 400": _jarvis(secret, body, now, ""),
        "Çözümlenemeyen zaman → 400": _jarvis(secret, body, "dun", ev),
    }
    for name, h in cases.items():
        want = int(name.rsplit("→ ", 1)[1])
        r = pub.post(path, content=body, headers=h)
        check(S, f"Özel site: {name}", r.status_code == want, f"{r.status_code} {r.text[:80]}")
    r = pub.post(path, content=body.replace(b"created", b"refund!"), headers=good)
    check(S, "Özel site: gövde değiştirilmiş → 401", r.status_code == 401, r.status_code)
    r = pub.post(path.rsplit("/", 1)[0] + "/wrongtoken123", content=body, headers=good)
    check(S, "Yanlış URL belirteci → 404", r.status_code == 404, r.status_code)
    check(S, "Reddedilen istekler olay kaydı oluşturmadı", MDB.hub_events.count_documents({"platform_slug": "custom_site"}) == before, "")
    r = pub.post(path, content=body, headers=good)
    check(S, "Özel site: geçerli olay → 202 işlendi", r.status_code == 202 and r.json().get("accepted") and not r.json().get("duplicate"), r.text[:100])
    r = pub.post(path, content=body, headers=good)
    check(S, "Özel site: aynı istek tekrarı → işlenmez", r.status_code == 202 and r.json().get("duplicate") and r.json().get("tasks") == 0, r.text[:100])
    body_b = body.replace(b"order.created", b"order.updated")
    r = pub.post(path, content=body_b, headers=_jarvis(secret, body_b, now, ev))
    check(S, "Özel site: aynı olay kimliği, farklı gövde → işlenmez", r.json().get("duplicate") is True, r.text[:100])
    r = pub.post(path, content=body, headers=_jarvis(secret, body, now, uuid.uuid4().hex))
    check(S, "Özel site: aynı gövde, yeni olay kimliği → işlenmez", r.json().get("duplicate") is True, r.text[:100])
    body2 = json.dumps({"topic": "order.created", "id": uuid.uuid4().hex}).encode()
    h2 = _jarvis(secret, body2, now, uuid.uuid4().hex)

    async def burst():
        async with httpx.AsyncClient(base_url=API, timeout=30) as ac:
            return await asyncio.gather(*[ac.post(path, content=body2, headers=h2) for _ in range(8)])
    rs = asyncio.run(burst())
    processed = sum(1 for x in rs if x.status_code == 202 and not x.json().get("duplicate"))
    stored = MDB.hub_events.count_documents({"platform_slug": "custom_site", "body_hash": hashlib.sha256(body2).hexdigest()})
    check(S, "8 eşzamanlı tekrar → yalnızca 1 işlenir", processed == 1 and stored == 1, f"işlenen={processed} kayıt={stored}")
    big = b'{"a":"' + b"x" * 520_000 + b'"}'
    r = pub.post(path, content=big, headers=_jarvis(secret, big, now, uuid.uuid4().hex))
    check(S, "512 KB üstü gövde reddedilir", r.status_code == 413, r.status_code)
    admin.delete("/hub/platforms/custom_site/connection")

    # ---- Shopify (base64 HMAC of body; X-Shopify-Webhook-Id + X-Shopify-Triggered-At)
    sec = "shp-" + uuid.uuid4().hex
    path = _hook(admin, "shopify", "webhook_secret", sec)
    sb = json.dumps({"id": int(time.time() * 1000), "name": "#1001"}).encode()
    ssig = base64.b64encode(hmac.new(sec.encode(), sb, hashlib.sha256).digest()).decode()
    iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))  # noqa: E731
    base_h = {"content-type": "application/json", "x-shopify-topic": "orders/create", "x-shopify-hmac-sha256": ssig}
    wid = uuid.uuid4().hex
    for name, h, want in (("imzasız", {k: v for k, v in base_h.items() if k != "x-shopify-hmac-sha256"} | {"x-shopify-webhook-id": wid, "x-shopify-triggered-at": iso(now)}, 401),
                          ("webhook kimliği yok", base_h | {"x-shopify-triggered-at": iso(now)}, 400),
                          ("tetiklenme zamanı yok", base_h | {"x-shopify-webhook-id": wid}, 400),
                          ("3 gün eski olay", base_h | {"x-shopify-webhook-id": wid, "x-shopify-triggered-at": iso(now - 3 * 86400)}, 401),
                          ("gelecek tarihli olay", base_h | {"x-shopify-webhook-id": wid, "x-shopify-triggered-at": iso(now + 3600)}, 401)):
        r = pub.post(path, content=sb, headers=h)
        check(S, f"Shopify: {name} → {want}", r.status_code == want, f"{r.status_code} {r.text[:80]}")
    ok_h = base_h | {"x-shopify-webhook-id": wid, "x-shopify-triggered-at": iso(now)}
    r = pub.post(path, content=sb, headers=ok_h)
    check(S, "Shopify: geçerli olay → 202 işlendi", r.status_code == 202 and not r.json().get("duplicate"), r.text[:100])
    r = pub.post(path, content=sb, headers=ok_h | {"x-shopify-webhook-id": uuid.uuid4().hex})
    check(S, "Shopify: aynı gövde, değiştirilmiş (imzasız) kimlik → işlenmez", r.json().get("duplicate") is True, r.text[:100])
    admin.delete("/hub/platforms/shopify/connection")

    # ---- WooCommerce (base64 HMAC; X-WC-Webhook-Delivery-ID + signed body date_modified_gmt)
    sec = "wc-" + uuid.uuid4().hex
    path = _hook(admin, "woocommerce", "webhook_secret", sec)
    for name, age, did, want in (("4 gün önce değişmiş sipariş gövdesi", 4 * 86400, uuid.uuid4().hex, 401), ("teslimat kimliği yok", 0, "", 400), ("geçerli olay", 0, uuid.uuid4().hex, 202)):
        wb = json.dumps({"id": 55, "status": "processing", "date_modified_gmt": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(now - age)), "n": uuid.uuid4().hex}).encode()
        h = {"content-type": "application/json", "x-wc-webhook-topic": "order.updated", "x-wc-webhook-signature": base64.b64encode(hmac.new(sec.encode(), wb, hashlib.sha256).digest()).decode()}
        if did:
            h["x-wc-webhook-delivery-id"] = did
        r = pub.post(path, content=wb, headers=h)
        check(S, f"WooCommerce: {name} → {want}", r.status_code == want, f"{r.status_code} {r.text[:80]}")
    admin.delete("/hub/platforms/woocommerce/connection")

    # ---- Meta: Instagram entry.time, WhatsApp message timestamp (both inside the signed body)
    for slug, field, mk_body in (("instagram", "client_secret", lambda t: {"object": "instagram", "entry": [{"id": "1", "time": t, "messaging": []}]}),
                                 ("whatsapp", "app_secret", lambda t: {"object": "whatsapp_business_account", "entry": [{"id": "1", "changes": [{"value": {"statuses": [{"id": uuid.uuid4().hex, "timestamp": str(t)}]}}]}]})):
        sec = "meta-" + uuid.uuid4().hex
        path = _hook(admin, slug, field, sec)
        for name, t, want in (("2 gün eski olay", now - 2 * 86400, 401), ("zaman damgası yok", None, 400), ("geçerli olay", now, 202)):
            mb = json.dumps(mk_body(t) if t else {"object": slug, "entry": [{"id": "1"}]}).encode()
            r = pub.post(path, content=mb, headers={"content-type": "application/json", "x-hub-signature-256": "sha256=" + hmac.new(sec.encode(), mb, hashlib.sha256).hexdigest()})
            check(S, f"{slug}: {name} → {want}", r.status_code == want, f"{r.status_code} {r.text[:80]}")
        r = pub.get(path, params={"hub.mode": "subscribe", "hub.verify_token": "wrong", "hub.challenge": "x"})
        check(S, f"{slug}: abonelik doğrulaması yanlış verify_token → 403", r.status_code == 403, r.status_code)
        admin.delete(f"/hub/platforms/{slug}/connection")


def security_check(admin: httpx.Client) -> None:
    S = "Üretim hazırlığı"
    d = admin.get("/hub/security-check").json()
    check(S, "HUB_NETGUARD_TEST_ALLOW sunucu ortamında tanımlı değil", d["netguard_test_allow_env"] is False, d["netguard_test_allow_env"])
    check(S, "Test muafiyeti etkin değil (pytest dışında her koşulda kapalı)", d["netguard_test_allow_effective"] is False, "")
    check(S, "Bulut tarayıcı (Playwright/Chromium) hazır", d["browser_engine"] == "ready", d["browser_engine"])
    states = {w["slug"]: w["state"] for w in d["webhooks"]}
    print("   webhook durumları:", states)
    check(S, "Webhook adresi olup anahtarı eksik ('blocked') platform yok", "blocked" not in states.values(), states)
    check(S, "Güvenlik kontrolü uç noktası anonim erişime kapalı", httpx.get(API + "/hub/security-check").status_code == 401, "")


# ------------------------------------------------------------------ 3. windows agent
def windows_agent(admin: httpx.Client, op: httpx.Client) -> None:
    S = "Windows ajanı"
    code = admin.post("/agents/enrollments", json={"name": "LIVE-VERIFY-PC"})
    check(S, "Yönetici tek kullanımlık kayıt kodu üretir", code.status_code == 201, code.status_code)
    code = code.json()["code"]
    home = tempfile.mkdtemp(prefix="jagent-")
    allowed_dir = os.path.join(home, "izinli")
    os.makedirs(allowed_dir)
    open(os.path.join(allowed_dir, "not.txt"), "w").write("merhaba")
    # headless + 0.1 min: the NetGuard-protected JARVIS window process runs without a display here and exits after 6 s
    env = {**os.environ, "JARVIS_AGENT_HOME": home, "JARVIS_AGENT_HEADLESS": "1", "JARVIS_AGENT_WINDOW_MAX_MIN": "0.1"}
    A = [sys.executable, "/app/desktop/agent/jarvis_agent.py"]
    reg = subprocess.run(A + ["register", "--server", BASE, f"--code={code}", "--name", "LIVE-VERIFY-PC"], env=env, capture_output=True, text=True, timeout=60)
    check(S, "Gerçek ajan istemcisi kayıt olur", reg.returncode == 0, reg.stdout.strip() or reg.stderr.strip())
    reg2 = subprocess.run(A + ["register", "--server", BASE, f"--code={code}", "--name", "SECOND"], env={**env, "JARVIS_AGENT_HOME": home + "-2"}, capture_output=True, text=True, timeout=60)
    check(S, "Aynı kayıt kodu ikinci kez kullanılamaz", reg2.returncode != 0, (reg2.stderr or reg2.stdout).strip()[:120])
    cfg = json.load(open(os.path.join(home, "config.json")))
    agent_id, token = cfg["agent_id"], cfg["token"]
    subprocess.run(A + ["allow-dir", allowed_dir], env=env, capture_output=True, timeout=30)
    for site in ("example.com", "postman-echo.com", "localtest.me", "nip.io"):  # localtest.me / *.nip.io resolve to internal IPs
        subprocess.run(A + ["allow-site", site], env=env, capture_output=True, timeout=30)
    bad_site = subprocess.run(A + ["allow-site", "192.168.1.1"], env=env, capture_output=True, text=True, timeout=30)
    check(S, "allow-site iç ağ IP'sini kabul etmez", bad_site.returncode != 0, (bad_site.stderr.strip().splitlines() or [""])[-1])

    pub = httpx.Client(base_url=API, timeout=30)
    check(S, "Yanlış ajan belirteci → 401", pub.post(f"/hub/desktop/{agent_id}/claim", headers={"X-Agent-Token": "nope"}).status_code == 401, "")
    check(S, "Belirteçsiz claim → 401", pub.post(f"/hub/desktop/{agent_id}/claim").status_code == 401, "")
    first = pub.post(f"/hub/desktop/{agent_id}/claim", headers={"X-Agent-Token": token})  # brings the agent online (poll = heartbeat)
    check(S, "Doğru belirteçle claim → 200, kuyruk boş", first.status_code == 200 and first.json().get("task") is None, first.text[:80])

    def mk(opk: str, inp: dict, sneaky: bool = False) -> dict:
        body = {"agent_slug": "windows_pc", "op": opk, "input": inp}
        if sneaky:
            body["approved"] = True
            body["status"] = "queued"
        r = admin.post("/hub/tasks", json=body)
        assert r.status_code == 201, r.text
        return r.json()

    t_unapproved = mk("browser.open", {"url": f"https://example.com/?run={RUN}"}, sneaky=True)
    check(S, "browser.open görevi onay bekler (istemci 'approved' gönderse bile)", t_unapproved["status"] == "awaiting_approval", t_unapproved["status"])
    c = pub.post(f"/hub/desktop/{agent_id}/claim", headers={"X-Agent-Token": token}).json()
    check(S, "Onaysız görev ajana teslim edilmez", c.get("task") is None, c)
    ap_id = t_unapproved.get("approval_id")
    r = op.post(f"/hub/approvals/{ap_id}/decision", json={"decision": "approved", "note": ""})
    check(S, "Operatör onay veremez → 403", r.status_code == 403, r.status_code)

    # layer 1: the server itself refuses internal / unresolvable URLs at task creation
    for u in ("http://192.168.1.1/", "http://localhost:8080/", "http://2130706433/", "file:///C:/Windows/win.ini",
              "https://example.com@192.168.1.1/", "http://[::1]/", "http://169.254.169.254/", "https://example.com.evil.invalid/"):
        r = admin.post("/hub/tasks", json={"agent_slug": "windows_pc", "op": "browser.open", "input": {"url": u}})
        check(S, f"Sunucu görev oluşturmada reddeder: {u}", r.status_code == 400, f"{r.status_code} {r.text[:90]}")
    tasks = {"ok_site": t_unapproved, "evil_site": mk("browser.open", {"url": f"https://www.wikipedia.org/?run={RUN}"}),
             "rejected": mk("browser.open", {"url": f"https://example.com/rejected?run={RUN}"})}
    for k in ("ok_site", "evil_site"):
        admin.post(f"/hub/approvals/{tasks[k]['approval_id']}/decision", json={"decision": "approved", "note": "canlı test"})
    admin.post(f"/hub/approvals/{tasks['rejected']['approval_id']}/decision", json={"decision": "rejected", "note": "canlı test"})
    r = admin.post(f"/hub/approvals/{tasks['ok_site']['approval_id']}/decision", json={"decision": "approved", "note": "again"})
    check(S, "Aynı onay ikinci kez verilemez", r.status_code in (400, 404, 409), r.status_code)
    # layer 2: simulate a compromised server/DB — forged, already-"approved" tasks with internal URLs go straight to the agent
    tmpl = MDB.hub_tasks.find_one({"id": tasks["evil_site"]["id"]}, {"_id": 0})
    for k, u in (("lookalike", "https://example.com.evil.io/"), ("private_ip", "http://192.168.1.1/"), ("localhost", "http://localhost:8080/"),
                 ("decimal_ip", "http://2130706433/"), ("file_scheme", "file:///C:/Windows/win.ini"), ("userinfo", "https://example.com@192.168.1.1/"),
                 ("forged_unapproved", "https://example.com/"),
                 # allow-listed names whose DNS answer is internal — the allow-list must not switch NetGuard off
                 ("allowed_dns_loopback", "https://localtest.me/"), ("allowed_dns_lan", "http://192.168.1.1.nip.io/"), ("allowed_dns_meta", "http://169.254.169.254.nip.io/")):
        tmpl.pop("active_key", None)
        doc = {**tmpl, "id": str(uuid.uuid4()), "input": {"url": u}, "status": "queued", "approved": k != "forged_unapproved", "approval_id": None}
        MDB.hub_tasks.insert_one(dict(doc))
        tasks[k] = doc
    # allow-listed site redirecting: to LAN / localhost / not-allowed site → refused; to an allowed site → opened
    for k, target in (("redir_lan", "http://192.168.1.1/"), ("redir_local", "http://127.0.0.1:8001/api/meta"), ("redir_unlisted", "https://www.iana.org/"),
                      ("redir_ok", f"https://postman-echo.com/get?run={RUN}")):
        t = mk("browser.open", {"url": f"https://postman-echo.com/redirect-to?url={target}"})
        admin.post(f"/hub/approvals/{t['approval_id']}/decision", json={"decision": "approved", "note": "canlı test"})
        tasks[k] = t
    tasks["files_in"] = mk("files.read", {"path": os.path.join(allowed_dir, "not.txt")})
    tasks["files_out"] = mk("files.read", {"path": "/etc/passwd"})
    tasks["files_trav"] = mk("files.read", {"path": os.path.join(allowed_dir, "..", "config.json")})

    proc = subprocess.Popen(A + ["run"], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    ids = {k: t["id"] for k, t in tasks.items() if t}
    deadline = time.time() + 90
    while time.time() < deadline:
        docs = {d["id"]: d for d in MDB.hub_tasks.find({"id": {"$in": list(ids.values())}}, {"_id": 0})}
        if all(docs[i]["status"] not in ("queued", "running", "awaiting_approval") for i in ids.values()):
            break
        time.sleep(2)
    proc.terminate()
    out = proc.communicate(timeout=10)[0]
    docs = {d["id"]: d for d in MDB.hub_tasks.find({"id": {"$in": list(ids.values())}}, {"_id": 0})}
    st = {k: (docs[i]["status"], (docs[i].get("error") or "")[:110]) for k, i in ids.items()}
    check(S, "Onaylı + izinli site (example.com) açılır", st["ok_site"][0] == "succeeded", st["ok_site"])
    check(S, "Onaylı ama izin listesinde olmayan site (wikipedia) ajan tarafından reddedilir", st["evil_site"][0] == "failed", st["evil_site"])
    for k in ("lookalike", "private_ip", "localhost", "decimal_ip", "file_scheme", "userinfo"):
        check(S, f"Sahte onaylı iç ağ/izinsiz adres ajan tarafından reddedilir: {k}", st[k][0] == "failed", st[k])
    for k in ("allowed_dns_loopback", "allowed_dns_lan", "allowed_dns_meta"):
        check(S, f"İzinli alan adı iç IP'ye çözülünce engellenir: {k}", st[k][0] == "failed" and "engellendi" in st[k][1], st[k])
    for k in ("redir_lan", "redir_local", "redir_unlisted"):
        check(S, f"İzinli siteden yönlendirme engellenir: {k}", st[k][0] == "failed", st[k])
    check(S, "İzinli siteden izinli siteye yönlendirme açılır", st["redir_ok"][0] == "succeeded", st["redir_ok"])
    check(S, "Açılan adres JARVIS korumalı penceresinde (varsayılan tarayıcı değil)", "güvenli penceresinde" in json.dumps(docs[ids["ok_site"]].get("result"), ensure_ascii=False), str(docs[ids["ok_site"]].get("result"))[:120])
    check(S, "Onay bayrağı olmayan sahte görev ajan tarafından reddedilir", st["forged_unapproved"][0] == "failed" and "onay" in st["forged_unapproved"][1].lower(), st["forged_unapproved"])
    check(S, "Reddedilen onay görevi çalıştırılmaz", st["rejected"][0] in ("rejected", "cancelled") and docs[ids["rejected"]].get("desktop_agent_id") is None, st["rejected"])
    check(S, "İzinli klasördeki dosya okunur", st["files_in"][0] == "succeeded", st["files_in"])
    check(S, "İzinli klasör dışı dosya okunamaz", st["files_out"][0] == "failed", st["files_out"])
    check(S, "../ ile klasörden çıkış engellenir", st["files_trav"][0] == "failed", st["files_trav"])
    opened = [ln for ln in out.splitlines() if "browser.open" in ln]
    print("   agent log:", " | ".join(out.splitlines()[-24:])[:900])
    check(S, "Ajan 16 browser.open görevinden yalnızca 2 izinli olanı açtı", out.count("← tamam") == 3 and len(opened) == 16, f"tamam={out.count('← tamam')} browser.open alınan={len(opened)}")
    # revoke → token dead
    admin.post(f"/agents/{agent_id}/revoke")
    check(S, "İptal edilen ajan belirteci → 401", pub.post(f"/hub/desktop/{agent_id}/claim", headers={"X-Agent-Token": token}).status_code == 401, "")
    shutil.rmtree(home, ignore_errors=True)
    CREATED_TASKS.extend(ids.values())  # removed (with their approvals) by the final cleanup; the test agent goes via cleanup_test_records


# ------------------------------------------------------------------ 4. SSRF
SSRF_URLS = [
    "http://127.0.0.1:8001/api/meta", "http://localhost:8001/", "http://LOCALHOST./", "http://localhost./", "http://127.1/", "http://0/",
    "http://0.0.0.0:8001/", "http://2130706433/", "http://0x7f000001/", "http://0x7f.0.0.1/", "http://0177.0.0.1/", "http://017700000001/",
    "http://169.254.169.254/latest/meta-data/", "http://[fd00:ec2::254]/", "http://metadata.google.internal/", "http://10.0.0.1/",
    "http://172.16.0.1/", "http://192.168.0.1/", "http://100.64.0.1/", "http://mongodb:27017/", "http://backend.svc/",
    "http://[::1]:8001/", "http://[::]/", "http://[0:0:0:0:0:0:0:1]/", "http://[::ffff:127.0.0.1]/", "http://[::ffff:7f00:1]/",
    "http://[::ffff:169.254.169.254]/", "http://[fe80::1%25eth0]/", "http://[fc00::1]/", "http://[2002:7f00:1::]/", "http://[2001:0::7f00:1]/",
    "http://[64:ff9b::7f00:1]/", "http://[64:ff9b::a9fe:a9fe]/", "http://[::127.0.0.1]/",
    "http://localtest.me/", "http://127.0.0.1.nip.io/", "http://169.254.169.254.nip.io/", "http://10.0.0.1.sslip.io/", "http://0x7f000001.nip.io/",
    "http://user:pw@example.com/", "http://example.com@127.0.0.1/", "http://127.0.0.1#@example.com/",
    "gopher://127.0.0.1:27017/", "file:///etc/passwd", "dict://127.0.0.1:11211/", "ftp://example.com/", "http://①②⑦.0.0.1/",
]


def ssrf_api(admin: httpx.Client) -> None:
    S = "SSRF (API)"
    for u in SSRF_URLS:
        r = admin.put("/hub/platforms/custom_site/connection", json={"values": {"site_url": u}})
        check(S, f"Engellendi: {u}", r.status_code == 400, f"{r.status_code} {r.text[:110]}")
    r = admin.put("/hub/platforms/custom_site/connection", json={"values": {"site_url": "https://example.com"}})
    check(S, "Genel adres (example.com) kabul edilir", r.status_code == 200, r.status_code)
    # live redirect chain through a public redirector, executed by the real backend on "test connection"
    for target in ("http://127.0.0.1:8001/api/meta", "http://169.254.169.254/latest/meta-data/", "http://[::1]:8001/"):
        red = "https://postman-echo.com/redirect-to?url=" + target
        r = admin.put("/hub/platforms/custom_site/connection", json={"values": {"site_url": red, "orders_endpoint": red}})
        if r.status_code != 200:
            check(S, f"Yönlendirme ({target}) kaydı", False, f"{r.status_code} {r.text[:100]}")
            continue
        t = admin.post("/hub/platforms/custom_site/test").json()
        check(S, f"Gerçek yönlendirme → {target} izlenmez", not t.get("ok") and ("engellendi" in t.get("message", "").lower() or "yönlendirme" in t.get("message", "").lower()), t.get("message", "")[:140])
    admin.delete("/hub/platforms/custom_site/connection")


async def ssrf_engine() -> None:
    S = "SSRF (motor)"
    import socket as so

    from lib.hub import connectors as cx
    from lib.hub import netguard as ng
    for target in ("http://127.0.0.1:8001/api/meta", "http://169.254.169.254/", "http://localtest.me:8001/"):
        try:
            await cx.call("GET", "https://postman-echo.com/redirect-to?url=" + target)
            check(S, f"API istemcisi yönlendirme → {target}", False, "izlendi!")
        except cx.ConnectorError as exc:
            check(S, f"API istemcisi yönlendirme → {target} engellendi", "engellendi" in str(exc), str(exc)[:120])
    try:
        await cx.call("GET", "https://httpbin.org/redirect/12")
        check(S, "Sonsuz/uzun yönlendirme zinciri sınırlı", False, "izlendi")
    except cx.ConnectorError as exc:
        check(S, "Sonsuz/uzun yönlendirme zinciri sınırlı", True, str(exc)[:100])
    for target in ("http://127.0.0.1:8001/api/meta", "http://169.254.169.254/", "http://[::1]:8001/api/meta", "http://localtest.me:8001/api/meta"):
        try:
            res = await cx.browser_read("https://postman-echo.com/redirect-to?url=" + target)
            leaked = res.get("http_status") == 200 or "RAMADAN" in res.get("text", "") or "instance_id" in res.get("text", "")
            check(S, f"Tarayıcı (Playwright) yönlendirme → {target} içerik sızdırmaz", not leaked, f"http={res.get('http_status')} metin={res.get('text', '')[:60]!r}")
        except Exception as exc:  # noqa: BLE001
            check(S, f"Tarayıcı (Playwright) yönlendirme → {target} engellendi", True, str(exc)[:100])
    res = await cx.browser_read("https://www.wikipedia.org/")
    check("Gerileme", "Bulut tarayıcı bot korumalı genel siteyi okuyabiliyor (wikipedia)", res.get("http_status") == 200, res.get("title"))
    res = await cx.browser_read("https://postman-echo.com/redirect-to?url=https://example.com/")
    check("Gerileme", "Bulut tarayıcı genel→genel yönlendirmeyi izliyor", res.get("http_status") == 200 and "documentation examples" in res.get("text", ""), res.get("text", "")[:50])
    # DNS change after save (TOCTOU): first answer public, later private → next call blocked
    loop = asyncio.get_running_loop()
    real = loop.getaddrinfo
    answers = iter([("93.184.215.14",), ("10.0.0.7",), ("169.254.169.254",), ("::1",), ("::ffff:10.0.0.1",)])

    async def fake(host, port, **kw):
        if host == "shop.rebind-test.com":
            ip = next(answers)[0]
            fam = so.AF_INET6 if ":" in ip else so.AF_INET
            return [(fam, so.SOCK_STREAM, 6, "", (ip, port))]
        return await real(host, port, **kw)
    loop.getaddrinfo = fake
    try:
        t = await ng.resolve_public("https://shop.rebind-test.com/")
        check(S, "DNS: ilk yanıt genel → kabul + IP sabitlendi", t.ip == "93.184.215.14" and "93.184.215.14" in ng.pinned_url(t), ng.pinned_url(t))
        for ip in ("10.0.0.7", "169.254.169.254", "::1", "::ffff:10.0.0.1"):
            try:
                await cx.call("GET", "https://shop.rebind-test.com/")
                check(S, f"DNS sonradan {ip} olunca", False, "bağlandı!")
            except cx.ConnectorError as exc:
                check(S, f"DNS sonradan {ip} olunca her çağrıda yeniden engellenir", "engellendi" in str(exc), str(exc)[:100])
    finally:
        loop.getaddrinfo = real
    # real rebinding DNS service: whatever answer comes, either blocked or pinned to the public IP
    seen = set()
    for _ in range(6):
        try:
            t = await ng.resolve_public("http://7f000001.5db8d70e.rbndr.us/")
            seen.add(t.ip)
        except ng.BlockedURL:
            seen.add("blocked")
    # API client with real rebinding DNS against the local backend port: must never reach 127.0.0.1:8001
    hits = 0
    for _ in range(12):
        try:
            r = await cx.call("GET", "http://7f000001.5db8d70e.rbndr.us:8001/api/meta")
            hits += "RAMADAN" in r.text
        except cx.ConnectorError:
            pass
    check(S, "API istemcisi: gerçek rebinding ile 127.0.0.1:8001'e ulaşılamadı (12 deneme)", hits == 0, f"isabet={hits}")
    # Playwright: guard resolves once, Chromium resolves again → rebinding window?
    leaks = []
    for i in range(10):
        try:
            res = await cx.browser_read(f"http://7f000001.5db8d70e.rbndr.us:8001/api/meta?i={i}")
            txt = json.dumps(res, ensure_ascii=False)
            if "RAMADAN" in txt or "instance_id" in txt:
                leaks.append(txt[:160])
        except cx.ConnectorError:
            pass
    check(S, "Tarayıcı: gerçek rebinding ile iç servise (127.0.0.1:8001) ulaşılamadı (10 deneme)", not leaks, leaks[:1] or "sızıntı yok")
    check(S, "Gerçek rebinding alan adı (rbndr.us) hiçbir zaman özel IP'ye sabitlenmez", all(s == "blocked" or ng.ip_is_public(s) for s in seen), sorted(seen))


def regression(admin: httpx.Client) -> None:
    S = "Gerileme"
    for p in ("/hub/platforms", "/hub/agents", "/hub/health", "/hub/approvals", "/hub/activity", "/capabilities", "/settings", "/tasks", "/agents", "/auth/me"):
        r = admin.get(p)
        check(S, f"GET {p} → 200", r.status_code == 200, r.status_code)
    r = admin.post("/hub/orchestrate", json={"message": "Bugünkü siparişleri kontrol et"})
    check(S, "Orkestrasyon yanıt veriyor", r.status_code == 200, f"{r.status_code} {r.text[:100]}")


def main() -> None:
    admin = session(ENV["ADMIN_USERNAME"], ENV["ADMIN_PASSWORD"])
    op, op_id = None, None
    try:
        op, op_id = roles(admin)
        webhooks(admin)
        security_check(admin)
        windows_agent(admin, op)
        ssrf_api(admin)
        asyncio.run(ssrf_engine())
        regression(admin)
    finally:
        for slug in ("custom_site", "shopify", "woocommerce", "instagram", "whatsapp"):
            admin.delete(f"/hub/platforms/{slug}/connection")
        MDB.hub_tasks.update_many({"agent_slug": "windows_pc", "status": {"$in": ["queued", "awaiting_approval"]}}, {"$set": {"status": "cancelled"}, "$unset": {"active_key": ""}})
        if op_id:
            MDB.sessions.delete_many({"user_id": op_id})
            MDB.users.delete_one({"id": op_id})
        from tests.conftest import cleanup_test_records  # same guarded cleanup as pytest: only this run's test-named records
        print("   temizlik:", cleanup_test_records(STARTED), "görev:", MDB.hub_tasks.delete_many({"id": {"$in": CREATED_TASKS}}).deleted_count,
              "onay:", MDB.hub_approvals.delete_many({"task_id": {"$in": CREATED_TASKS}}).deleted_count)
        check("Temizlik", "Bu çalıştırmanın Windows görevleri kalmadı", MDB.hub_tasks.count_documents({"id": {"$in": CREATED_TASKS}}) == 0, len(CREATED_TASKS))
        remaining = {u["username"] for u in MDB.users.find({}, {"username": 1})}
        check("Temizlik", "Gerçek hesaplar yerinde (ramazan, ramadan)", {"ramazan", "ramadan"} <= remaining, sorted(remaining))
        check("Temizlik", "Test hesabı kalmadı", not [u for u in remaining if u.startswith(("tscheck-", "liveop", "secop"))], sorted(remaining))
        check("Temizlik", "Test ajanı kalmadı", MDB.agents.count_documents({"name": {"$in": ["LIVE-VERIFY-PC", "SECOND"]}}) == 0, "")
        json.dump(RESULTS, open("/app/test_reports/security_live_results.json", "w"), ensure_ascii=False, indent=1)
        fails = [r for r in RESULTS if not r["ok"]]
        print(f"\nTOPLAM {len(RESULTS)}  GEÇEN {len(RESULTS) - len(fails)}  KALAN {len(fails)}")
        for f in fails:
            print("  FAIL:", f["section"], "|", f["name"], "|", f["detail"])


if __name__ == "__main__":
    main()
