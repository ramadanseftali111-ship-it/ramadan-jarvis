"""App Hub security tests: SSRF guard (unit + live API), mandatory webhook signatures, Windows URL opening gated by
approval/allow-list, operator least privilege. Live tests hit the supervisor-managed backend (see conftest)."""

import base64
import hashlib
import hmac
import importlib.util
import os
import socket
import sys
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest

from lib.hub import connectors as cx
from lib.hub import netguard as ng
from routers.hub import _signature_ok, _webhook_secret
from tests.conftest import api_url, login_headers

pytestmark = pytest.mark.filterwarnings("ignore::DeprecationWarning")


# ---------- netguard unit ----------
@pytest.mark.parametrize("ip", ["127.0.0.1", "10.1.2.3", "172.16.0.9", "192.168.1.1", "169.254.169.254", "100.64.0.1", "0.0.0.0", "224.0.0.1",
                                "::1", "fe80::1", "fd00::1", "::ffff:127.0.0.1", "::ffff:10.0.0.1", "2002:7f00:1::1", "fd00:ec2::254"])
def test_private_ips_are_blocked(ip):
    assert ng.ip_is_public(ip) is False


@pytest.mark.parametrize("ip", ["93.184.215.14", "8.8.8.8", "2606:4700:4700::1111"])
def test_public_ips_allowed(ip):
    assert ng.ip_is_public(ip) is True


@pytest.mark.parametrize("url", ["ftp://example.com/", "file:///etc/passwd", "http://user:pw@example.com/", "http://localhost/",
                                 "http://metadata.google.internal/", "http://api.svc/", "http://2130706433/", "http://127.0.0.1/", "http://[::1]/", "http:///nohost"])
async def test_resolve_rejects_internal_urls(url):
    with pytest.raises(ng.BlockedURL):
        await ng.resolve_public(url)


async def test_dns_answer_with_private_ip_is_blocked(monkeypatch):
    """DNS rebinding / split answers: any private address in the answer blocks the name."""
    async def fake(host, port, **kw):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.215.14", port)), (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.7", port))]
    monkeypatch.setattr(ng.asyncio.get_running_loop(), "getaddrinfo", fake)
    with pytest.raises(ng.BlockedURL, match="10.0.0.7"):
        await ng.resolve_public("https://rebind.example.com/x")


async def test_pinned_url_keeps_host_for_sni():
    t = ng.SafeTarget("https://shop.example.com:8443/a?b=1", "https", "shop.example.com", 8443, "93.184.215.14")
    assert ng.pinned_url(t) == "https://93.184.215.14:8443/a?b=1"
    assert ng.host_header(t) == "shop.example.com:8443"


class _Redirect(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        self.send_response(302)
        self.send_header("Location", "http://127.0.0.1:8001/api/meta" if self.path == "/to-internal" else "http://169.254.169.254/latest/")
        self.end_headers()


async def test_redirect_to_internal_is_blocked(monkeypatch):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _Redirect)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    port = srv.server_address[1]
    monkeypatch.setenv("HUB_NETGUARD_TEST_ALLOW", f"127.0.0.1:{port}")  # only the redirecting test server itself
    try:
        for path in ("/to-internal", "/to-metadata"):
            with pytest.raises(cx.ConnectorError, match="engellendi"):
                await cx.call("GET", f"http://127.0.0.1:{port}{path}")
    finally:
        srv.shutdown()


async def test_public_https_still_works_with_pinning():
    res = await cx.call("GET", "https://example.com/")
    assert res.status_code == 200


async def test_browser_refuses_internal_url():
    with pytest.raises(cx.ConnectorError):
        await cx.browser_read("http://127.0.0.1:8001/api/meta")
    with pytest.raises(cx.ConnectorError):
        await cx.browser_inspect("http://169.254.169.254/")


async def test_browser_does_not_follow_redirect_to_internal(monkeypatch):
    """page.route never sees redirect hops Chromium follows itself; GuardProxy must stop them (found in live audit)."""
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _Redirect)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    port = srv.server_address[1]
    monkeypatch.setenv("HUB_NETGUARD_TEST_ALLOW", f"127.0.0.1:{port}")
    try:
        for path in ("/to-internal", "/to-metadata"):
            try:
                res = await cx.browser_read(f"http://127.0.0.1:{port}{path}")
            except Exception:  # noqa: BLE001 — blocked/aborted navigation is also a pass
                continue
            assert res["http_status"] != 200 and "RAMADAN" not in res["text"] and "instance_id" not in res["text"]
    finally:
        srv.shutdown()


