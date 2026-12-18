"""Login / logout / session info / password change, plus admin user management."""

import os
import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from lib.audit import record
from lib.auth_store import get_auth_repository
from lib.config import cookie_secure, is_desktop, mode
from lib.security import (
    CSRF_COOKIE, MIN_PASSWORD_LENGTH, SESSION_COOKIE, clear_failures, client_ip, create_session, hash_password, idle_minutes,
    login_locked, max_hours, note_failure, public_user, require_admin, require_session, require_user, verify_password,
)
from models.core import utcnow
from models.auth import (
    AdminPasswordReset, LoginRequest, PasswordChange, ProfileUpdate, RegisterRequest, SessionInfo, SetupRequest,
    SetupStatus, UserAdminUpdate, UserCreate, UserPublic,
)

router = APIRouter(tags=["auth"])


def _set_cookies(response: Response, token: str, csrf: str) -> None:
    age = max_hours() * 3600
    secure = cookie_secure()
    response.set_cookie(SESSION_COOKIE, token, max_age=age, httponly=True, secure=secure, samesite="strict", path="/")
    response.set_cookie(CSRF_COOKIE, csrf, max_age=age, httponly=False, secure=secure, samesite="strict", path="/")


def _clear_cookies(response: Response) -> None:
    for name in (SESSION_COOKIE, CSRF_COOKIE):
        response.delete_cookie(name, path="/", secure=cookie_secure(), samesite="strict")


def _integrity_errors() -> tuple[type[BaseException], ...]:
    errors: list[type[BaseException]] = [sqlite3.IntegrityError]
    try:
        import psycopg
        errors.append(psycopg.IntegrityError)
    except Exception:
        pass
    return tuple(errors)


@router.post("/auth/login", response_model=SessionInfo)
async def login(body: LoginRequest, request: Request, response: Response) -> SessionInfo:
    username = body.username.strip().lower()
    ip = client_ip(request)
    if await login_locked(username, ip):
        await record(actor=username, event="auth.login_locked", entity_type="user", entity_id=username,
                     summary=f"Çok fazla hatalı deneme, giriş geçici olarak kilitli: {username}", details={"ip": ip})
        raise HTTPException(status_code=429, detail="Çok fazla hatalı deneme. 15 dakika sonra tekrar deneyin.")
    user = get_auth_repository().find_user_by_username(username)
    if not verify_password(user["password_hash"] if user else None, body.password) or (user and user.get("disabled")):
        await note_failure(username, ip)
        await record(actor=username, event="auth.login_failed", entity_type="user", entity_id=username,
                     summary=f"Hatalı giriş denemesi: {username}", details={"ip": ip})
        raise HTTPException(status_code=401, detail="Kullanıcı adı veya şifre hatalı")
    await clear_failures(username)
    if len(body.password) < MIN_PASSWORD_LENGTH and not user.get("must_change_password"):
        # the plaintext is only known here: weak legacy passwords must be replaced before anything else works
        user["must_change_password"] = True
        get_auth_repository().set_must_change_password(user["id"], True)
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
    get_auth_repository().delete_session(session["id"])
    await record(actor=user["username"], event="auth.logout", entity_type="user", entity_id=user["id"],
                 summary=f"Oturum kapatıldı: {user['username']}")
    response.status_code = 204
    _clear_cookies(response)
    return response


async def _needs_setup() -> bool:
    return is_desktop() and get_auth_repository().needs_first_admin()


@router.get("/auth/setup", response_model=SetupStatus)
async def setup_status() -> SetupStatus:
    return SetupStatus(needs_setup=await _needs_setup(), mode=mode())


@router.post("/auth/setup", response_model=SessionInfo, status_code=201)
async def first_run_setup(body: SetupRequest, request: Request, response: Response) -> SessionInfo:
    """Desktop first run only: creates the first admin on this PC. Closed forever once any admin exists."""
    if not await _needs_setup():
        raise HTTPException(status_code=409, detail="İlk kurulum zaten tamamlandı")
    user = get_auth_repository().create_first_admin(
        username=body.username, display_name=body.display_name, password_hash=hash_password(body.password),
    )
    if not user:
        raise HTTPException(status_code=409, detail="İlk kurulum zaten tamamlandı")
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
    get_auth_repository().update_password_and_revoke_sessions(user["id"], hash_password(body.new_password), session["id"])
    await record(actor=user["username"], event="auth.password_changed", entity_type="user", entity_id=user["id"],
                 summary="Şifre değiştirildi; diğer oturumlar kapatıldı")
    return Response(status_code=204)


@router.patch("/auth/me", response_model=UserPublic)
async def update_profile(body: ProfileUpdate, ctx: tuple[dict, dict] = Depends(require_session)) -> UserPublic:
    """Self-service: a signed-in user changes their own display name; role/disabled stay admin-only."""
    _, user = ctx
    get_auth_repository().update_display_name(user["id"], body.display_name, utcnow())
    await record(actor=user["username"], event="auth.profile_updated", entity_type="user", entity_id=user["id"],
                 summary="Görünen ad güncellendi")
    return UserPublic(**public_user(get_auth_repository().find_user_by_id(user["id"])))


