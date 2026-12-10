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
import uuid
from datetime import timedelta, timezone
from urllib.parse import urlparse

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from fastapi import Depends, HTTPException, Request

from lib.audit import current_actor, record
from lib.config import trust_proxy
from lib.db import db
from models.core import utcnow

SESSION_COOKIE = "jarvis_session"
CSRF_COOKIE = "jarvis_csrf"
UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}
MAX_USER_FAILURES = 5  # per username within the window → temporary lock
MAX_IP_FAILURES = 20
FAILURE_WINDOW = timedelta(minutes=15)

_hasher = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=4)
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(16))  # equalises timing for unknown usernames


def idle_minutes() -> int:
    return int(os.environ.get("SESSION_IDLE_MINUTES", "30"))


def max_hours() -> int:
    return int(os.environ.get("SESSION_MAX_HOURS", "8"))


def sha256(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(stored_hash: str | None, password: str) -> bool:
    try:
        return _hasher.verify(stored_hash or _DUMMY_HASH, password) and stored_hash is not None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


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


def aware(dt):
    """Mongo returns naive UTC datetimes; make them comparable with utcnow()."""
    return dt.replace(tzinfo=timezone.utc) if dt is not None and dt.tzinfo is None else dt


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
    await db.sessions.insert_one({
        "id": str(uuid.uuid4()), "token_hash": sha256(token), "csrf": csrf, "user_id": user["id"],
        "created_at": now, "last_seen_at": now, "expires_at": expires,
        "ip": client_ip(request), "user_agent": request.headers.get("user-agent", "")[:200],
    })
    return token, csrf, expires


async def load_session(request: Request) -> tuple[dict, dict] | None:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    session = await db.sessions.find_one({"token_hash": sha256(token)}, {"_id": 0})
    if not session:
        return None
    now = utcnow()
    session["expires_at"], session["last_seen_at"] = aware(session["expires_at"]), aware(session["last_seen_at"])
    if session["expires_at"] <= now or session["last_seen_at"] + timedelta(minutes=idle_minutes()) <= now:
        await db.sessions.delete_one({"id": session["id"]})
        await record(actor="system", event="auth.session_expired", entity_type="session", entity_id=session["id"],
                     summary="Oturum süresi doldu", details={"user_id": session["user_id"]})
        return None
    user = await db.users.find_one({"id": session["user_id"]}, {"_id": 0})
    if not user or user.get("disabled"):
        await db.sessions.delete_one({"id": session["id"]})
        return None
    await db.sessions.update_one({"id": session["id"]}, {"$set": {"last_seen_at": now}})
    return session, user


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
    by_user = await db.login_attempts.count_documents({"username": username, "at": {"$gte": since}})
    by_ip = await db.login_attempts.count_documents({"ip": ip, "at": {"$gte": since}})
    return by_user >= MAX_USER_FAILURES or by_ip >= MAX_IP_FAILURES


async def note_failure(username: str, ip: str) -> None:
    await db.login_attempts.insert_one({"username": username, "ip": ip, "at": utcnow()})


async def clear_failures(username: str) -> None:
    await db.login_attempts.delete_many({"username": username})


# ---------- bootstrap ----------
async def ensure_admin() -> None:
    """Seed the first admin from backend/.env (never from source). No-op once any admin exists."""
    if await db.users.count_documents({"role": "admin"}):
        return
    username = os.environ.get("ADMIN_USERNAME", "").strip().lower()
    password = os.environ.get("ADMIN_PASSWORD", "")
    if not username or len(password) < 12:
        return
    user = {"id": str(uuid.uuid4()), "username": username, "display_name": "Ramazan", "role": "admin",
            "disabled": False, "created_at": utcnow(), "password_hash": hash_password(password)}
    await db.users.insert_one(user)
    await record(actor="system", event="user.created", entity_type="user", entity_id=user["id"],
                 summary=f"İlk yönetici hesabı oluşturuldu: {username}", details={"role": "admin"})