async def test_guard_proxy_refuses_internal_connect():
    async with ng.GuardProxy() as gp:
        for target in (b"CONNECT 127.0.0.1:8001 HTTP/1.1\r\n\r\n", b"GET http://127.0.0.1:8001/api/meta HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n",
                       b"CONNECT [::1]:8001 HTTP/1.1\r\n\r\n", b"CONNECT 169.254.169.254:80 HTTP/1.1\r\n\r\n"):
            r, w = await ng.asyncio.open_connection("127.0.0.1", gp.port)
            w.write(target)
            await w.drain()
            assert (await r.read(200)).startswith(b"HTTP/1.1 403")
            w.close()


async def test_dns_change_after_save_is_rechecked_on_every_call(monkeypatch):
    answers = iter(["93.184.215.14", "10.0.0.7"])

    async def fake(host, port, **kw):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (next(answers), port))]
    monkeypatch.setattr(ng.asyncio.get_running_loop(), "getaddrinfo", fake)
    assert (await ng.resolve_public("https://shop.example.com/")).ip == "93.184.215.14"
    with pytest.raises(cx.ConnectorError, match="10.0.0.7"):
        await cx.call("GET", "https://shop.example.com/")


# ---------- webhook signature unit ----------
def test_webhook_secret_mapping_and_signatures():
    assert _webhook_secret("whatsapp", {"client_secret": "x"}) == ""  # WhatsApp needs the Meta app secret
    assert _webhook_secret("instagram", {"client_secret": "s"}) == "s"
    body = b'{"a":1}'
    sig = base64.b64encode(hmac.new(b"k", body, hashlib.sha256).digest()).decode()
    assert _signature_ok("shopify", body, {"x-shopify-hmac-sha256": sig}, "k")
    assert not _signature_ok("shopify", body, {"x-shopify-hmac-sha256": sig}, "other")
    assert not _signature_ok("shopify", body, {}, "")
    meta = "sha256=" + hmac.new(b"k", body, hashlib.sha256).hexdigest()
    assert _signature_ok("whatsapp", body, {"x-hub-signature-256": meta}, "k")


# ---------- Windows agent: NetGuard is never bypassed by the allow-list ----------
def test_agent_and_backend_netguard_agree():
    a = _agent()
    for ip in ["127.0.0.1", "10.1.2.3", "172.16.0.9", "192.168.1.1", "169.254.169.254", "100.64.0.1", "0.0.0.0", "::1", "fe80::1", "fd00::1",
               "::ffff:127.0.0.1", "2002:7f00:1::1", "fd00:ec2::254", "64:ff9b::7f00:1", "93.184.215.14", "8.8.8.8", "2606:4700:4700::1111"]:
        assert a.ip_is_public(ip) == ng.ip_is_public(ip), ip
    assert a.BLOCKED_NAMES >= ng.BLOCKED_NAMES and set(a.BLOCKED_SUFFIXES) >= set(ng.BLOCKED_SUFFIXES)


def test_allow_listed_domain_resolving_to_private_ip_is_blocked(monkeypatch):
    a = _agent()
    cfg = {"allowed_sites": ["shop-jarvis-test.com"]}
    answers = {"n": 0}

    def fake(host, port, **kw):  # first public, then the DNS record is changed to the LAN
        answers["n"] += 1
        ip = "93.184.215.14" if answers["n"] == 1 else "192.168.1.10"
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port))]
    monkeypatch.setattr(a.socket, "getaddrinfo", fake)
    assert a.resolve_public("https://shop-jarvis-test.com/")[3] == "93.184.215.14"
    with pytest.raises(PermissionError, match="192.168.1.10"):
        a.op_browser_open(cfg, {"url": "https://shop-jarvis-test.com/"}, approved=True, spawn=False)
    monkeypatch.setattr(a.socket, "getaddrinfo", lambda h, p, **kw: [(socket.AF_INET6, socket.SOCK_STREAM, 6, "", ("::ffff:10.0.0.1", p, 0, 0))])
    with pytest.raises(PermissionError):
        a.resolve_public("https://shop-jarvis-test.com/")


