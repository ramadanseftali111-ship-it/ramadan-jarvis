"""RAMADAN J.A.R.V.I.S. — Windows masaüstü ajanı (bilgisayarınızda çalışır).

Kurulum (Windows, Python 3.11+):
    pip install httpx playwright && python -m playwright install chromium
    python jarvis_agent.py register --server https://SIZIN-JARVIS-ADRESINIZ --code=TEK-KULLANIMLIK-KOD --name "Ev PC"
    python jarvis_agent.py allow-dir "C:\\Users\\Ramadan\\Documents"
    python jarvis_agent.py allow-app notepad "C:\\Windows\\notepad.exe"
    python jarvis_agent.py allow-site partner.trendyol.com
    python jarvis_agent.py run

Güvenlik
- Sunucuya yalnızca giden HTTPS bağlantısı açar; bilgisayarda port dinlemez.
- Dosya erişimi yalnızca allow-dir ile verdiğiniz klasörlerle sınırlı; okuma ≤200 KB metin.
- Uygulama başlatma yalnızca allow-app listesindekiler ve yalnızca sunucuda onaylanmış görevler için.
- Tarayıcıda adres açma yalnızca onaylı görevlerde ve allow-site listesindeki alan adları (ve alt alan adları) için. İzin listesi NetGuard'ı
  asla devre dışı bırakmaz: DNS yanıtı iç ağ / localhost IP'si ise ya da yönlendirme izinsiz / iç adrese giderse açılmaz. Adres, varsayılan
  tarayıcıda değil, JARVIS'in NetGuard proxy'si arkasındaki ayrı penceresinde açılır (sayfa içi istekler, WebSocket ve yönlendirmeler dahil
  her bağlantı denetlenir). Playwright yoksa adres açılmaz (fail-closed).
- Panel okuma, JARVIS'e ait ayrı bir tarayıcı profilinde (bir kez giriş yaparsınız, oturum saklanır) görünür pencerede yapılır.
  CAPTCHA / MFA çıkarsa çözülmez: pencere açık kalır, 2 dakika boyunca sizin doğrulamanızı bekler; yoksa "yardım gerekiyor" bildirir.
"""

import argparse
import asyncio
import ipaddress
import json
import os
import platform
import re
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import httpx

VERSION = "1.0.0"
CONF = Path(os.environ.get("JARVIS_AGENT_HOME") or (Path(os.environ.get("APPDATA", Path.home())) / "jarvis-agent")) / "config.json"
CAPTCHA = re.compile(r"(recaptcha|hcaptcha|cf-turnstile|captcha|i'm not a robot|robot olmadığınızı)", re.I)
LOGIN = re.compile(r"(type=[\"']password[\"']|two-factor|2fa|doğrulama kodu|verification code)", re.I)


def load() -> dict:
    return json.loads(CONF.read_text("utf-8")) if CONF.exists() else {"allowed_dirs": [], "allowed_apps": {}}


def save(cfg: dict) -> None:
    CONF.parent.mkdir(parents=True, exist_ok=True)
    CONF.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), "utf-8")


def _bad_path(path: str) -> None:
    s = str(path)
    if "\x00" in s:
        raise PermissionError("Geçersiz yol")
    if s.startswith(("\\\\?\\", "\\\\.\\", "//?/", "//./")):  # Windows device / raw namespace: no normalisation, never allowed
        raise PermissionError("Aygıt / ham yol ad alanı kullanılamaz")
    rest = s[2:] if len(s) > 1 and s[1] == ":" else s  # skip the drive letter ("C:")
    if ":" in rest:  # NTFS alternate data streams (not.txt:gizli) and drive-relative tricks
        raise PermissionError("Alternatif veri akışı (ADS) yolları kullanılamaz")


def inside_allowed(cfg: dict, path: str) -> Path:
    _bad_path(path)
    p = Path(path).expanduser().resolve()  # resolves .., symlinks and junctions to the final target
    for root in cfg.get("allowed_dirs", []):
        r = Path(root).resolve()
        if p == r or r in p.parents:
            return p
    raise PermissionError(f"{p} izinli klasörlerin dışında")


def op_files_list(cfg: dict, inp: dict) -> dict:
    p = inside_allowed(cfg, inp.get("path") or (cfg.get("allowed_dirs") or [""])[0])
    items = []
    for c in sorted(p.iterdir())[:500]:
        st = c.lstat()  # never follow links: a link to an outside file must not reveal its size / date
        link = c.is_symlink() or bool(getattr(st, "st_file_attributes", 0) & 0x400)  # 0x400 = Windows reparse point (junction)
        items.append({"name": c.name, "dir": (not link) and c.is_dir(), "link": link, "size": None if link or c.is_dir() else st.st_size, "modified": int(st.st_mtime)})
    return {"path": str(p), "files": items}


