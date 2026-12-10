from pydantic import BaseModel


class DesktopRelease(BaseModel):
    """Mirrors frontend-less consumer desktop/electron/updater.js (manifest fields are read there)."""
    version: str  # semver, e.g. "1.0.0"
    file_name: str  # e.g. "JARVIS-Setup-1.0.0.exe"
    sha256: str  # hex digest of the installer — the app refuses any file that does not match
    size: int  # bytes
    notes: str = ""
    published_at: str = ""
    download_url: str = ""  # direct installer URL (GitHub release asset); empty → /api/desktop/download on this server
    release_page: str = ""  # human page for the manual update path (GitHub Releases)
    served_here: bool = False  # the installer is downloadable from this server's /api/desktop/download
