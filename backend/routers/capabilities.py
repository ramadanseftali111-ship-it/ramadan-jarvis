"""GET /api/capability-registry — the live capability catalog for the signed-in user (role-aware)."""

from fastapi import APIRouter, Depends

from lib.capabilities import catalog, spoken_guide
from lib.security import require_user
from models.settings import CapabilityPublic, GreetingReply

router = APIRouter(prefix="/capability-registry", tags=["capability-registry"])


@router.get("", response_model=list[CapabilityPublic])
async def list_capabilities(user: dict = Depends(require_user)) -> list[CapabilityPublic]:
    return await catalog(user)


@router.get("/guide", response_model=GreetingReply)
async def guide(user: dict = Depends(require_user)) -> GreetingReply:
    return GreetingReply(text=await spoken_guide(user), source="local")