@router.post("/auth/register", response_model=UserPublic, status_code=201)
async def register(body: RegisterRequest) -> UserPublic:
    """Self-registration for central deployments; closed unless JARVIS_ALLOW_REGISTRATION is enabled.
    Always creates an operator account - roles are only granted by an admin."""
    if os.environ.get("JARVIS_ALLOW_REGISTRATION", "").strip().lower() not in {"1", "true", "yes"}:
        raise HTTPException(status_code=403, detail="Kayıt kapalı; hesap bir yönetici tarafından açılmalı")
    try:
        user = get_auth_repository().create_user(username=body.username, display_name=body.display_name,
                                                 role="operator", password_hash=hash_password(body.password))
    except _integrity_errors():
        raise HTTPException(status_code=409, detail="Bu kullanıcı adı zaten var")
    await record(actor=body.username, event="user.registered", entity_type="user", entity_id=user["id"],
                 summary=f"Yeni hesap kaydoldu: {body.username}", details={"role": "operator"})
    return UserPublic(**public_user(user))


@router.get("/permissions")
async def my_permissions(user: dict = Depends(require_user)) -> dict:
    """Features the current role may use (UI gating); route-level checks stay authoritative."""
    from lib.permissions import features_for

    return {"role": user["role"], "features": sorted(features_for(user["role"]))}


@router.get("/permissions/matrix")
async def permission_matrix(_: dict = Depends(require_admin)) -> dict:
    """Admin overview of the whole role -> feature matrix."""
    from lib.permissions import ROLE_FEATURES

    return {"roles": {role: sorted(features) for role, features in ROLE_FEATURES.items()}}


@router.get("/users", response_model=list[UserPublic])
async def list_users(_: dict = Depends(require_admin)) -> list[UserPublic]:
    docs = get_auth_repository().list_users()[:200]
    return [UserPublic(**d) for d in docs]


@router.post("/users", response_model=UserPublic, status_code=201)
async def create_user(body: UserCreate, admin: dict = Depends(require_admin)) -> UserPublic:
    try:
        user = get_auth_repository().create_user(username=body.username, display_name=body.display_name,
                                                 role=body.role, password_hash=hash_password(body.password))
    except _integrity_errors():
        if get_auth_repository().find_user_by_username(body.username):
            raise HTTPException(status_code=409, detail="Bu kullanıcı adı zaten var")
        raise
    await record(actor=admin["username"], event="user.created", entity_type="user", entity_id=user["id"],
                 summary=f"Kullanıcı oluşturuldu: {body.username} ({body.role})", details={"role": body.role})
    return UserPublic(**public_user(user))


@router.patch("/users/{user_id}", response_model=UserPublic)
async def admin_update_user(user_id: str, body: UserAdminUpdate, admin: dict = Depends(require_admin)) -> UserPublic:
    """Admin edit of another account: role / disabled / display_name (any subset)."""
    repo = get_auth_repository()
    doc = repo.find_user_by_id(user_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Kullanıcı bulunamadı")
    if body.disabled is not None:
        if user_id == admin["id"] and body.disabled:
            raise HTTPException(status_code=400, detail="Kendi hesabınızı devre dışı bırakamazsınız")
        repo.set_disabled(user_id, body.disabled)
        await record(actor=admin["username"], event="user.disabled" if body.disabled else "user.enabled",
                     entity_type="user", entity_id=user_id,
                     summary=f"Kullanıcı {'devre dışı bırakıldı' if body.disabled else 'etkinleştirildi'}: {doc['username']}")
    if body.role is not None and body.role != doc["role"]:
        if user_id == admin["id"] and body.role != "admin":
            raise HTTPException(status_code=400, detail="Kendi yönetici rolünüzü düşüremezsiniz")
        try:
            repo.set_role(user_id, body.role)
        except ValueError:
            raise HTTPException(status_code=400, detail="Son yönetici hesabı düşürülemez")
        await record(actor=admin["username"], event="user.role_changed", entity_type="user", entity_id=user_id,
                     summary=f"Rol değişti: {doc['username']} {doc['role']} → {body.role}",
                     details={"from": doc["role"], "to": body.role})
    if body.display_name is not None:
        repo.update_display_name(user_id, body.display_name, utcnow())
        await record(actor=admin["username"], event="user.profile_updated", entity_type="user", entity_id=user_id,
                     summary=f"Görünen ad güncellendi: {doc['username']}")
    return UserPublic(**public_user(repo.find_user_by_id(user_id)))


@router.post("/users/{user_id}/password-reset", status_code=204)
async def admin_reset_password(user_id: str, body: AdminPasswordReset, admin: dict = Depends(require_admin)) -> Response:
    """Admin sets a temporary password: the user must change it and every session is revoked."""
    repo = get_auth_repository()
    doc = repo.find_user_by_id(user_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Kullanıcı bulunamadı")
    repo.update_password_and_revoke_sessions(user_id, hash_password(body.password))
    repo.set_must_change_password(user_id, True)
    await record(actor=admin["username"], event="user.password_reset", entity_type="user", entity_id=user_id,
                 summary=f"Yönetici şifreyi sıfırladı: {doc['username']} (tüm oturumlar kapatıldı)")
    return Response(status_code=204)


_ = require_user  # re-exported for routers that only need a signed-in user
