"""Login / logout / session info / password change, plus admin user management."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from lib.audit import record
from lib.config import cookie_secure, is_desktop, mode
from lib.db import db
from lib.security import (
    CSRF_COOKIE, MIN_PASSWORD_LENGTH, SESSION_COOKIE, clear_failures, client_ip, create_session, hash_password, idle_minutes,
    login_locked, max_hours, note_failure, public_user, require_admin, require_session, require_user, verify_password,
)
from models.auth import (
    LoginRequest, PasswordChange, SessionInfo, SetupRequest, SetupStatus, UserCreate, UserDisabledUpdate, UserPublic,
)
from models.core import utcnow

router = APIRouter(tags=["auth"])


def _set_cookies(response: Response, token: str, csrf: str) -> None:
    age = max_hours() * 3600
    secure = cookie_secure()
    response.set_cookie(SESSION_COOKIE, token, max_age=age, httponly=True, secure=secure, samesite="strict", path="/")
    response.set_cookie(CSRF_COOKIE, csrf, max_age=age, httponly=False, secure=secure, samesite="strict", path="/")


def _clear_cookies(response: Response) -> None:
    for name in (SESSION_COOKIE, CSRF_COOKIE):
        response.delete_cookie(name, path="/", secure=cookie_secure(), samesite="strict")


@router.post("/auth/login", response_model=SessionInfo)
async def login(body: LoginRequest, request: Request, response: Response) -> SessionInfo:
    username = body.username.strip().lower()
    ip = client_ip(request)
    if await login_locked(username, ip):
        await record(actor=username, event="auth.login_locked", entity_type="user", entity_id=username,
                     summary=f"Çok fazla hatalı deneme, giriş geçici olarak kilitli: {username}", details={"ip": ip})
        raise HTTPException(status_code=429, detail="Çok fazla hatalı deneme. 15 dakika sonra tekrar deneyin.")
    user = await db.users.find_one({"username": username}, {"_id": 0})
    if not verify_password(user["password_hash"] if user else None, body.password) or (user and user.get("disabled")):
        await note_failure(username, ip)
        await record(actor=username, event="auth.login_failed", entity_type="user", entity_id=username,
                     summary=f"Hatalı giriş denemesi: {username}", details={"ip": ip})
        raise HTTPException(status_code=401, detail="Kullanıcı adı veya şifre hatalı")
    await clear_failures(username)
    if len(body.password) < MIN_PASSWORD_LENGTH and not user.get("must_change_password"):
        # the plaintext is only known here: weak legacy passwords must be replaced before anything else works
        user["must_change_password"] = True
        await db.users.update_one({"id": user["id"]}, {"$set": {"must_change_password": True}})
        await record(actor=username, event="auth.password_change_required", entity_type="user", entity_id=user["id"],
                     summary=f"Şifre politikanın altında ({MIN_PASSWORD_LENGTH} karakter); yeni şifre zorunlu: {username}")
    token, csrf, expires = await create_session(user, request)
    _set_cookies(response, token, csrf)
    await record(actor=username, event="auth.login_succeeded", entity_type="user", entity_id=user["id"],
                 summary=f"Giriş yapıldı: {username}", details={"ip": ip})
    return SessionInfo(user=UserPublic(**public_user(user)), expires_at=expires, idle_timeout_minutes=idle_minutes())


@router.post("/auth/logout", status_code=204)
async def logout(response: Response, ctx: tuple[dict, dict] = Depends(require_session)) -> Response:
    session, user = ctx
    await db.sessions.delete_one({"id": session["id"]})
    await record(actor=user["username"], event="auth.logout", entity_type="user", entity_id=user["id"],
                 summary=f"Oturum kapatıldı: {user['username']}")
    response.status_code = 204
    _clear_cookies(response)
    return response


async def _needs_setup() -> bool:
    return is_desktop() and not await db.users.count_documents({"role": "admin"})


@router.get("/auth/setup", response_model=SetupStatus)
async def setup_status() -> SetupStatus:
    return SetupStatus(needs_setup=await _needs_setup(), mode=mode())


@router.post("/auth/setup", response_model=SessionInfo, status_code=201)
async def first_run_setup(body: SetupRequest, request: Request, response: Response) -> SessionInfo:
    """Desktop first run only: creates the first admin on this PC. Closed forever once any admin exists."""
    if not await _needs_setup():
        raise HTTPException(status_code=409, detail="İlk kurulum zaten tamamlandı")
    claimed = await db.instance.find_one_and_update(  # atomic: two parallel requests can never both win
        {"_id": "self", "setup_done": {"$ne": True}}, {"$set": {"setup_done": True, "setup_at": utcnow()}})
    if not claimed:
        raise HTTPException(status_code=409, detail="İlk kurulum zaten tamamlandı")
    user = {"id": str(uuid.uuid4()), "username": body.username, "display_name": body.display_name or body.username,
            "role": "admin", "disabled": False, "created_at": utcnow(), "password_hash": hash_password(body.password)}
    await db.users.insert_one(user)
    await record(actor=body.username, event="user.created", entity_type="user", entity_id=user["id"],
                 summary=f"Masaüstü ilk kurulum: yönetici hesabı oluşturuldu: {body.username}",
                 details={"role": "admin", "ip": client_ip(request)})
    token, csrf, expires = await create_session(user, request)
    _set_cookies(response, token, csrf)
    return SessionInfo(user=UserPublic(**public_user(user)), expires_at=expires, idle_timeout_minutes=idle_minutes())


@router.get("/auth/me", response_model=SessionInfo)
async def me(ctx: tuple[dict, dict] = Depends(require_session)) -> SessionInfo:
    session, user = ctx
    return SessionInfo(user=UserPublic(**public_user(user)), expires_at=session["expires_at"], idle_timeout_minutes=idle_minutes())


@router.post("/auth/password", status_code=204)
async def change_password(body: PasswordChange, ctx: tuple[dict, dict] = Depends(require_session)) -> Response:
    session, user = ctx
    if not verify_password(user["password_hash"], body.current_password):
        await record(actor=user["username"], event="auth.password_change_failed", entity_type="user", entity_id=user["id"],
                     summary="Şifre değiştirme reddedildi: mevcut şifre hatalı")
        raise HTTPException(status_code=400, detail="Mevcut şifre hatalı")
    if body.new_password == body.current_password:
        raise HTTPException(status_code=400, detail="Yeni şifre mevcut şifreyle aynı olamaz")
    await db.users.update_one({"id": user["id"]}, {"$set": {"password_hash": hash_password(body.new_password), "must_change_password": False}})
    await db.sessions.delete_many({"user_id": user["id"], "id": {"$ne": session["id"]}})  # sign out other devices
    await record(actor=user["username"], event="auth.password_changed", entity_type="user", entity_id=user["id"],
                 summary="Şifre değiştirildi; diğer oturumlar kapatıldı")
    return Response(status_code=204)


@router.get("/users", response_model=list[UserPublic])
async def list_users(_: dict = Depends(require_admin)) -> list[UserPublic]:
    docs = await db.users.find({}, {"_id": 0, "password_hash": 0}).sort("created_at", 1).to_list(200)
    return [UserPublic(**d) for d in docs]


@router.post("/users", response_model=UserPublic, status_code=201)
async def create_user(body: UserCreate, admin: dict = Depends(require_admin)) -> UserPublic:
    if await db.users.find_one({"username": body.username}):
        raise HTTPException(status_code=409, detail="Bu kullanıcı adı zaten var")
    user = {"id": str(uuid.uuid4()), "username": body.username, "display_name": body.display_name or body.username,
            "role": body.role, "disabled": False, "created_at": utcnow(), "password_hash": hash_password(body.password)}
    await db.users.insert_one(user)
    await record(actor=admin["username"], event="user.created", entity_type="user", entity_id=user["id"],
                 summary=f"Kullanıcı oluşturuldu: {body.username} ({body.role})", details={"role": body.role})
    return UserPublic(**public_user(user))


@router.patch("/users/{user_id}", response_model=UserPublic)
async def set_user_disabled(user_id: str, body: UserDisabledUpdate, admin: dict = Depends(require_admin)) -> UserPublic:
    if user_id == admin["id"] and body.disabled:
        raise HTTPException(status_code=400, detail="Kendi hesabınızı devre dışı bırakamazsınız")
    result = await db.users.update_one({"id": user_id}, {"$set": {"disabled": body.disabled}})
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Kullanıcı bulunamadı")
    if body.disabled:
        await db.sessions.delete_many({"user_id": user_id})
    doc = await db.users.find_one({"id": user_id}, {"_id": 0, "password_hash": 0})
    await record(actor=admin["username"], event="user.disabled" if body.disabled else "user.enabled", entity_type="user",
                 entity_id=user_id, summary=f"Kullanıcı {'devre dışı bırakıldı' if body.disabled else 'etkinleştirildi'}: {doc['username']}")
    return UserPublic(**doc)


_ = require_user  # re-exported for routers that only need a signed-in user