def op_files_read(cfg: dict, inp: dict) -> dict:
    p = inside_allowed(cfg, inp["path"])
    if p.stat().st_size > 200_000:
        raise ValueError("Dosya 200 KB'tan büyük")
    return {"path": str(p), "text": p.read_text("utf-8", errors="replace")}


# ---------- NetGuard (agent side; same rules as backend/lib/hub/netguard.py — parity is tested) ----------
BLOCKED_NAMES = {"localhost", "localhost.localdomain", "ip6-localhost", "ip6-loopback", "metadata", "metadata.google.internal", "instance-data", "wpad"}
BLOCKED_SUFFIXES = (".localhost", ".local", ".internal", ".intranet", ".lan", ".home", ".corp", ".cluster.local", ".svc", ".home.arpa")
EXTRA_BLOCKED = [ipaddress.ip_network(n) for n in ("100.64.0.0/10", "192.0.0.0/24", "198.18.0.0/15", "fd00:ec2::/32")]
MAX_HOPS = 5


def ip_is_public(raw: str) -> bool:
    ip = ipaddress.ip_address(raw.split("%")[0])
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped:
            return ip_is_public(str(ip.ipv4_mapped))
        if ip.sixtofour:
            return ip_is_public(str(ip.sixtofour))
        if ip.teredo:
            return False
    if not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_unspecified:
        return False
    return not any(ip in n for n in EXTRA_BLOCKED if n.version == ip.version)


def _parse(url: str) -> tuple[str, str, int]:
    try:
        u = urlsplit(url.strip())
        port = u.port
    except ValueError as exc:
        raise PermissionError("Adres çözümlenemedi") from exc
    if u.scheme not in ("http", "https") or u.username or u.password or not u.hostname:
        raise ValueError("Geçerli bir http(s) adresi gerekli")
    return u.scheme, u.hostname.rstrip(".").lower(), port or (443 if u.scheme == "https" else 80)


def _host(url: str) -> str:
    """Name-level checks only (no DNS): used when saving an allow-site entry."""
    _s, h, _p = _parse(url)
    try:
        if not ip_is_public(h.strip("[]")):
            raise PermissionError("İç ağ / yerel adresler açılamaz")
    except ValueError:
        if h in BLOCKED_NAMES or h.endswith(BLOCKED_SUFFIXES) or "." not in h:
            raise PermissionError("İç ağ / yerel adresler açılamaz")
    return h


def resolve_public(url: str) -> tuple[str, str, int, str]:
    """(scheme, host, port, vetted ip). Every DNS answer must be public — the allow-list never overrides this."""
    scheme, h, port = _parse(url)
    _host(url)
    try:
        ips = [str(ipaddress.ip_address(h.strip("[]")))]
    except ValueError:
        try:
            ips = list(dict.fromkeys(i[4][0] for i in socket.getaddrinfo(h, port, type=socket.SOCK_STREAM)))
        except socket.gaierror as exc:
            raise PermissionError(f"Alan adı çözümlenemedi: {h}") from exc
    bad = [i for i in ips if not ip_is_public(i)]
    if not ips or bad:
        raise PermissionError(f"Özel / iç ağ adresine erişim engellendi ({h} → {bad[0] if bad else '?'})")
    return scheme, h, port, ips[0]


def check_redirects(cfg: dict, url: str) -> str:
    """Follows the redirect chain hop by hop on the vetted (pinned) IP; every hop must be public AND allow-listed."""
    for _n in range(MAX_HOPS + 1):
        if not site_allowed(cfg, url):
            raise PermissionError(f"{_host(url)} izinli siteler listesinde değil (yönlendirme dahil)")
        scheme, h, port, ip = resolve_public(url)
        u = urlsplit(url)
        target = u._replace(netloc=f"[{ip}]:{port}" if ":" in ip else f"{ip}:{port}").geturl()
        host_hdr = h if port == (443 if scheme == "https" else 80) else f"{h}:{port}"
        try:
            with httpx.Client(timeout=15, follow_redirects=False, trust_env=False) as c, \
                    c.stream("GET", target, headers={"Host": host_hdr, "User-Agent": f"JARVIS-Agent/{VERSION}"}, extensions={"sni_hostname": h} if scheme == "https" else {}) as r:
                loc = r.headers.get("location") if r.is_redirect else None
        except httpx.HTTPError as exc:
            raise PermissionError(f"{h} adresine güvenli bağlantı kurulamadı ({type(exc).__name__})") from exc
        if not loc:
            return url
        url = urljoin(url, loc)
    raise PermissionError("Çok fazla yönlendirme")


