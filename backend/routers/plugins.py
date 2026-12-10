"""Plugin registry. Registering/enabling a plugin records its manifest; it does NOT connect any third-party service."""

from fastapi import APIRouter, Depends, HTTPException, Response

from lib.audit import record
from lib.security import require_admin
from lib.db import db
from models.core import Capability, CapabilityIn, CapabilityListing, Plugin, PluginCreate, PluginEnabledUpdate, utcnow

router = APIRouter(tags=["plugins"])


def normalise(cap: CapabilityIn) -> Capability:
    # High/critical capabilities always require approval, regardless of what the manifest asks for.
    return Capability(**{**cap.model_dump(), "requires_approval": cap.requires_approval or cap.risk in ("high", "critical")})


async def load(plugin_id: str) -> Plugin:
    doc = await db.plugins.find_one({"id": plugin_id}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=404, detail="Eklenti bulunamadı")
    return Plugin(**doc)


@router.post("/plugins", response_model=Plugin, status_code=201)
async def register_plugin(body: PluginCreate, _: dict = Depends(require_admin)) -> Plugin:
    if await db.plugins.find_one({"slug": body.slug}, {"_id": 1}):
        raise HTTPException(status_code=409, detail="Bu slug ile kayıtlı bir eklenti zaten var")
    keys = [cap.key for cap in body.capabilities]
    if len(keys) != len(set(keys)):
        raise HTTPException(status_code=422, detail="Yetenek anahtarları benzersiz olmalı")
    plugin = Plugin(**{**body.model_dump(), "capabilities": [normalise(c) for c in body.capabilities]})
    await db.plugins.insert_one(plugin.model_dump())
    await record(actor="dashboard", event="plugin.registered", entity_type="plugin", entity_id=plugin.id,
                 summary=f"Eklenti kaydedildi: {plugin.name} v{plugin.version}",
                 details={"slug": plugin.slug, "capabilities": keys})
    return plugin


@router.get("/plugins", response_model=list[Plugin])
async def list_plugins() -> list[Plugin]:
    docs = await db.plugins.find({}, {"_id": 0}).sort("created_at", -1).to_list(500)
    return [Plugin(**doc) for doc in docs]


@router.get("/plugins/{plugin_id}", response_model=Plugin)
async def get_plugin(plugin_id: str) -> Plugin:
    return await load(plugin_id)


@router.patch("/plugins/{plugin_id}", response_model=Plugin)
async def set_plugin_enabled(plugin_id: str, body: PluginEnabledUpdate, _: dict = Depends(require_admin)) -> Plugin:
    plugin = await load(plugin_id)
    if plugin.enabled != body.enabled:
        await db.plugins.update_one({"id": plugin_id}, {"$set": {"enabled": body.enabled, "updated_at": utcnow()}})
        await record(actor="dashboard", event="plugin.enabled" if body.enabled else "plugin.disabled",
                     entity_type="plugin", entity_id=plugin_id,
                     summary=f"Eklenti {'etkinleştirildi' if body.enabled else 'devre dışı bırakıldı'}: {plugin.name}")
    return await load(plugin_id)


@router.post("/plugins/{plugin_id}/capabilities", response_model=Plugin, status_code=201)
async def add_capability(plugin_id: str, body: CapabilityIn, _: dict = Depends(require_admin)) -> Plugin:
    plugin = await load(plugin_id)
    cap = normalise(body)
    result = await db.plugins.update_one(
        {"id": plugin_id, "capabilities.key": {"$ne": cap.key}},
        {"$push": {"capabilities": cap.model_dump()}, "$set": {"updated_at": utcnow()}},
    )
    if result.modified_count == 0:
        raise HTTPException(status_code=409, detail="Bu anahtarla bir yetenek zaten var")
    await record(actor="dashboard", event="capability.added", entity_type="plugin", entity_id=plugin_id,
                 summary=f"Yetenek eklendi: {plugin.name} / {cap.key}", details={"risk": cap.risk})
    return await load(plugin_id)


@router.delete("/plugins/{plugin_id}/capabilities/{key}", response_model=Plugin)
async def remove_capability(plugin_id: str, key: str, _: dict = Depends(require_admin)) -> Plugin:
    plugin = await load(plugin_id)
    result = await db.plugins.update_one(
        {"id": plugin_id}, {"$pull": {"capabilities": {"key": key}}, "$set": {"updated_at": utcnow()}}
    )
    if not any(c.key == key for c in plugin.capabilities) or result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Yetenek bulunamadı")
    await record(actor="dashboard", event="capability.removed", entity_type="plugin", entity_id=plugin_id,
                 summary=f"Yetenek kaldırıldı: {plugin.name} / {key}")
    return await load(plugin_id)


@router.get("/capabilities", response_model=list[CapabilityListing])
async def list_capabilities() -> list[CapabilityListing]:
    plugins = await list_plugins()
    return [
        CapabilityListing(**cap.model_dump(), plugin_id=p.id, plugin_slug=p.slug, plugin_name=p.name, plugin_enabled=p.enabled)
        for p in plugins
        for cap in p.capabilities
    ]


@router.delete("/plugins/{plugin_id}", status_code=204)
async def delete_plugin(plugin_id: str, _: dict = Depends(require_admin)) -> Response:
    plugin = await load(plugin_id)
    await db.plugins.delete_one({"id": plugin_id})
    await record(actor="dashboard", event="plugin.removed", entity_type="plugin", entity_id=plugin_id,
                 summary=f"Eklenti kayıttan silindi: {plugin.name}")
    return Response(status_code=204)
