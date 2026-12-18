"""Runtime settings shared by every deployment of the same code base.

One backend, two modes (same API, same data model, same accounts schema):
- cloud   (default): behind the platform ingress (HTTPS, X-Forwarded-* headers are trustworthy).
- desktop: started by the Windows app on 127.0.0.1 only; no proxy, so forwarded headers are ignored.
"""

import os

APP_NAME = "MERIS"
# The desktop shell passes its bundle version (--app-version) so this always matches tauri.conf.json.
APP_VERSION = os.environ.get("JARVIS_APP_VERSION") or "0.3.0"
API_VERSION = 1  # bump only on breaking API changes; desktop, cloud and future mobile clients compare it


SUPPORTED_DB_BACKENDS = ("sqlite", "postgres")


def _flag(name: str, default: bool) -> bool:
    return os.environ.get(name, str(default)).strip().lower() in {"1", "true", "yes"}


def mode() -> str:
    return "desktop" if os.environ.get("JARVIS_MODE", "cloud").strip().lower() == "desktop" else "cloud"


def is_desktop() -> bool:
    return mode() == "desktop"


def db_backend() -> str:
    """Selected database backend. Default is sqlite for backward-compatible local/desktop behavior."""
    return os.environ.get("JARVIS_DB_BACKEND", "sqlite").strip().lower() or "sqlite"


def database_url() -> str:
    """PostgreSQL connection URL (required when JARVIS_DB_BACKEND=postgres)."""
    return os.environ.get("DATABASE_URL", "").strip()


def _postgres_sslmode_from_url(url: str) -> str:
    from urllib.parse import parse_qs, urlparse

    parsed = urlparse(url)
    query = parse_qs(parsed.query)
    values = query.get("sslmode") or []
    return (values[-1] if values else "").strip().lower()


def require_secure_postgres_url(url: str) -> None:
    """Require TLS for PostgreSQL connections (Render/staging safe default)."""
    sslmode = _postgres_sslmode_from_url(url)
    allowed = {"require", "verify-ca", "verify-full"}
    if sslmode not in allowed:
        raise RuntimeError(
            "DATABASE_URL must include sslmode=require (or verify-ca/verify-full) for secure PostgreSQL connections. "
            "Insecure or unspecified sslmode is not allowed."
        )


def pg_connect_timeout_seconds() -> int:
    raw = os.environ.get("JARVIS_PG_CONNECT_TIMEOUT", "10").strip()
    try:
        value = int(raw)
    except ValueError as exc:
        raise RuntimeError(f"JARVIS_PG_CONNECT_TIMEOUT must be an integer: {raw!r}") from exc
    if value < 1:
        raise RuntimeError("JARVIS_PG_CONNECT_TIMEOUT must be >= 1")
    return value


def pg_pool_min_size() -> int:
    raw = os.environ.get("JARVIS_PG_POOL_MIN", "1").strip()
    try:
        value = int(raw)
    except ValueError as exc:
        raise RuntimeError(f"JARVIS_PG_POOL_MIN must be an integer: {raw!r}") from exc
    if value < 0:
        raise RuntimeError("JARVIS_PG_POOL_MIN must be >= 0")
    return value


def pg_pool_max_size() -> int:
    raw = os.environ.get("JARVIS_PG_POOL_MAX", "5").strip()
    try:
        value = int(raw)
    except ValueError as exc:
        raise RuntimeError(f"JARVIS_PG_POOL_MAX must be an integer: {raw!r}") from exc
    if value < 1:
        raise RuntimeError("JARVIS_PG_POOL_MAX must be >= 1")
    return value


def pg_pool_timeout_seconds() -> float:
    raw = os.environ.get("JARVIS_PG_POOL_TIMEOUT", "30").strip()
    try:
        value = float(raw)
    except ValueError as exc:
        raise RuntimeError(f"JARVIS_PG_POOL_TIMEOUT must be a number: {raw!r}") from exc
    if value <= 0:
        raise RuntimeError("JARVIS_PG_POOL_TIMEOUT must be > 0")
    return value


def pg_statement_timeout_ms() -> int:
    raw = os.environ.get("JARVIS_PG_STATEMENT_TIMEOUT_MS", "30000").strip()
    try:
        value = int(raw)
    except ValueError as exc:
        raise RuntimeError(f"JARVIS_PG_STATEMENT_TIMEOUT_MS must be an integer: {raw!r}") from exc
    if value < 0:
        raise RuntimeError("JARVIS_PG_STATEMENT_TIMEOUT_MS must be >= 0")
    return value


def pg_lock_timeout_ms() -> int:
    raw = os.environ.get("JARVIS_PG_LOCK_TIMEOUT_MS", "5000").strip()
    try:
        value = int(raw)
    except ValueError as exc:
        raise RuntimeError(f"JARVIS_PG_LOCK_TIMEOUT_MS must be an integer: {raw!r}") from exc
    if value < 0:
        raise RuntimeError("JARVIS_PG_LOCK_TIMEOUT_MS must be >= 0")
    return value


def validate_postgres_config() -> str:
    """Validate postgres config prerequisites (URL/pool/desktop rules). Does not enable app wiring."""
    backend = db_backend()
    if backend not in SUPPORTED_DB_BACKENDS:
        raise RuntimeError(
            f"Unsupported JARVIS_DB_BACKEND={backend!r}. Supported values: {', '.join(SUPPORTED_DB_BACKENDS)}."
        )
    if is_desktop() and backend != "sqlite":
        raise RuntimeError(
            "JARVIS_MODE=desktop supports only JARVIS_DB_BACKEND=sqlite. "
            "PostgreSQL is reserved for server/staging deployments."
        )
    if backend != "postgres":
        return backend
    url = database_url()
    if not url:
        raise RuntimeError(
            "JARVIS_DB_BACKEND=postgres requires DATABASE_URL. "
            "Set DATABASE_URL or use JARVIS_DB_BACKEND=sqlite (default)."
        )
    require_secure_postgres_url(url)
    min_size = pg_pool_min_size()
    max_size = pg_pool_max_size()
    if min_size > max_size:
        raise RuntimeError("JARVIS_PG_POOL_MIN must be <= JARVIS_PG_POOL_MAX")
    pg_connect_timeout_seconds()
    pg_pool_timeout_seconds()
    pg_statement_timeout_ms()
    pg_lock_timeout_ms()
    return backend


def validate_db_backend() -> str:
    """Validate DB backend selection for app startup and fail fast on unsafe/unsupported combinations."""
    backend = validate_postgres_config()
    if backend == "postgres":
        raise RuntimeError(
            "JARVIS_DB_BACKEND=postgres runtime skeleton is present, but PostgreSQL repository wiring/migration is not enabled yet. "
            "Use JARVIS_DB_BACKEND=sqlite (default) until repository migration is completed."
        )
    return backend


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