class GuardProxy:
    """Local forward proxy every JARVIS Chromium window is forced through (loopback included). Vets each connection
    (navigations, redirect hops, sub-resources, fetch/XHR, WebSockets) with resolve_public and dials the vetted IP, so a
    DNS change or redirect towards the LAN / localhost is refused; Chromium never resolves names itself."""

    def __enter__(self) -> "GuardProxy":
        self.loop = asyncio.new_event_loop()
        ready = threading.Event()

        def serve() -> None:
            asyncio.set_event_loop(self.loop)
            self.srv = self.loop.run_until_complete(asyncio.start_server(self._client, "127.0.0.1", 0))
            self.port = self.srv.sockets[0].getsockname()[1]
            ready.set()
            self.loop.run_forever()

        threading.Thread(target=serve, daemon=True).start()
        if not ready.wait(10):
            raise RuntimeError("NetGuard proxy başlatılamadı")
        return self

    def __exit__(self, *exc) -> None:
        self.loop.call_soon_threadsafe(self.loop.stop)

    def launch_args(self) -> dict:
        return {"proxy": {"server": f"http://127.0.0.1:{self.port}"}, "args": ["--proxy-bypass-list=<-loopback>"]}

    @staticmethod
    async def _pump(src, dst) -> None:
        try:
            while data := await asyncio.wait_for(src.read(65536), timeout=120):
                dst.write(data)
                await dst.drain()
        except (asyncio.TimeoutError, ConnectionError, OSError):
            pass
        finally:
            dst.close()

    async def _client(self, reader, writer) -> None:
        loop = asyncio.get_running_loop()
        try:
            head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=15)
            method, target, _v = head.split(b"\r\n", 1)[0].decode("latin-1").split(" ", 2)
            url = f"https://{target}/" if method == "CONNECT" else target
            _s, _h, port, ip = await loop.run_in_executor(None, resolve_public, url)
            up_r, up_w = await asyncio.wait_for(asyncio.open_connection(ip, port), timeout=8)
            if method == "CONNECT":
                writer.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
            else:
                u = urlsplit(target)
                lines = [ln for ln in head.split(b"\r\n")[1:] if ln and not ln.lower().startswith((b"proxy-connection:", b"connection:", b"keep-alive:"))]
                path = (u.path or "/") + (f"?{u.query}" if u.query else "")
                up_w.write(f"{method} {path} HTTP/1.1\r\n".encode() + b"\r\n".join([*lines, b"Connection: close"]) + b"\r\n\r\n")
            await writer.drain()
            await asyncio.gather(self._pump(reader, up_w), self._pump(up_r, writer))
        except Exception:  # noqa: BLE001 — blocked / unresolvable / malformed: the browser gets nothing
            try:
                writer.write(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
                await writer.drain()
            except Exception:  # noqa: BLE001
                pass
        finally:
            writer.close()


def _guard_page(page) -> None:
    """Non-web schemes (file:, chrome:, ftp: …) are aborted; http(s) is vetted by GuardProxy."""
    page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(("http://", "https://", "data:", "blob:")) else route.abort())


def site_allowed(cfg: dict, url: str) -> bool:
    h = _host(url)
    return any(h == s or h.endswith("." + s) for s in cfg.get("allowed_sites", []))


def _headless() -> bool:
    return os.environ.get("JARVIS_AGENT_HEADLESS") == "1"


def guarded_window(url: str, max_minutes: float | None = None) -> None:
    """Runs in its own process: a visible JARVIS Chromium window behind GuardProxy, open until you close it (≤30 min)."""
    from playwright.sync_api import sync_playwright
    with GuardProxy() as gp, sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(str(CONF.parent / "browser-window-profile"), headless=_headless(), **gp.launch_args())
        try:
            for pg in ctx.pages:
                _guard_page(pg)
            ctx.on("page", _guard_page)
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.goto(url, wait_until="domcontentloaded", timeout=30000)
            deadline = time.time() + 60 * (max_minutes if max_minutes is not None else float(os.environ.get("JARVIS_AGENT_WINDOW_MAX_MIN", "30")))
            while time.time() < deadline and ctx.pages:
                time.sleep(1)
        finally:
            ctx.close()


