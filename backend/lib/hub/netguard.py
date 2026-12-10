"""SSRF guard for every server-side fetch made by the App Hub (API connector, webhooks' follow-ups, Playwright).

- Only http/https, no credentials in the URL, no internal-looking hostnames (localhost, *.local, *.internal, metadata.*).
- Every DNS answer must be a globally routable address (ipaddress.is_global): blocks loopback, RFC1918, link-local
  (169.254.169.254 cloud metadata), CGNAT, ULA/IPv6 link-local, IPv4-mapped/6to4 forms of those, multicast, reserved.
- DNS-rebinding safe: callers connect to the vetted IP (pinned) and keep the original Host header + TLS SNI.
- Redirects are never followed blindly; each hop is re-validated (see connectors.call).
HUB_NETGUARD_TEST_ALLOW (comma list of exact "host:port") exists ONLY for the local audit harness and is honoured only while a
pytest test is running (PYTEST_CURRENT_TEST) — the served app ignores it even if set (fail-closed); never set it in production.
"""

import asyncio
import ipaddress
import os
import socket
from dataclasses import dataclass
from urllib.parse import urlsplit

BLOCKED_NAMES = {"localhost", "localhost.localdomain", "ip6-localhost", "ip6-loopback", "metadata", "metadata.google.internal", "instance-data"}
BLOCKED_SUFFIXES = (".localhost", ".local", ".internal", ".intranet", ".lan", ".home", ".corp", ".cluster.local", ".svc")
EXTRA_BLOCKED = [ipaddress.ip_network(n) for n in ("100.64.0.0/10", "192.0.0.0/24", "198.18.0.0/15", "fd00:ec2::/32")]


class BlockedURL(ValueError):
    pass


@dataclass(frozen=True)
class SafeTarget:
    url: str
    scheme: str
    host: str
    port: int
    ip: str


def test_allow_env_set() -> bool:
    return bool(os.environ.get("HUB_NETGUARD_TEST_ALLOW", "").strip())


def _test_allow() -> set[str]:
    # fail closed: honoured only inside a running pytest test (PYTEST_CURRENT_TEST), never by the served app,
    # even if the variable leaks into a production environment.
    if not os.environ.get("PYTEST_CURRENT_TEST"):
        return set()
    return {x.strip() for x in os.environ.get("HUB_NETGUARD_TEST_ALLOW", "").split(",") if x.strip()}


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


def parse(url: str) -> tuple[str, str, int]:
    try:
        u = urlsplit(url.strip())
        port = u.port
    except ValueError as exc:
        raise BlockedURL("Adres çözümlenemedi") from exc
    if u.scheme not in ("http", "https"):
        raise BlockedURL("Yalnızca http(s) adreslerine izin verilir")
    if u.username or u.password:
        raise BlockedURL("Adreste kullanıcı adı/şifre bulunamaz")
    host = (u.hostname or "").rstrip(".").lower()
    if not host:
        raise BlockedURL("Adreste alan adı yok")
    return u.scheme, host, port or (443 if u.scheme == "https" else 80)


async def resolve_public(url: str) -> SafeTarget:
    scheme, host, port = parse(url)
    if f"{host}:{port}" in _test_allow():
        return SafeTarget(url, scheme, host, port, "127.0.0.1" if host == "localhost" else host)
    if host in BLOCKED_NAMES or host.endswith(BLOCKED_SUFFIXES) or "." not in host.strip("[]") and ":" not in host:
        raise BlockedURL(f"İç ağ adı engellendi: {host}")
    try:
        literal = ipaddress.ip_address(host.strip("[]"))
        ips = [str(literal)]
    except ValueError:
        try:
            infos = await asyncio.wait_for(asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM), timeout=5)
        except (socket.gaierror, asyncio.TimeoutError) as exc:
            raise BlockedURL(f"Alan adı çözümlenemedi: {host}") from exc
        ips = list(dict.fromkeys(i[4][0] for i in infos))
    if not ips:
        raise BlockedURL(f"Alan adı çözümlenemedi: {host}")
    bad = [i for i in ips if not ip_is_public(i)]
    if bad:  # any private answer blocks the whole name (defeats mixed public/private DNS tricks)
        raise BlockedURL(f"Özel / iç ağ adresine erişim engellendi ({host} → {bad[0]})")
    return SafeTarget(url, scheme, host, port, ips[0])


def pinned_url(t: SafeTarget) -> str:
    """Same URL with the host replaced by the vetted IP (connection pinning)."""
    u = urlsplit(t.url)
    ip = f"[{t.ip}]" if ":" in t.ip else t.ip
    netloc = f"{ip}:{t.port}"
    return u._replace(netloc=netloc).geturl()


def host_header(t: SafeTarget) -> str:
    default = 443 if t.scheme == "https" else 80
    return t.host if t.port == default else f"{t.host}:{t.port}"


# ---------- cloud-browser egress proxy ----------
_DENY = b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
_HOP = (b"proxy-connection:", b"connection:", b"keep-alive:", b"proxy-authorization:")


async def _pump(src: asyncio.StreamReader, dst: asyncio.StreamWriter) -> None:
    try:
        while data := await asyncio.wait_for(src.read(65536), timeout=60):
            dst.write(data)
            await dst.drain()
    except (asyncio.TimeoutError, ConnectionError, OSError):
        pass
    finally:
        dst.close()


class GuardProxy:
    """Local forward proxy Chromium is forced through (loopback included). page.route does not see redirect hops
    Chromium follows itself, nor WebSockets — this proxy sees every connection, vets the target with resolve_public and
    dials the pinned public IP, so Chromium never resolves DNS (no rebinding window). TLS stays end-to-end (CONNECT)."""

    async def __aenter__(self) -> "GuardProxy":
        self._srv = await asyncio.start_server(self._client, "127.0.0.1", 0)
        self.port = self._srv.sockets[0].getsockname()[1]
        return self

    async def __aexit__(self, *exc) -> None:
        self._srv.close()

    def launch_args(self) -> dict:
        return {"proxy": {"server": f"http://127.0.0.1:{self.port}"}, "args": ["--proxy-bypass-list=<-loopback>"]}

    async def _client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=15)
            method, target, _v = head.split(b"\r\n", 1)[0].decode("latin-1").split(" ", 2)
            if method == "CONNECT":  # https / wss tunnel
                t = await resolve_public(f"https://{target}/")
                up_r, up_w = await asyncio.wait_for(asyncio.open_connection(t.ip, t.port), timeout=8)
                writer.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
            else:  # plain http, absolute-form; one request per connection so every request is re-vetted
                t = await resolve_public(target)
                u = urlsplit(target)
                lines = [ln for ln in head.split(b"\r\n")[1:] if ln and not ln.lower().startswith(_HOP)]
                up_r, up_w = await asyncio.wait_for(asyncio.open_connection(t.ip, t.port), timeout=8)
                path = (u.path or "/") + (f"?{u.query}" if u.query else "")
                up_w.write(f"{method} {path} HTTP/1.1\r\n".encode() + b"\r\n".join([*lines, b"Connection: close"]) + b"\r\n\r\n")
            await writer.drain()
            await asyncio.gather(_pump(reader, up_w), _pump(up_r, writer))
        except Exception:  # noqa: BLE001 — blocked, unresolvable, malformed or timed out: the browser gets nothing
            try:
                writer.write(_DENY)
                await writer.drain()
            except Exception:  # noqa: BLE001
                pass
        finally:
            writer.close()
