"""Windows desktop app release channel (public, no session: the app checks before anyone signs in).

GET /api/desktop/version   latest released desktop shell: version, notes, SHA-256, size, download + release page URLs.
GET /api/desktop/releases/{version}  official manifest of one published version (desktop About window).
GET /api/desktop/download  the installer itself, when it is published on this server (desktop/electron/dist/).

Source of truth: desktop/electron/release.json — written ONLY by scripts/publish-release.sh after the candidate in
desktop/electron/releases/<version>/ has passed verification (build-win.sh never publishes).
Publishing a new Emergent version that carries a newer release.json is what makes installed apps see an update.
The app only installs a file whose SHA-256 matches this manifest, downloaded over HTTPS from an allow-listed host.
"""

import json
import os
import re
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from models.desktop_release import DesktopRelease

router = APIRouter(prefix="/desktop", tags=["desktop-release"])
ROOT = Path(__file__).resolve().parents[2] / "desktop" / "electron"
MANIFEST = Path(os.environ.get("DESKTOP_RELEASE_MANIFEST", ROOT / "release.json"))
SEMVER = re.compile(r"\d{1,4}\.\d{1,4}\.\d{1,4}")


def _semver(v: str) -> tuple[int, ...]:
    return tuple(int(p) for p in v.split("."))


def _manifest() -> dict:
    try:
        return json.loads(MANIFEST.read_text("utf-8"))
    except (OSError, ValueError):
        raise HTTPException(status_code=404, detail="Henüz yayınlanmış masaüstü sürümü yok")


@router.get("/version", response_model=DesktopRelease)
async def latest_version() -> DesktopRelease:
    m = _manifest()
    local = (ROOT / "dist" / m["file_name"]).is_file()
    return DesktopRelease(**{k: m[k] for k in DesktopRelease.model_fields if k in m and k != "served_here"}, served_here=local)


@router.get("/releases/{version}", response_model=DesktopRelease)
async def release_for_version(version: str) -> DesktopRelease:
    """Official manifest of one PUBLISHED version (About window compares the user's installer with it).
    Kept in desktop/electron/releases/<version>/release.json; candidates newer than the published version stay hidden."""
    if not SEMVER.fullmatch(version):
        raise HTTPException(status_code=404, detail="Geçersiz sürüm")
    published = _manifest()
    try:
        m = json.loads((ROOT / "releases" / version / "release.json").read_text("utf-8"))
    except (OSError, ValueError):
        raise HTTPException(status_code=404, detail="Bu sürüm için kayıt yok")
    if m.get("version") != version or _semver(version) > _semver(published["version"]):
        raise HTTPException(status_code=404, detail="Bu sürüm yayınlanmadı")
    local = (ROOT / "dist" / m["file_name"]).is_file()
    return DesktopRelease(**{k: m[k] for k in DesktopRelease.model_fields if k in m and k != "served_here"}, served_here=local)


@router.get("/download")
async def download_installer() -> FileResponse:
    m = _manifest()
    f = ROOT / "dist" / m["file_name"]
    if not f.is_file():
        raise HTTPException(status_code=404, detail="Kurulum dosyası bu sunucuda yok; GitHub Releases sayfasından indirin")
    return FileResponse(f, media_type="application/vnd.microsoft.portable-executable", filename=m["file_name"])