def op_browser_open(cfg: dict, inp: dict, approved: bool, spawn: bool = True) -> dict:
    if not approved:
        raise PermissionError("Adres açma onaysız çalıştırılamaz")
    url = str(inp.get("url", ""))
    if not site_allowed(cfg, url):
        raise PermissionError(f"{_host(url)} izinli siteler listesinde değil (allow-site ile ekleyin)")
    final = check_redirects(cfg, url)  # DNS + every redirect hop: public AND allow-listed
    try:
        import playwright  # noqa: F401
    except ImportError as exc:  # fail closed: the default browser is outside NetGuard, so it is never used
        raise PermissionError("Güvenli MERIS penceresi için Playwright gerekli (pip install playwright && python -m playwright install chromium)") from exc
    if spawn:
        flags = {"creationflags": 0x00000008 | 0x00000200} if os.name == "nt" else {"start_new_session": True}  # DETACHED_PROCESS | NEW_PROCESS_GROUP
        subprocess.Popen([sys.executable, os.path.abspath(__file__), "_window", final], close_fds=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **flags)
    return {"message": f"{final} MERIS güvenli penceresinde açıldı (NetGuard korumalı)", "url": final}


def op_app_open(cfg: dict, inp: dict, approved: bool) -> dict:
    if not approved:
        raise PermissionError("Uygulama başlatma onaysız çalıştırılamaz")
    name = str(inp.get("app", ""))
    path = cfg.get("allowed_apps", {}).get(name)
    if not path:
        raise PermissionError(f"'{name}' izin listesinde değil (allow-app ile ekleyin)")
    subprocess.Popen([path], close_fds=True)
    return {"message": f"{name} başlatıldı"}


class NeedsUser(Exception):
    pass


def op_panel_read(cfg: dict, url: str, report) -> dict:
    resolve_public(url)  # never browse internal / local addresses; GuardProxy re-checks every connection
    from playwright.sync_api import sync_playwright
    profile = str(CONF.parent / "browser-profile")
    with GuardProxy() as gp, sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(profile, headless=_headless(), **gp.launch_args())
        try:
            ctx.on("page", _guard_page)
            page = ctx.new_page()
            page.goto(url, wait_until="domcontentloaded", timeout=30000)
            deadline = time.time() + 120
            while CAPTCHA.search(page.content()) or LOGIN.search(page.content()):
                if time.time() > deadline:
                    raise NeedsUser(f"{url} giriş/CAPTCHA/MFA bekliyor; 2 dakika içinde doğrulanmadı")
                report(30, "Pencerede giriş / doğrulama bekleniyor (CAPTCHA çözülmez, sizi bekliyorum)")
                time.sleep(4)
            page.wait_for_timeout(1500)
            return {"url": page.url, "title": page.title(), "text": re.sub(r"\s+", " ", page.inner_text("body"))[:6000]}
        finally:
            ctx.close()


