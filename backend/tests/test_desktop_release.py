"""Desktop app release channel: public manifest + installer download (the app verifies SHA-256 itself)."""

import hashlib
import json
from pathlib import Path

import httpx

from tests.conftest import api_url

ROOT = Path(__file__).resolve().parents[2] / "desktop" / "electron"


def test_version_manifest_is_public_and_matches_the_built_installer():
    r = httpx.get(api_url("/desktop/version"))  # no session: the app checks before anyone signs in
    assert r.status_code == 200, r.text
    m = r.json()
    disk = json.loads((ROOT / "release.json").read_text("utf-8"))
    assert m["version"] == disk["version"] and m["sha256"] == disk["sha256"] and len(m["sha256"]) == 64
    assert m["file_name"] == f"JARVIS-Setup-{m['version']}.exe"
    f = ROOT / "dist" / m["file_name"]
    if f.is_file():  # built in this environment: manifest must describe exactly this file
        assert m["served_here"] is True and f.stat().st_size == m["size"]
        assert hashlib.sha256(f.read_bytes()).hexdigest() == m["sha256"]


def test_download_streams_the_exact_installer():
    m = httpx.get(api_url("/desktop/version")).json()
    if not m["served_here"]:
        assert httpx.get(api_url("/desktop/download")).status_code == 404
        return
    h = hashlib.sha256()
    with httpx.stream("GET", api_url("/desktop/download"), timeout=120) as r:
        assert r.status_code == 200 and m["file_name"] in r.headers.get("content-disposition", "")
        for chunk in r.iter_bytes():
            h.update(chunk)
    assert h.hexdigest() == m["sha256"]


def test_release_endpoints_are_read_only():
    assert httpx.post(api_url("/desktop/version")).status_code in (403, 405)
    assert httpx.put(api_url("/desktop/download")).status_code in (403, 405)


def test_release_lookup_per_published_version():
    pub = httpx.get(api_url("/desktop/version")).json()
    r = httpx.get(api_url(f"/desktop/releases/{pub['version']}"))
    assert r.status_code == 200, r.text
    assert r.json()["sha256"] == pub["sha256"] and r.json()["version"] == pub["version"]
    assert httpx.get(api_url("/desktop/releases/1.0.0")).json()["sha256"] == json.loads(
        (ROOT / "releases" / "1.0.0" / "release.json").read_text("utf-8"))["sha256"]
    for bad in ("99.0.0", "1.0", "..%2F..%2Frelease", "1.0.0.0"):
        assert httpx.get(api_url(f"/desktop/releases/{bad}")).status_code == 404, bad


def test_unpublished_candidate_stays_hidden():
    pub = httpx.get(api_url("/desktop/version")).json()
    for d in (ROOT / "releases").iterdir():
        m = json.loads((d / "release.json").read_text("utf-8"))
        newer = tuple(map(int, m["version"].split("."))) > tuple(map(int, pub["version"].split(".")))
        if newer:  # built but not yet verified/published
            assert httpx.get(api_url(f"/desktop/releases/{m['version']}")).status_code == 404
