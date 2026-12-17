"""Windows agent registry + heartbeat. Phase 1 only tracks presence; it never sends commands to a machine."""

import hashlib
import hmac
import os
import secrets
from datetime import datetime, timedelta, timezone

import uuid

from fastapi import APIRouter, Depends, Header, HTTPException, Request

from lib.audit import record
from lib.auth_store import get_auth_repository
from lib.agents_sqlite import AgentsSQLiteRepository
from lib.security import client_ip, require_admin, require_user
from models.auth import AgentTokenRotated, EnrollmentCode, EnrollmentCreate
from models.core import Agent, AgentHeartbeat, AgentRegister, AgentRegistration, AgentView, utcnow

router = APIRouter(prefix="/agents", tags=["agents"])


def offline_after_seconds() -> int:
    return int(os.environ.get("AGENT_OFFLINE_SECONDS", "90"))


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def to_view(doc: dict) -> AgentView:
    agent = Agent(**doc)
    last = agent.last_heartbeat_at
    if last is None:
        return AgentView(**agent.model_dump(), status="never_seen")
    age = int((datetime.now(timezone.utc) - last).total_seconds())
    status = "online" if age <= offline_after_seconds() else "offline"
    return AgentView(**agent.model_dump(), status=status, seconds_since_heartbeat=max(age, 0))


def online_cutoff() -> datetime:
    return utcnow() - timedelta(seconds=offline_after_seconds())


@router.post("/enrollments", response_model=EnrollmentCode, status_code=201)
async def create_enrollment(body: EnrollmentCreate, admin: dict = Depends(require_admin)) -> EnrollmentCode:
    """One-time, per-machine registration code (24 h). Replaces the old shared enrollment key."""
    code = secrets.token_urlsafe(24)
    enrollment = {"id": str(uuid.uuid4()), "label": body.label, "code_hash": _hash(code), "used": False,
                  "created_by": admin["username"], "created_at": utcnow(), "expires_at": utcnow() + timedelta(hours=24)}
    AgentsSQLiteRepository(get_auth_repository().runtime).create_enrollment(enrollment)
    await record(actor=admin["username"], event="agent.enrollment_created", entity_type="enrollment",
                 entity_id=enrollment["id"], summary=f"Tek kullanımlık ajan kayıt kodu oluşturuldu: {body.label or 'etiketsiz'}")
    return EnrollmentCode(id=enrollment["id"], label=body.label, code=code, expires_at=enrollment["expires_at"])


@router.post("/register", response_model=AgentRegistration, status_code=201)
async def register_agent(body: AgentRegister, request: Request, x_enrollment_key: str = Header(default="")) -> AgentRegistration:
    enrollment = None
    if x_enrollment_key:
        # atomic single use: two machines can never register with the same code
        now = utcnow()
        enrollment = AgentsSQLiteRepository(get_auth_repository().runtime).claim_enrollment(_hash(x_enrollment_key), now.isoformat(timespec="seconds"))
    if not enrollment:
        await record(actor="anonymous", event="security.agent_enrollment_rejected", entity_type="agent", entity_id="-",
                     summary=f"Geçersiz/kullanılmış kayıt koduyla ajan kaydı reddedildi: {body.hostname}",
                     details={"ip": client_ip(request)})
        raise HTTPException(status_code=401, detail="Geçersiz, süresi dolmuş veya kullanılmış kayıt kodu")
    token = secrets.token_urlsafe(32)
    agent = Agent(**body.model_dump())
    sqlite_agents = AgentsSQLiteRepository(get_auth_repository().runtime)
    from lib.agent_tokens import new_token_expiry

    sqlite_agents.create_agent({**agent.model_dump(), "token_hash": _hash(token), "enrollment_id": enrollment["id"],
                                "expires_at": new_token_expiry()})
    sqlite_agents.bind_agent(enrollment["id"], agent.id)
    await record(actor=f"agent:{agent.name}", event="agent.registered", entity_type="agent", entity_id=agent.id,
                 summary=f"Windows ajanı kaydedildi: {agent.name} ({agent.hostname})",
                 details={"hostname": agent.hostname, "agent_version": agent.agent_version, "enrollment_id": enrollment["id"]})
    return AgentRegistration(agent=to_view(agent.model_dump()), agent_token=token)


