"""Desktop mode: launches desktop/core/jarvis_core.py (private mongod + same backend on 127.0.0.1) and checks
first-run setup, loopback-only host policy, proxy-header distrust and same-origin UI serving.
The cloud backend under test (localhost:8001) must keep first-run setup closed."""

import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
import pytest

from tests.conftest import api_url

ROOT = Path(__file__).resolve().parents[2]
MONGOD = shutil.which("mongod")
DIST = ROOT / "frontend" / "dist"


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def desktop():
    if not MONGOD or not (DIST / "index.html").is_file():
        pytest.skip("needs mongod and a frontend build (cd frontend && yarn build)")
    port, data = _free_port(), tempfile.mkdtemp(prefix="jarvis-desktop-test-")
    proc = subprocess.Popen([sys.executable, str(ROOT / "desktop/core/jarvis_core.py"), "--port", str(port), "--data-dir", data,
                             "--mongod", MONGOD, "--frontend", str(DIST), "--watch-stdin"],
                            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"
    for _ in range(120):
        try:
            if httpx.get(f"{base}/api/meta", timeout=1).status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.25)
    else:
        proc.kill()
        pytest.fail("desktop core did not start")
    yield base
    proc.stdin.write(b"shutdown\n")
    proc.stdin.flush()
    proc.wait(timeout=30)
    shutil.rmtree(data, ignore_errors=True)


def test_desktop_meta_and_first_run_setup(desktop):
    meta = httpx.get(f"{desktop}/api/meta").json()
    assert meta["mode"] == "desktop" and meta["api_version"] == 1 and meta["instance_id"]
    assert httpx.get(f"{desktop}/api/auth/setup").json() == {"needs_setup": True, "mode": "desktop"}
    assert httpx.get(f"{desktop}/api/tasks").status_code == 401
    weak = httpx.post(f"{desktop}/api/auth/setup", json={"username": "owner", "password": "short"})
    assert weak.status_code == 422
    with httpx.Client(base_url=desktop) as c:
        r = c.post("/api/auth/setup", json={"username": "owner", "display_name": "Owner", "password": "Desktop-Owner-2026!"})
        assert r.status_code == 201 and r.json()["user"]["role"] == "admin"
        assert "httponly" in r.headers.get_list("set-cookie")[0].lower()
    again = httpx.post(f"{desktop}/api/auth/setup", json={"username": "intruder", "password": "Intruder-Pass-2026!"})
    assert again.status_code == 409
    assert httpx.get(f"{desktop}/api/auth/setup").json()["needs_setup"] is False


def test_desktop_rejects_foreign_hosts_and_spoofed_proxy_headers(desktop):
    assert httpx.get(f"{desktop}/api/meta", headers={"Host": "evil.example"}).status_code == 400  # DNS rebinding
    spoof = httpx.get(f"{desktop}/api/auth/me", headers={"Origin": "http://evil.example", "X-Forwarded-Host": "evil.example"})
    assert spoof.status_code == 403


def test_desktop_serves_ui_same_origin(desktop):
    assert "<div id=\"root\">" in httpx.get(f"{desktop}/").text
    assert httpx.get(f"{desktop}/panel").status_code == 200  # SPA fallback for client routes
    assert httpx.get(f"{desktop}/api/does-not-exist").status_code == 404  # API paths never fall back to the UI


def test_cloud_setup_stays_closed(client):
    assert client.get("/auth/setup").json()["needs_setup"] is False
    assert client.post("/auth/setup", json={"username": "intruder", "password": "Intruder-Pass-2026!"}).status_code == 409
    meta = httpx.get(api_url("/meta")).json()
    assert meta["mode"] == "cloud" and meta["api_version"] == 1
