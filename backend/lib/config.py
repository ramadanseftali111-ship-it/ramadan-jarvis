"""Runtime settings shared by every deployment of the same code base.

One backend, two modes (same API, same data model, same accounts schema):
- cloud   (default): behind the platform ingress (HTTPS, X-Forwarded-* headers are trustworthy).
- desktop: started by the Windows app on 127.0.0.1 only; no proxy, so forwarded headers are ignored.
"""

import os

APP_NAME = "RAMADAN J.A.R.V.I.S."
# The desktop shell passes its bundle version (--app-version) so this always matches tauri.conf.json.
APP_VERSION = os.environ.get("JARVIS_APP_VERSION") or "0.3.0"
API_VERSION = 1  # bump only on breaking API changes; desktop, cloud and future mobile clients compare it


def _flag(name: str, default: bool) -> bool:
    return os.environ.get(name, str(default)).strip().lower() in {"1", "true", "yes"}


def mode() -> str:
    return "desktop" if os.environ.get("JARVIS_MODE", "cloud").strip().lower() == "desktop" else "cloud"


def is_desktop() -> bool:
    return mode() == "desktop"


def trust_proxy() -> bool:
    """X-Forwarded-For / X-Forwarded-Host are only honoured behind a real proxy (cloud)."""
    return _flag("JARVIS_TRUST_PROXY", not is_desktop())


def cookie_secure() -> bool:
    return _flag("JARVIS_COOKIE_SECURE", True)


def production_warnings() -> list[str]:
    """Misconfigurations that are harmless for a desktop but risky on a central server."""
    if is_desktop():
        return []
    issues: list[str] = []
    if not cookie_secure():
        issues.append("JARVIS_COOKIE_SECURE=false: oturum çerezleri düz HTTP üzerinden gönderilir")
    if not [o for o in os.environ.get("CORS_ORIGINS", "").split(",") if o.strip()]:
        issues.append("CORS_ORIGINS boş: tarayıcı istemcileri kaynak kontrolünden reddedilecek")
    if os.environ.get("JARVIS_TRUST_PROXY", "").strip().lower() in {"0", "false", "no"}:
        issues.append("JARVIS_TRUST_PROXY=false: ters proxy arkasında istemci IP'leri ve host doğrulaması yanlış olur")
    return issues