def run(cfg: dict) -> None:
    # Windows konsolları (ör. cp1254) Türkçe karakterleri veya "→" oku kodlayamayabilir.
    # Çökmek yerine değiştir; reconfigure desteklemeyen ortamlarda sessizce devam et.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass
    base = cfg["server"].rstrip("/") + f"/api/hub/desktop/{cfg['agent_id']}"
    h = {"X-Agent-Token": cfg["token"]}

    def _apply_token_renewal(response: httpx.Response) -> None:
        renewed = response.headers.get("X-Agent-Token-Renewed")
        if renewed:
            cfg["token"] = renewed
            h["X-Agent-Token"] = renewed
            save(cfg)
            print("  ↻ ajan belirteci yenilendi")

    print(f"MERIS Windows ajanı {VERSION} çalışıyor → {cfg['server']} (Ctrl+C ile durdur)")
    with httpx.Client(timeout=30) as c:
        while True:
            try:
                r = c.post(f"{base}/claim", headers=h)
                _apply_token_renewal(r)
                if r.status_code == 401:
                    sys.exit("Ajan belirteci geçersiz veya iptal edildi. Yeniden kayıt olun.")
                task = r.json().get("task") if r.status_code == 200 else None
                if not task:
                    time.sleep(3)
                    continue
                tid = task["id"]
                print(f"→ görev {task['op']} ({task['agent']})")

                def report(pct: int, note: str) -> None:
                    try:
                        rr = c.post(f"{base}/tasks/{tid}/progress", headers=h, json={"progress": pct, "note": note})
                        _apply_token_renewal(rr)
                    except httpx.HTTPError:
                        pass

                body: dict
                try:
                    op, inp = task["op"], task.get("input") or {}
                    report(15, "Görev alındı")
                    if op == "files.list":
                        payload = op_files_list(cfg, inp)
                    elif op == "files.read":
                        payload = op_files_read(cfg, inp)
                    elif op == "browser.open":
                        report(40, "Güvenli tarayıcı penceresi hazırlanıyor")
                        payload = op_browser_open(cfg, inp, task.get("approved", False))
                    elif op == "app.open":
                        report(40, "Uygulama başlatılıyor")
                        payload = op_app_open(cfg, inp, task.get("approved", False))
                    elif op in ("panel.read", "site.inspect"):
                        payload = op_panel_read(cfg, inp.get("url") or task.get("url", ""), report)
                    else:
                        raise ValueError(f"Bu ajan '{op}' işlemini desteklemiyor")
                    report(90, "Sonuç gönderiliyor")
                    body = {"ok": True, "payload": payload}
                except NeedsUser as exc:
                    body = {"ok": False, "needs_user": True, "error": str(exc)}
                except Exception as exc:
                    body = {"ok": False, "error": f"{type(exc).__name__}: {str(exc).strip().splitlines()[0][:300] if str(exc).strip() else ''}"}
                rr = c.post(f"{base}/tasks/{tid}/result", headers=h, json=body)
                _apply_token_renewal(rr)
                print(f"  ← {'tamam' if body.get('ok') else body.get('error')}")
            except httpx.HTTPError as exc:
                print(f"Sunucuya ulaşılamadı ({type(exc).__name__}); 10 sn sonra tekrar")
                time.sleep(10)


def main() -> None:
    ap = argparse.ArgumentParser(description="MERIS Windows ajanı")
    sub = ap.add_subparsers(dest="cmd", required=True)
    reg = sub.add_parser("register")
    reg.add_argument("--server", required=True)
    reg.add_argument("--code", required=True)
    reg.add_argument("--name", default=socket.gethostname())
    sub.add_parser("run")
    d = sub.add_parser("allow-dir")
    d.add_argument("path")
    a = sub.add_parser("allow-app")
    a.add_argument("name")
    a.add_argument("path")
    st = sub.add_parser("allow-site")
    st.add_argument("domain")
    sub.add_parser("status")
    w = sub.add_parser("_window")  # internal: the NetGuard-protected JARVIS window process started by browser.open
    w.add_argument("url")
    args = ap.parse_args()
    cfg = load()
    if args.cmd == "register":
        r = httpx.post(args.server.rstrip("/") + "/api/agents/register", headers={"X-Enrollment-Key": args.code},
                       json={"name": args.name, "hostname": socket.gethostname(), "os_version": f"{platform.system()} {platform.release()}", "agent_version": VERSION}, timeout=30)
        if r.status_code != 201:
            sys.exit(f"Kayıt başarısız: {r.status_code} {r.text[:200]}")
        data = r.json()
        cfg.update(server=args.server, agent_id=data["agent"]["id"], token=data["agent_token"])
        save(cfg)
        print(f"Kayıt tamam: {args.name} ({cfg['agent_id']}). Şimdi: python jarvis_agent.py run")
    elif args.cmd == "allow-dir":
        cfg.setdefault("allowed_dirs", []).append(str(Path(args.path).resolve()))
        save(cfg)
        print("İzinli klasörler:", cfg["allowed_dirs"])
    elif args.cmd == "allow-app":
        cfg.setdefault("allowed_apps", {})[args.name] = args.path
        save(cfg)
        print("İzinli uygulamalar:", list(cfg["allowed_apps"]))
    elif args.cmd == "allow-site":
        dom = args.domain.strip().lower().removeprefix("https://").removeprefix("http://").split("/")[0]
        _host(f"https://{dom}")
        cfg.setdefault("allowed_sites", []).append(dom)
        save(cfg)
        print("İzinli siteler:", cfg["allowed_sites"])
    elif args.cmd == "_window":
        if not site_allowed(cfg, args.url):
            sys.exit("İzinsiz site")
        guarded_window(args.url)
    elif args.cmd == "status":
        print(json.dumps({k: (v if k != "token" else "••••") for k, v in cfg.items()}, indent=2, ensure_ascii=False))
    else:
        if not cfg.get("token"):
            sys.exit("Önce register komutuyla kayıt olun")
        run(cfg)


if __name__ == "__main__":
    main()
