"""Central capability registry. Every module registers what it can do with a resolver that reads the REAL state
(providers, keys, settings, permissions, connected agents, role). The ability guide ("Neler yapabiliyorsun?"),
the chat system prompt and Settings › Yetenek Kataloğu are all fed from here, so a new module that calls
`capability(...)` at import time shows up everywhere automatically.

Statuses: active (works now) · passive (built, turned off by a setting) · disconnected (needs a key/connection)
· unavailable (not built yet, or the user's role does not allow it).
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from models.settings import CapabilityPublic

Resolver = Callable[[dict], Awaitable[tuple[str, str]]]


@dataclass
class Capability:
    id: str
    name: str
    category: str
    description: str
    module: str
    admin_only: bool
    resolve: Resolver


REGISTRY: dict[str, Capability] = {}


def capability(id: str, name: str, category: str, description: str, *, module: str, admin_only: bool = False):
    """Decorator: @capability(...) async def _status(user) -> (status, detail)."""
    def wrap(fn: Resolver) -> Resolver:
        REGISTRY[id] = Capability(id, name, category, description, module, admin_only, fn)
        return fn
    return wrap


def static(id: str, name: str, category: str, description: str, *, module: str, status: str, detail: str, admin_only: bool = False) -> None:
    async def _fixed(_user: dict) -> tuple[str, str]:
        return status, detail
    REGISTRY[id] = Capability(id, name, category, description, module, admin_only, _fixed)


async def catalog(user: dict) -> list[CapabilityPublic]:
    out = []
    for c in REGISTRY.values():
        if c.admin_only and user["role"] != "admin":
            status, detail = "unavailable", "yönetici yetkisi gerekir"
        else:
            try:
                status, detail = await c.resolve(user)
            except Exception as exc:  # a broken resolver must not hide the rest of the catalog
                status, detail = "unavailable", f"durum okunamadı: {str(exc)[:80]}"
        out.append(CapabilityPublic(id=c.id, name=c.name, category=c.category, description=c.description, module=c.module,
                                    status=status, detail=detail, admin_only=c.admin_only))
    # plugin capabilities registered at runtime (Eklentiler) join the catalog automatically — declared, but not executable yet
    from lib.db import db
    for p in await db.plugins.find({}, {"_id": 0, "slug": 1, "name": 1, "enabled": 1, "capabilities": 1}).to_list(200):
        for cap in p.get("capabilities", []):
            out.append(CapabilityPublic(id=f"plugin:{p['slug']}:{cap.get('key', '')}", name=cap.get("name") or cap.get("key", ""), category="Eklentiler",
                                        description=cap.get("description", "") or f"{p['name']} eklentisi", module=f"plugin:{p['slug']}",
                                        status="passive" if not p.get("enabled", True) else "disconnected",
                                        detail="eklenti kapalı" if not p.get("enabled", True) else f"{p['name']} eklentisinde tanımlı; çalıştırıcı bağlı değil"))
    return out


def _names(items: list[CapabilityPublic]) -> str:
    return "; ".join(f"{c.name}" + (f" ({c.detail})" if c.detail else "") for c in items)


async def spoken_guide(user: dict) -> str:
    """Natural Turkish answer to 'Neler yapabiliyorsun?' built only from the live catalog."""
    cat = await catalog(user)
    active = [c for c in cat if c.status == "active"]
    passive = [c for c in cat if c.status == "passive"]
    disc = [c for c in cat if c.status == "disconnected"]
    unav = [c for c in cat if c.status == "unavailable"]
    parts = [f"Şu an gerçekten yapabildiklerim: {'; '.join(c.name for c in active)}."]
    if passive:
        parts.append(f"Hazır ama ayarlardan kapalı olanlar: {_names(passive)}.")
    if disc:
        parts.append(f"Bağlantı bekleyenler: {_names(disc)}.")
    if unav:
        parts.append(f"Henüz yapamadıklarım: {_names(unav)}.")
    return " ".join(parts)


async def prompt_summary(user: dict) -> str:
    """Compact capability state for the chat system prompt (so the model never claims what is not there)."""
    cat = await catalog(user)
    act = ", ".join(c.name for c in cat if c.status == "active")
    rest = ", ".join(f"{c.name} [{ {'passive': 'kapalı', 'disconnected': 'bağlantı yok', 'unavailable': 'yok'}[c.status] }]" for c in cat if c.status != "active")
    return f"Gerçek yeteneklerin (sistem kaydından): AKTİF: {act}. AKTİF OLMAYAN: {rest}. Aktif olmayanları yapabiliyormuş gibi davranma."
