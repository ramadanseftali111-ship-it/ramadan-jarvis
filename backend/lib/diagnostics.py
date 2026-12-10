"""Real self-checks for JARVIS. Every check performs an actual operation (LLM call, TTS synthesis, DB round-trip,
psutil read); nothing is inferred from stored flags alone. Safe repairs (status refresh, automation rescheduling,
personal voice fallback) are applied directly and reported; behaviour-changing fixes become pending confirmations.
"""

import asyncio
import time
import uuid

from lib.automation import next_run, run_due
from lib.db import db
from lib.llm import LlmError, complete, emergent_key, provider_key
from lib.secrets_box import decrypt, encryption_ready
from lib.settings_store import get_system, get_user, set_user_section
from models.assistant import CheckResult, PendingAction, SettingOp
from models.core import utcnow
from models.settings import Automation, MemoryEntry

NOT_IMPLEMENTED = [
    ("web", "İnternet", "Web araştırması", "Arama servisi (Tavily/Brave) henüz bağlanmadı", "internet"),
    ("pc_exec", "Bilgisayar", "Bilgisayarda eylem yürütme", "Windows ajan yürütücüsü bu aşamada devre dışı", "bilgisayar"),
    ("pc_hw", "Donanım", "Windows bilgisayarın donanım/disk bilgisi", "Masaüstü uygulaması henüz paketlenmedi", "donanim"),
    ("agents_rt", "Ajanlar", "Ajan çalıştırma motoru", "Ajan profilleri kayıtlı ama kendi başına görev yürütmüyor", "ajanlar"),
    ("apk_device", "APK", "APK'yı telefona kurma", "Telefon/ADB köprüsü yok", "apk"),
]


async def _check_provider(doc: dict) -> CheckResult:
    cid, name = f"provider:{doc['slug']}", f"Sağlayıcı · {doc['name']}"
    if not doc.get("enabled", True):
        return CheckResult(id=cid, area="Yapay zekâ", name=name, status="not_configured", detail="Devre dışı", section="yapay-zeka",
                           cause="Sağlayıcı kapalı", fix="Kullanmak istiyorsanız Yapay Zekâ Sağlayıcıları bölümünden etkinleştirin")
    if not provider_key(doc):
        return CheckResult(id=cid, area="Yapay zekâ", name=name, status="not_configured", detail="API anahtarı yok", section="api",
                           cause="Anahtar girilmemiş", fix="API Yönetimi bölümünden anahtar girin")
    started = time.perf_counter()
    try:
        await complete(doc, doc["model"], "Kısa cevap ver.", [{"role": "user", "content": "Bağlantı testi. Sadece OK yaz."}], timeout=40, source="test")
        ms = int((time.perf_counter() - started) * 1000)
        await db.ai_providers.update_one({"id": doc["id"]}, {"$set": {"status": "ok", "last_tested_at": utcnow(), "last_latency_ms": ms, "last_error": ""}})
        return CheckResult(id=cid, area="Yapay zekâ", name=name, status="ok", detail=f"{doc['model']} · {ms} ms", section="yapay-zeka")
    except LlmError as exc:
        stale = doc.get("status") == "ok"
        await db.ai_providers.update_one({"id": doc["id"]}, {"$set": {"status": "error", "last_tested_at": utcnow(), "last_latency_ms": None, "last_error": str(exc)}})
        auth = "401" in str(exc) or "403" in str(exc)
        return CheckResult(id=cid, area="Yapay zekâ", name=name, status="failing" if auth else "connection_error", detail=doc["model"],
                           cause=str(exc), section="api" if auth else "yapay-zeka",
                           fix="API anahtarını API Yönetimi'nden yenileyin" if auth else "Adresi/modeli kontrol edin; sağlayıcı geçici olarak erişilemiyor olabilir",
                           repaired=stale, repair_note="Ekranda 'BAĞLI' görünen eski durum 'HATA' olarak düzeltildi" if stale else "")