@router.post("/{agent_id}/heartbeat", response_model=AgentView)
async def heartbeat(agent_id: str, body: AgentHeartbeat, request: Request, x_agent_token: str = Header(default="")) -> AgentView:
    doc = AgentsSQLiteRepository(get_auth_repository().runtime).get_agent(agent_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Ajan bulunamadı")
    if doc.get("revoked") or not x_agent_token or not doc.get("token_hash") or not hmac.compare_digest(_hash(x_agent_token), doc["token_hash"]):
        await record(actor=f"agent:{doc['name']}", event="security.agent_auth_failed", entity_type="agent", entity_id=agent_id,
                     summary=f"Ajan kimlik doğrulaması başarısız{' (iptal edilmiş)' if doc.get('revoked') else ''}: {doc['name']}",
                     details={"ip": client_ip(request)})
        raise HTTPException(status_code=401, detail="Geçersiz veya iptal edilmiş ajan anahtarı")
    was_online = to_view(doc).status == "online"
    update: dict = {"last_heartbeat_at": utcnow()}
    if body.agent_version:
        update["agent_version"] = body.agent_version
    AgentsSQLiteRepository(get_auth_repository().runtime).heartbeat(agent_id, update["last_heartbeat_at"].isoformat(timespec="seconds"), update.get("agent_version"))
    if not was_online:  # audit presence transitions, not every beat
        await record(actor=f"agent:{doc['name']}", event="agent.online", entity_type="agent", entity_id=agent_id,
                     summary=f"Ajan çevrimiçi oldu: {doc['name']}")
    updated = AgentsSQLiteRepository(get_auth_repository().runtime).get_agent(agent_id)
    return to_view(updated)


@router.post("/{agent_id}/revoke", response_model=AgentView)
async def revoke_agent(agent_id: str, admin: dict = Depends(require_admin)) -> AgentView:
    revoked = AgentsSQLiteRepository(get_auth_repository().runtime).revoke(agent_id, utcnow().isoformat(timespec="seconds"))
    result_matched = revoked
    if not result_matched:
        raise HTTPException(status_code=404, detail="Ajan bulunamadı")
    doc = AgentsSQLiteRepository(get_auth_repository().runtime).get_agent(agent_id)
    await record(actor=admin["username"], event="agent.revoked", entity_type="agent", entity_id=agent_id,
                 summary=f"Ajan kimliği iptal edildi: {doc['name']}")
    return to_view(doc)


@router.post("/{agent_id}/rotate-token", response_model=AgentTokenRotated)
async def rotate_agent_token(agent_id: str, admin: dict = Depends(require_admin)) -> AgentTokenRotated:
    doc = AgentsSQLiteRepository(get_auth_repository().runtime).get_agent(agent_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Ajan bulunamadı")
    if doc.get("revoked"):
        raise HTTPException(status_code=409, detail="İptal edilmiş ajanın anahtarı yenilenemez; yeni kayıt kodu oluşturun")
    token = secrets.token_urlsafe(32)
    from lib.agent_tokens import new_token_expiry

    AgentsSQLiteRepository(get_auth_repository().runtime).rotate_token(agent_id, _hash(token), new_token_expiry())
    await record(actor=admin["username"], event="agent.token_rotated", entity_type="agent", entity_id=agent_id,
                 summary=f"Ajan anahtarı yenilendi: {doc['name']}")
    return AgentTokenRotated(agent_id=agent_id, agent_token=token)


@router.get("", response_model=list[AgentView])
async def list_agents(_: dict = Depends(require_user)) -> list[AgentView]:
    docs = AgentsSQLiteRepository(get_auth_repository().runtime).list_agents(200)
    return [to_view(doc) for doc in docs]


@router.get("/{agent_id}", response_model=AgentView)
async def get_agent(agent_id: str, _: dict = Depends(require_user)) -> AgentView:
    doc = AgentsSQLiteRepository(get_auth_repository().runtime).get_agent(agent_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Ajan bulunamadı")
    return to_view(doc)


from lib.capabilities import capability, static  # noqa: E402


@capability("pc_control", "Windows bilgisayar kontrolü", "Bilgisayar", "Dosya, program ve tarayıcı işlemlerini bilgisayarında yürütme", module="agents")
async def _cap_pc(user: dict) -> tuple[str, str]:
    n = AgentsSQLiteRepository(get_auth_repository().runtime).count()
    return "unavailable", f"yürütücü henüz geliştirilmedi ({n} kayıtlı bilgisayar)"


static("camera", "Kamera ve ekran paylaşımı", "Bilgisayar", "Kamerayı veya ekranı görme", module="agents", status="unavailable", detail="henüz geliştirilmedi")