def test_allow_listed_site_redirect_must_stay_public_and_allowed():
    a = _agent()
    cfg = {"allowed_sites": ["postman-echo.com"]}
    base = "https://postman-echo.com/redirect-to?url="
    for target in ("http://127.0.0.1:8001/api/meta", "http://192.168.1.1/", "https://www.iana.org/"):
        with pytest.raises(PermissionError):
            a.check_redirects(cfg, base + target)
    assert a.check_redirects(cfg, base + "https://postman-echo.com/get") == "https://postman-echo.com/get"


class _Probe(BaseHTTPRequestHandler):
    hits: list = []

    def log_message(self, *a):
        pass

    def do_GET(self):
        _Probe.hits.append(self.path)
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"INTERNAL-SECRET")


PROBE_JS = """async (u) => {
  try { await fetch(u + 'nocors', {mode: 'no-cors'}) } catch (e) {}
  try { await fetch(u + 'cors') } catch (e) {}
  await new Promise(res => { const i = new Image(); i.onload = i.onerror = res; i.src = u + 'img' });
  await new Promise(res => { const w = new WebSocket(u.replace('http', 'ws') + 'ws'); w.onopen = w.onerror = res; setTimeout(res, 3000) }); }"""


@pytest.mark.parametrize("side", ["agent", "backend"])
async def test_browser_proxy_no_request_reaches_local_service(side):
    """Decisive measure (live audit): a local service counts every request that actually reaches it — redirect hop,
    direct navigation, no-cors/cors fetch, image, WebSocket. With GuardProxy: zero hits. Control without proxy: hits."""
    from playwright.async_api import async_playwright
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _Probe)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}/"
    _Probe.hits = []
    a = _agent()
    try:
        async with async_playwright() as p:
            if side == "agent":
                ctx = a.GuardProxy().__enter__()
                launch, guard = ctx.launch_args(), None
            else:
                ctx = await ng.GuardProxy().__aenter__()
                launch, guard = ctx.launch_args(), cx.guard_browser
            b = await p.chromium.launch(**launch)
            page = await b.new_page()
            if guard:
                await guard(page)
            await page.goto("https://postman-echo.com/redirect-to?url=" + base + "redirect")
            try:
                await page.goto(base + "direct")
            except Exception:  # noqa: BLE001
                pass
            page = await b.new_page()
            if guard:
                await guard(page)
            await page.goto("https://example.com/")
            await page.evaluate(PROBE_JS, base)
            await b.close()
            assert _Probe.hits == [], _Probe.hits
            b = await p.chromium.launch()  # control: the probe really detects requests when nothing guards them
            page = await b.new_page()
            await page.goto("https://example.com/")
            await page.evaluate(PROBE_JS, base)
            await b.close()
            assert len(_Probe.hits) >= 3
    finally:
        srv.shutdown()


def test_agent_browser_open_fails_closed_without_playwright(monkeypatch):
    a = _agent()
    monkeypatch.setitem(sys.modules, "playwright", None)
    with pytest.raises(PermissionError, match="Playwright"):
        a.op_browser_open({"allowed_sites": ["example.com"]}, {"url": "https://example.com/"}, approved=True, spawn=False)


def test_agent_files_symlink_and_traversal_escape(tmp_path):
    a = _agent()
    allowed, outside = tmp_path / "izinli", tmp_path / "disari"
    allowed.mkdir(), outside.mkdir()
    (outside / "gizli.txt").write_text("x" * 12345)
    (allowed / "not.txt").write_text("merhaba")
    try:
        os.symlink(outside / "gizli.txt", allowed / "link.txt")
        os.symlink(outside, allowed / "linkdir")
    except (OSError, NotImplementedError) as e:
        pytest.skip(f"symlink not available on this environment: {e}")
    cfg = {"allowed_dirs": [str(allowed)]}
    assert a.op_files_read(cfg, {"path": str(allowed / "not.txt")})["text"] == "merhaba"
    for bad in (allowed / "link.txt", allowed / "linkdir" / "gizli.txt", allowed / ".." / "disari" / "gizli.txt", "\\\\?\\C:\\x", str(allowed / "not.txt") + ":ads"):
        with pytest.raises(PermissionError):
            a.op_files_read(cfg, {"path": str(bad)})
    listing = {f["name"]: f for f in a.op_files_list(cfg, {"path": str(allowed)})["files"]}
    assert listing["link.txt"]["link"] and listing["link.txt"]["size"] is None and not listing["linkdir"]["dir"]


