"""Sessions, password hashing, CSRF, origin policy, brute-force throttling and role checks.

- Passwords: Argon2id (salted, memory-hard) via argon2-cffi.
- Sessions: random 256-bit token in an HttpOnly + Secure + SameSite=Strict cookie; only its sha256 is stored.
  Idle timeout + absolute lifetime, both enforced server-side.
- CSRF: per-session token (readable cookie) that must be echoed in X-CSRF-Token on every unsafe request.
- Origin: any /api request carrying a foreign Origin header is rejected before routing.
"""

import hashlib
import hmac
import os
import secrets
from datetime import timedelta
from urllib.parse import urlparse

from fastapi import Depends, HTTPException, Request

from lib.audit import current_actor, record
from lib.auth_store import get_auth_repository
from lib.config import trust_proxy
from models.core import utcnow

SESSION_COOKIE = "jarvis_session"
CSRF_COOKIE = "jarvis_csrf"
UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}
MAX_USER_FAILURES = 5  # per username within the window → temporary lock
MAX_IP_FAILURES = 20
FAILURE_WINDOW = timedelta(minutes=15)

_hasher = None
_DUMMY_HASH: str | None = None


def _get_hasher():
    """Argon2id hasher, created on first use so startup does not pay for it."""
    global _hasher
    if _hasher is None:
        from argon2 import PasswordHasher

        _hasher = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=4)
    return _hasher


def _dummy_hash() -> str:
    """Equalises timing for unknown usernames; computed on first login, not at startup."""
    global _DUMMY_HASH
    if _DUMMY_HASH is None:
        _DUMMY_HASH = _get_hasher().hash(secrets.token_urlsafe(16))
    return _DUMMY_HASH


def idle_minutes() -> int:
    return int(os.environ.get("SESSION_IDLE_MINUTES", "30"))


def max_hours() -> int:
    return int(os.environ.get("SESSION_MAX_HOURS", "8"))


def sha256(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def hash_password(password: str) -> str:
    return _get_hasher().hash(password)


def verify_password(stored_hash: str | None, password: str) -> bool:
    try:
        return _get_hasher().verify(stored_hash or _dummy_hash(), password) and stored_hash is not None
    except Exception as exc:
        from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

        if isinstance(exc, (VerifyMismatchError, VerificationError, InvalidHashError)):
            return False
        raise


def client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "") if trust_proxy() else ""  # spoofable without a proxy
    return forwarded.split(",")[0].strip() or (request.client.host if request.client else "unknown")


def allowed_origins() -> list[str]:
    return [o.strip().rstrip("/") for o in os.environ.get("CORS_ORIGINS", "").split(",") if o.strip() and o.strip() != "*"]


def origin_allowed(request: Request, origin: str) -> bool:
    origin = origin.rstrip("/")
    if origin in allowed_origins():
        return True
    host = (request.headers.get("x-forwarded-host") if trust_proxy() else None) or request.headers.get("host", "")
    return bool(host) and urlparse(origin).netloc == host  # same-origin is always safe


def actor_name() -> str:
    return current_actor.get() or "anonymous"


MIN_PASSWORD_LENGTH = 12


def public_user(doc: dict) -> dict:
    return {**{k: doc[k] for k in ("id", "username", "display_name", "role", "disabled", "created_at")},
            "must_change_password": bool(doc.get("must_change_password"))}


# ---------- sessions ----------
async def create_session(user: dict, request: Request) -> tuple[str, str, object]:
    token = secrets.token_urlsafe(32)
    csrf = secrets.token_urlsafe(32)
    now = utcnow()
    expires = now + timedelta(hours=max_hours())
    get_auth_repository().create_session(
        token_hash=sha256(token), csrf=csrf, user_id=user["id"], created_at=now,
        expires_at=expires, ip=client_ip(request), user_agent=request.headers.get("user-agent", "")[:200],
    )
    return token, csrf, expires


async def load_session(request: Request) -> tuple[dict, dict] | None:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    result = get_auth_repository().validate_session(sha256(token), utcnow(), idle_minutes())
    if result.status == "expired":
        await record(actor="system", event="auth.session_expired", entity_type="session", entity_id=result.session["id"],
                     summary="Oturum süresi doldu", details={"user_id": result.session["user_id"]})
    if result.status != "valid":
        return None
    return result.session, result.user


async def require_session(request: Request) -> tuple[dict, dict]:
    loaded = await load_session(request)
    if not loaded:
        raise HTTPException(status_code=401, detail="Giriş gerekli")
    session, user = loaded
    if request.method in UNSAFE:
        sent = request.headers.get("x-csrf-token", "")
        if not sent or not hmac.compare_digest(sent, session["csrf"]):
            await record(actor=user["username"], event="security.csrf_rejected", entity_type="session",
                         entity_id=session["id"], summary=f"CSRF doğrulaması başarısız: {request.method} {request.url.path}",
                         details={"ip": client_ip(request)})
            raise HTTPException(status_code=403, detail="CSRF doğrulaması başarısız")
    current_actor.set(user["username"])
    return session, user


async def require_user(ctx: tuple[dict, dict] = Depends(require_session)) -> dict:
    """Every data route. A user flagged for a password change may only use /auth/me, /auth/password and /auth/logout
    (those depend on require_session directly)."""
    if ctx[1].get("must_change_password"):
        raise HTTPException(status_code=403, detail=f"Devam etmek için şifrenizi değiştirin (en az {MIN_PASSWORD_LENGTH} karakter)")
    return ctx[1]


async def require_admin(request: Request, user: dict = Depends(require_user)) -> dict:
    if user["role"] != "admin":
        await record(actor=user["username"], event="authz.denied", entity_type="user", entity_id=user["id"],
                     summary=f"Yetkisiz işlem engellendi: {request.method} {request.url.path}",
                     details={"role": user["role"], "ip": client_ip(request)})
        raise HTTPException(status_code=403, detail="Bu işlem için yönetici yetkisi gerekli")
    return user


# ---------- brute force ----------
async def login_locked(username: str, ip: str) -> bool:
    since = utcnow() - FAILURE_WINDOW
    counts = get_auth_repository().count_login_failures(username, ip, since)
    return counts["by_username"] >= MAX_USER_FAILURES or counts["by_ip"] >= MAX_IP_FAILURES


async def note_failure(username: str, ip: str) -> None:
    get_auth_repository().note_login_failure(username, ip, utcnow())


async def clear_failures(username: str) -> None:
    get_auth_repository().clear_login_failures(username)


# ---------- bootstrap ----------
async def ensure_admin() -> None:
    """Seed the first admin from backend/.env (never from source). No-op once any admin exists."""
    username = os.environ.get("ADMIN_USERNAME", "").strip().lower()
    password = os.environ.get("ADMIN_PASSWORD", "")
    if not username or len(password) < 12 or not get_auth_repository().needs_first_admin():
        return
    user = get_auth_repository().create_first_admin(username=username, display_name="Ramazan", password_hash=hash_password(password))
    if user:
        await record(actor="system", event="user.created", entity_type="user", entity_id=user["id"],
                     summary=f"İlk yönetici hesabı oluşturuldu: {username}", details={"role": "admin"})