async def run_checks(user: dict) -> tuple[list[CheckResult], list[PendingAction]]:
    results: list[CheckResult] = []
    pending: list[PendingAction] = []
    providers = await db.ai_providers.find({}, {"_id": 0}).to_list(100)
    system = await get_system()
    prefs = await get_user(user["id"])

    # 1. providers — real calls, in parallel
    prov_results = await asyncio.gather(*[_check_provider(p) for p in providers])
    results.extend(prov_results)
    by_id = {p["id"]: (p, r) for p, r in zip(providers, prov_results)}

    # 2. API keys: encryption + every stored key must decrypt
    bad = [p["name"] for p in providers if p.get("api_key_enc") and decrypt(p["api_key_enc"]) is None]
    if not encryption_ready():
        results.append(CheckResult(id="keys", area="Güvenlik", name="API anahtarı şifreleme", status="not_configured", section="guvenlik",
                                   cause="SETTINGS_ENCRYPTION_KEY tanımlı değil", fix="Sunucu yapılandırmasına şifreleme anahtarı eklenmeli"))
    elif bad:
        results.append(CheckResult(id="keys", area="Güvenlik", name="API anahtarları", status="failing", section="api",
                                   cause=f"Çözülemeyen anahtar: {', '.join(bad)}", fix="Bu sağlayıcıların anahtarını yeniden girin"))
    else:
        n = sum(1 for p in providers if p.get("api_key_enc")) + (1 if emergent_key() else 0)
        results.append(CheckResult(id="keys", area="Güvenlik", name="API anahtarları", status="ok", detail=f"{n} anahtar şifreli ve çözülebilir", section="api"))

    # 3. default model + chat pipeline
    d = system.ai_default
    working = [p for p, r in by_id.values() if r.status == "ok"]
    if not d.provider_id or d.provider_id not in by_id:
        results.append(CheckResult(id="default", area="Yapay zekâ", name="Varsayılan model / sohbet", status="not_configured", section="model",
                                   cause="Varsayılan model seçilmemiş", fix="Model Yönetimi bölümünden çalışan bir sağlayıcı seçin"))
        broken = True
    else:
        p, r = by_id[d.provider_id]
        broken = r.status != "ok"
        results.append(CheckResult(id="default", area="Yapay zekâ", name="Varsayılan model / sohbet", section="model",
                                   status="ok" if not broken else r.status, detail=f"{p['name']} · {d.model}",
                                   cause="" if not broken else f"Varsayılan sağlayıcı çalışmıyor: {r.cause or r.detail}",
                                   fix="" if not broken else "Çalışan bir sağlayıcıya geçilebilir (onayınızla)"))
    if broken and working and user["role"] == "admin":
        alt = working[0]
        pending.append(PendingAction(user_id=user["id"], level="system", source="diagnostics",
                                     summary=f"Varsayılan modeli çalışan sağlayıcıya geçir: {alt['name']} · {alt['model']}",
                                     ops=[SettingOp(key="ai.default", value={"provider": alt["slug"], "model": alt["model"]}, label="Varsayılan model", level="system")]))

    # 4. long-term memory: write → recall → delete (real round-trip)
    probe = f"denetim-{uuid.uuid4().hex[:8]}"
    try:
        from routers.chat import recall
        await db.memory_entries.insert_one(MemoryEntry(user_id=user["id"], kind="note", content=f"Sistem denetimi sınama kaydı {probe}", tags=["denetim"]).model_dump())
        entries, _ = await recall(user["id"], probe)
        found = any(probe in e["content"] for e in entries)
        await db.memory_entries.delete_many({"user_id": user["id"], "content": {"$regex": probe}})
        c = prefs.conversation
        results.append(CheckResult(id="memory", area="Hafıza", name="Uzun süreli hafıza (kaydet → geri çağır → sil)", section="uzun-hafiza",
                                   status="ok" if found else "failing",
                                   detail=f"otomatik kayıt {'açık' if c.auto_memory else 'kapalı'} · {c.history_turns} tur geçmiş",
                                   cause="" if found else "Kaydedilen sınama kaydı geri çağrılamadı", fix="" if found else "Veritabanı dizinlerini kontrol edin"))
    except Exception as exc:
        results.append(CheckResult(id="memory", area="Hafıza", name="Uzun süreli hafıza", status="failing", cause=str(exc)[:200], section="hafiza"))

    # 5. speech synthesis (server) + playback (browser only)
    v = prefs.voice
    if not emergent_key():
        results.append(CheckResult(id="tts", area="Ses", name="Doğal ses üretimi", status="not_configured", section="ses", cause="Emergent anahtarı yok"))
    else:
        try:
            from emergentintegrations.llm.openai import OpenAITextToSpeech
            audio = await asyncio.wait_for(OpenAITextToSpeech(api_key=emergent_key()).generate_speech(text="Sistem denetimi.", model="tts-1", voice=v.openai_voice, speed=v.rate), 30)
            ok = len(audio) > 1000
            results.append(CheckResult(id="tts", area="Ses", name=f"Doğal ses üretimi ({v.openai_voice})", section="ses", status="ok" if ok else "failing",
                                       detail=f"{len(audio)} bayt mp3 · hız {v.rate}×", cause="" if ok else "Boş ses döndü"))
        except Exception as exc:
            note = ""
            repaired = False
            if v.voice_reply and v.engine == "openai":  # personal setting → safe to fix directly
                await set_user_section(user["id"], "voice", v.model_copy(update={"engine": "browser"}).model_dump())
                repaired, note = True, "Sesli yanıt geçici olarak tarayıcı sesine alındı"
            results.append(CheckResult(id="tts", area="Ses", name="Doğal ses üretimi", status="connection_error", section="ses", cause=str(exc)[:200],
                                       fix="Daha sonra tekrar deneyin; Ses Ayarları'ndan doğal sese geri dönebilirsiniz", repaired=repaired, repair_note=note))
    results.append(CheckResult(id="voice_reply", area="Ses", name="Sesli yanıt (tarayıcıda çalma)", status="untestable", section="ses",
                               detail=f"ayar: {'açık' if v.voice_reply else 'kapalı'} · {v.engine}",
                               cause="Sesin hoparlörden çalınması yalnızca tarayıcıda doğrulanabilir", fix="Ses Ayarları › 'Sesi dene' ile dinleyin"))
    results.append(CheckResult(id="voice_input", area="Ses", name="Sesli komut (mikrofon)", status="untestable", section="ses",
                               detail=f"tarayıcı ses tanıması (Chrome/Edge, tr-TR) · mikrofon: {v.microphone_label or 'varsayılan'}",
                               cause="Mikrofon izni ve konuşma tanıma yalnızca tarayıcıda doğrulanabilir",
                               fix="Ana ekranda mikrofon düğmesine basıp konuşun; hata olursa gerçek nedeni ekranda yazar"))

    # 6. hardware + storage (real reads)
    try:
        from routers.machine import _disks, _hardware
        hw = await asyncio.to_thread(_hardware)
        results.append(CheckResult(id="hardware", area="Donanım", name="Donanım bilgileri (sunucu)", status="ok", section="donanim",
                                   detail=f"{hw.cpu_model} · {hw.cpu_logical} çekirdek · RAM %{hw.ram_percent:.0f} · {'GPU yok' if not hw.gpus else hw.gpus[0].name}"))
        disks = await asyncio.to_thread(_disks)
        full = [x for x in disks if x.percent >= 90]
        await db.command("ping")
        results.append(CheckResult(id="storage", area="Depolama", name="Depolama ve veritabanı", section="depolama",
                                   status="failing" if full else "ok", detail=", ".join(f"{x.mount} %{x.percent:.0f}" for x in disks),
                                   cause=f"Disk neredeyse dolu: {', '.join(x.mount for x in full)}" if full else "",
                                   fix="Gereksiz APK ve eski konuşmaları silin" if full else ""))
    except Exception as exc:
        results.append(CheckResult(id="hardware", area="Donanım", name="Donanım / depolama okuma", status="failing", cause=str(exc)[:200], section="donanim"))

    # 7. automations: overdue / unscheduled → safe repair (process due + reschedule)
    autos = [Automation(**a) for a in await db.automations.find({"enabled": True}, {"_id": 0}).to_list(200)]
    now = utcnow()
    overdue = [a for a in autos if a.next_run_at and (now - a.next_run_at).total_seconds() > 20 * 60]
    unscheduled = [a for a in autos if a.next_run_at is None and a.schedule_type != "once"]
    notes = []
    if overdue:
        notes.append(f"{await run_due()} gecikmiş görev eklendi")
    for a in unscheduled:
        await db.automations.update_one({"id": a.id}, {"$set": {"next_run_at": next_run(a, now)}})
    if unscheduled:
        notes.append(f"{len(unscheduled)} otomasyon yeniden planlandı")
    import os
    cron_ok = bool(os.environ.get("WEBHOOK_CRON_SECRET"))
    results.append(CheckResult(id="automation", area="Otomasyon", name="Otomasyon zamanlayıcısı", section="otomasyon",
                               status="ok" if cron_ok else "not_configured", detail=f"{len(autos)} etkin otomasyon",
                               cause="" if cron_ok else "Zamanlayıcı anahtarı tanımlı değil", repaired=bool(notes), repair_note=" · ".join(notes)))

    # 8. permissions enforcement (static map vs. all action kinds) + security config
    from routers.actions import PERMISSION_BY_KIND, RISK_BY_KIND
    missing = [k for k in RISK_BY_KIND if k not in PERMISSION_BY_KIND]
    perms = system.permissions
    results.append(CheckResult(id="permissions", area="Yetkiler", name="İzin denetimi (sunucu tarafı)", section="guvenlik",
                               status="ok" if not missing else "failing",
                               detail=f"kapalı izinler: {', '.join(k for k, v in perms.model_dump().items() if not v) or 'yok'}",
                               cause=f"İzne bağlanmamış eylem türü: {', '.join(missing)}" if missing else ""))
    results.append(CheckResult(id="chat_setting", area="Konuşma", name="Yapay zekâ sohbet ayarı", section="konusma",
                               status="ok" if prefs.conversation.ai_chat else "not_configured",
                               detail="açık" if prefs.conversation.ai_chat else "kapalı", fix="" if prefs.conversation.ai_chat else "Konuşma Sistemi'nden açın"))
    for cid, area, name, cause, section in NOT_IMPLEMENTED:
        results.append(CheckResult(id=cid, area=area, name=name, status="not_implemented", cause=cause, section=section))
    return results, pending