# ---------- Windows agent URL policy (agent side) ----------
def _agent():
    repo_agent = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "desktop", "agent", "jarvis_agent.py"))
    path = repo_agent if os.path.exists(repo_agent) else "/app/desktop/agent/jarvis_agent.py"
    spec = importlib.util.spec_from_file_location("jarvis_agent", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_windows_agent_browser_open_requires_approval_and_allow_list():
    a = _agent()
    cfg = {"allowed_sites": ["trendyol.com"]}
    with pytest.raises(PermissionError):
        a.op_browser_open(cfg, {"url": "https://partner.trendyol.com"}, approved=False, spawn=False)
    with pytest.raises(PermissionError):
        a.op_browser_open(cfg, {"url": "https://evil.example.com"}, approved=True, spawn=False)
    for bad in ("http://192.168.1.1/", "http://localhost:8080/", "http://router.lan/"):
        with pytest.raises(PermissionError):
            a.site_allowed(cfg, bad)
    assert a.site_allowed(cfg, "https://partner.trendyol.com/orders")
    assert not a.site_allowed(cfg, "https://trendyol.com.evil.io/")


def test_netguard_test_allow_ignored_outside_pytest(monkeypatch):
    monkeypatch.setenv("HUB_NETGUARD_TEST_ALLOW", "127.0.0.1:8001")
    assert ng._test_allow() == {"127.0.0.1:8001"}  # inside a test: honoured (audit harness)
    monkeypatch.delenv("PYTEST_CURRENT_TEST")
    assert ng._test_allow() == set() and ng.test_allow_env_set()  # served app: ignored even when set


def test_cleanup_never_touches_real_accounts():
    from datetime import datetime, timedelta, timezone

    from tests.conftest import TEST_USER_RE, is_test_user, protected_usernames
    since = datetime.now(timezone.utc)
    new, old = since + timedelta(seconds=5), since - timedelta(days=1)
    assert {"ramazan", "ramadan"} <= protected_usernames()
    assert not any(TEST_USER_RE.match(u) for u in ("ramazan", "ramadan", "admin", "operator", "ali", "opera", "ghostwriter".upper()))
    assert not is_test_user({"username": "ramazan", "created_at": new}, since)  # protected by name even if "new"
    assert not is_test_user({"username": "ramadan", "created_at": new}, since)
    assert not is_test_user({"username": "tscheck-old", "created_at": old}, since)  # created before the session
    assert not is_test_user({"username": "ayse", "created_at": new}, since)  # real-looking name
    assert is_test_user({"username": "tscheck-pwchange-1a2b3c4d", "created_at": new}, since)
    assert is_test_user({"username": "op1234abcd", "created_at": new}, since)


def test_security_check_endpoint(admin):
    d = httpx.get(api_url("/hub/security-check"), headers=admin).json()
    assert d["netguard_test_allow_env"] is False and d["netguard_test_allow_effective"] is False
    assert d["browser_engine"] == "ready" and {w["slug"] for w in d["webhooks"]} >= {"shopify", "woocommerce", "custom_site", "instagram"}
    assert httpx.get(api_url("/hub/security-check")).status_code == 401


# ---------- live API ----------
def _live_server_available() -> bool:
    url = api_url("/health")
    try:
        r = httpx.get(url, timeout=2.0)
        return r.status_code < 500
    except Exception:
        return False


@pytest.fixture
def admin():
    if not _live_server_available():
        pytest.skip(f"live backend not available at {api_url('')} (set BACKEND_URL or start isolated server)")
    username = os.environ.get("ADMIN_USERNAME", "ramazan")
    password = os.environ.get("ADMIN_PASSWORD")
    if not password:
        pytest.skip("ADMIN_PASSWORD not set for live API tests")
    try:
        return login_headers(username, password)
    except Exception as e:
        pytest.skip(f"live backend auth unavailable: {e}")


@pytest.fixture
def operator(admin):
    name, pw = f"secop{uuid.uuid4().hex[:6]}", f"Sec-Op-{uuid.uuid4().hex[:10]}"
    r = httpx.post(api_url("/users"), headers=admin, json={"username": name, "password": pw, "role": "operator"})
    assert r.status_code == 201, r.text
    yield login_headers(name, pw)
    # SQLite migration: cleanup is handled by the SQLite repository test isolation.


@pytest.mark.parametrize("url", ["http://127.0.0.1:8001/api/meta", "http://169.254.169.254/latest/meta-data/", "http://localhost:27017/", "http://[::1]/", "http://10.0.0.5/"])
def test_api_rejects_internal_connection_urls(admin, url):
    r = httpx.put(api_url("/hub/platforms/rest_api/connection"), headers=admin, json={"values": {"base_url": url}})
    assert r.status_code == 400 and "engellendi" in r.json()["detail"]


def test_unsigned_webhook_rejected_when_no_secret(admin):
    d = httpx.post(api_url("/hub/platforms/shopify/webhook"), headers=admin).json()
    try:
        path = d["webhook_url"].split("/api", 1)[1]
        assert httpx.post(api_url(path), json={"id": 1}, headers={"x-shopify-topic": "orders/create"}).status_code == 401
    finally:
        httpx.delete(api_url("/hub/platforms/shopify/connection"), headers=admin)


def _custom_sig(secret: str, body: bytes, ts: str, ev: str) -> dict:
    sig = hmac.new(secret.encode(), f"{ts}.{ev}.".encode() + body, hashlib.sha256).hexdigest()
    return {"content-type": "application/json", "x-jarvis-timestamp": ts, "x-jarvis-event-id": ev, "x-jarvis-signature": sig}


@pytest.fixture
def custom_hook(admin):
    secret = "whs-" + uuid.uuid4().hex
    httpx.put(api_url("/hub/platforms/custom_site/connection"), headers=admin, json={"values": {"site_url": "https://example.com", "webhook_secret": secret}})
    d = httpx.post(api_url("/hub/platforms/custom_site/webhook"), headers=admin).json()
    yield api_url(d["webhook_url"].split("/api", 1)[1]), secret
    httpx.delete(api_url("/hub/platforms/custom_site/connection"), headers=admin)


async def test_concurrent_webhook_replay_processed_once(custom_hook):
    """Replay guard must be atomic: a burst of identical signed deliveries is processed exactly once (found in live audit)."""
    import asyncio
    import time as _t
    url, secret = custom_hook
    body = ('{"topic":"ping","id":"%s"}' % uuid.uuid4().hex).encode()
    h = _custom_sig(secret, body, str(int(_t.time())), uuid.uuid4().hex)
    async with httpx.AsyncClient(timeout=30) as ac:
        rs = await asyncio.gather(*[ac.post(url, content=body, headers=h) for _ in range(8)])
    assert all(r.status_code == 202 for r in rs)
    assert sum(1 for r in rs if not r.json().get("duplicate")) == 1


def test_custom_webhook_event_id_and_timestamp(custom_hook):
    import time as _t
    url, secret = custom_hook
    now = int(_t.time())
    body = ('{"topic":"ping","n":"%s"}' % uuid.uuid4().hex).encode()
    ev = uuid.uuid4().hex
    ok = _custom_sig(secret, body, str(now), ev)
    assert httpx.post(url, content=body, headers={k: v for k, v in ok.items() if k != "x-jarvis-event-id"}).status_code == 401  # id is signed
    assert httpx.post(url, content=body, headers={**_custom_sig(secret, body, str(now), ""), "x-jarvis-event-id": ""}).status_code == 400  # id required
    assert httpx.post(url, content=body, headers=_custom_sig(secret, body, "", ev)).status_code == 400  # time required
    assert httpx.post(url, content=body, headers=_custom_sig(secret, body, str(now - 600), ev)).status_code == 401  # > 5 min old
    assert httpx.post(url, content=body, headers=_custom_sig(secret, body, str(now + 900), ev)).status_code == 401  # future
    assert httpx.post(url, content=body, headers={**ok, "x-jarvis-timestamp": str(now + 1)}).status_code == 401  # time is signed
    r = httpx.post(url, content=body, headers=ok)
    assert r.status_code == 202 and not r.json().get("duplicate")
    body2 = body.replace(b"ping", b"pong")
    assert httpx.post(url, content=body2, headers=_custom_sig(secret, body2, str(now), ev)).json()["duplicate"]  # same event id, new body
    assert httpx.post(url, content=body, headers=_custom_sig(secret, body, str(now), uuid.uuid4().hex)).json()["duplicate"]  # same body, new id


def test_webhook_guard_rules_per_platform():
    from datetime import timedelta

    from lib.hub import webhook_guard as wg
    from models.core import utcnow
    old, fresh = utcnow() - timedelta(days=4), utcnow()
    iso = lambda d: d.isoformat().replace("+00:00", "Z")  # noqa: E731
    with pytest.raises(wg.Rejected):  # Shopify without webhook id
        wg.check("shopify", {"x-shopify-triggered-at": iso(fresh)}, {}, "h")
    with pytest.raises(wg.Rejected, match="süresi geçmiş"):
        wg.check("shopify", {"x-shopify-webhook-id": "w1", "x-shopify-triggered-at": iso(old)}, {}, "h")
    assert wg.check("shopify", {"x-shopify-webhook-id": "w1", "x-shopify-triggered-at": iso(fresh)}, {}, "h") == ["shopify:body:h", "shopify:id:w1"]
    with pytest.raises(wg.Rejected, match="süresi geçmiş"):  # Woo: signed body date
        wg.check("woocommerce", {"x-wc-webhook-delivery-id": "d1", "x-wc-webhook-topic": "order.updated"}, {"date_modified_gmt": old.strftime("%Y-%m-%dT%H:%M:%S")}, "h")
    with pytest.raises(wg.Rejected):
        wg.check("woocommerce", {"x-wc-webhook-topic": "order.updated"}, {"date_modified_gmt": fresh.strftime("%Y-%m-%dT%H:%M:%S")}, "h")
    with pytest.raises(wg.Rejected, match="süresi geçmiş"):  # Meta: entry.time (s) in the signed body
        wg.check("instagram", {}, {"entry": [{"time": int(old.timestamp())}]}, "h")
    with pytest.raises(wg.Rejected, match="süresi geçmiş"):  # WhatsApp: message timestamp
        wg.check("whatsapp", {}, {"entry": [{"changes": [{"value": {"messages": [{"timestamp": str(int(old.timestamp()))}]}}]}]}, "h")
    with pytest.raises(wg.Rejected):
        wg.check("facebook", {}, {"entry": [{}]}, "h")  # no time at all
    assert wg.check("instagram", {}, {"entry": [{"time": int(fresh.timestamp() * 1000)}]}, "h") == ["instagram:body:h"]
    assert wg.SEEN_FOR.total_seconds() > max(wg.MAX_AGE.values())  # invariant: age limit always inside the replay window


def test_operator_least_privilege(admin, operator):
    httpx.post(api_url("/hub/platforms/shopify/webhook"), headers=admin)
    try:
        d = httpx.get(api_url("/hub/platforms/shopify"), headers=operator).json()
        assert d["webhook_url"] == "" and d["config"] == {} and d["secret_masks"] == {}
        assert httpx.get(api_url("/hub/platforms/shopify"), headers=admin).json()["webhook_url"]
    finally:
        httpx.delete(api_url("/hub/platforms/shopify/connection"), headers=admin)
    for op in ("customers.read", "orders.lookup"):
        assert httpx.post(api_url("/hub/tasks"), headers=operator, json={"agent_slug": "shopify", "op": op, "input": {}}).status_code == 403
    for op in ("files.read", "browser.open", "files.list"):
        assert httpx.post(api_url("/hub/tasks"), headers=operator, json={"agent_slug": "windows_pc", "op": op, "input": {"path": "C:/x", "url": "https://example.com"}}).status_code == 403
    for path in ("/hub/handoffs", "/hub/events", "/hub/agents/crm/memory", "/hub/runs"):
        assert httpx.get(api_url(path), headers=operator).status_code == 403
    ops = {o["key"]: o for a in httpx.get(api_url("/hub/agents"), headers=operator).json() for o in a["ops"]}
    assert ops["customers.read"]["admin_only"] and ops["browser.open"]["admin_only"] and ops["browser.open"]["approval"]
    assert not ops["orders.check"]["admin_only"]
