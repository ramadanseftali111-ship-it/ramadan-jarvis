"""JARVIS manages its own settings from natural language, with server-side authorization, and audits itself.

Flow: POST /assistant/command → secrets masked → keyword gate → LLM turns the sentence into whitelisted ops (JSON) →
every op is validated here. personal ops apply at once and are re-read from the DB (verified); system ops need admin +
a confirmation; critical ops (deletions, key removal) always need confirmation; passwords/API keys are refused in chat.
Diagnostics are admin-only and rate-limited (one run per DIAG_COOLDOWN_SECONDS, atomic).
"""

import json
import logging
import os
import re
import time
from datetime import timedelta, timezone
from typing import Any, get_args

from fastapi import APIRouter, Depends, HTTPException

from lib.audit import record
from lib.auth_store import get_auth_repository
from lib.core_sqlite import AssistantPendingSQLiteRepository
from lib.diagnostics import run_checks
from lib.llm import LlmError, complete, emergent_key
from lib.redact import MASK, PASSWORD_INTENT, redact
from lib.security import require_admin, require_user
from lib.settings_store import get_system, get_user, set_user_section
from models.assistant import AppliedChange, AssistantCommand, AssistantResult, DiagnosticReport, PendingAction, SettingOp
from models.core import utcnow
from models.settings import (AiDefault, AiProviderUpdate, AutomationEnabledUpdate, ConversationSettings, GeneralSettings,
                             InternetSettings, PermissionSettings, SecurityPrefs, VoiceSettings)

log = logging.getLogger("jarvis.assistant")
from lib import model_tracker  # noqa: E402

router = APIRouter(prefix="/assistant", tags=["assistant"])

# Stems, not whole words: Turkish suffixes and consonant drops ("izin" → "iznini") must still match.
NOUNS = re.compile(
    r"(ses|hız|hiz|yavaş|konuşma (?:hız|geçmiş|tur|arşiv)|konuşma sistem|hafıza|hafiza|model|sağlayıcı|otomasyon|ayar|izin|izn|yetki|altyazı|tema|duraklama|yanıt|"
    r"karşılama|açılış|animasyon|routellm|openai|emergent|claude|gemini|gpt|kadın|erkek|geçmiş|panel\w* (?:kapanma|süre)|"
    r"açılış panel|dosya|uygulama|tarayıcı|masaüstü|fare|klavye|internet|web|araştırma|erişim|güvenlik|bildirim|uyarı|"
    r"dişli|simge|şifre|parola)", re.I)
VERBS = re.compile(
    r"(yap|değiştir|degistir|aç|kapat|etkinleştir|devre dışı|ayarla|seç|geç|artır|azalt|düşür|yükselt|sil|temizle|olsun|"
    r"kullan|ver|al|bırak|engelle|durdur|başlat|konuş|kıs|sustur|izin ver)", re.I)
_DIAG_SUBJ = re.compile(r"(sistem|jarvis|kendin|servisler|bağlantılar)", re.I)
_DIAG_PROB = re.compile(r"(çalışmayan|calismayan|çalışmıyor|arıza|ariza|sorun|hata|kontrol|denetle|denetim|test et|tara|teşhis)", re.I)
_DIAG_NOT = re.compile(r"(kod|fonksiyon|program|script|betik|sınav)", re.I)  # "kodumda hata var mı" is a coding question
STATUS_TR = {"ok": "ÇALIŞIYOR", "failing": "ÇALIŞMIYOR", "connection_error": "BAĞLANTI HATASI", "not_configured": "YAPILANDIRILMAMIŞ",
             "not_implemented": "HENÜZ UYGULANMADI", "untestable": "TEST EDİLEMEDİ"}
ABILITY_Q = re.compile(r"(neler yapabil|ne yapabil|neleri yapabil|yeteneklerin|yetenekler(in)? neler|özelliklerin neler|neler biliyorsun|neler yaparsın|ne işe yarıyorsun)", re.I)
COOLDOWN = int(os.environ.get("DIAG_COOLDOWN_SECONDS", "60"))

# personal: key → (section, field, model, label)
PERSONAL: dict[str, tuple[str, str, type, str]] = {}
for _sec, _model, _labels in [
    ("voice", VoiceSettings, {"voice_reply": "Sesli yanıt", "engine": "Ses kaynağı", "openai_voice": "Ses", "tts_model": "Ses kalitesi", "rate": "Konuşma hızı", "pitch": "Ses tonu", "volume": "Ses seviyesi"}),
    ("conversation", ConversationSettings, {"ai_chat": "Yapay zekâ sohbeti", "auto_memory": "Otomatik hafıza kaydı", "history_turns": "Hatırlanan konuşma turu", "reply_length": "Yanıt uzunluğu", "natural_pauses": "Doğal duraklamalar", "pause_ms": "Duraklama süresi", "continuous_voice": "Kesintisiz sesli yanıt"}),
    ("general", GeneralSettings, {"subtitles": "Altyazılar", "boot_animation": "Açılış animasyonu", "greeting": "Karşılama", "gear_rotation": "Ayar simgesi dönüşü", "panel_idle_seconds": "Panel kapanma süresi", "accent": "Tema vurgusu", "startup_panel": "Açılış paneli"}),
]:
    for _f, _l in _labels.items():
        PERSONAL[f"{_sec}.{_f}"] = (_sec, _f, _model, _l)
SYSTEM_BOOL = {"permissions": (PermissionSettings, "İzin"), "internet": (InternetSettings, "İnternet"), "security": (SecurityPrefs, "Güvenlik tercihi")}
CRITICAL = {"memory.clear_all": "Tüm hafıza kayıtlarını sil", "chat.clear_history": "Konuşma arşivini sil", "ai.provider_clear_key": "Sağlayıcı API anahtarını sil"}
NON_ADMIN_OK = {"automation.enabled", "memory.clear_all", "chat.clear_history"}  # own data only (ownership checked below)
REFUSE = {"account.password": "Şifre değişikliği güvenlik nedeniyle yalnızca Ayarlar › Yetkiler ve Güvenlik bölümünden yapılabilir.",
          "ai.api_key": "API anahtarlarını sohbete yazmayın: konuşmalar saklanır. Anahtarı Ayarlar › API Yönetimi'nden girin.",
          "account.users": "Kullanıcı hesapları yalnızca yönetim panelinden yönetilir."}
MASKED_NOTE = "Mesajındaki şifreyi/anahtarı gizledim; yapay zekâya gönderilmedi ve kaydedilmedi."


def is_diagnostic_question(text: str) -> bool:
    return bool(_DIAG_SUBJ.search(text) and _DIAG_PROB.search(text) and not _DIAG_NOT.search(text))


def allowed(op: SettingOp, user: dict) -> bool:
    return op.level == "personal" or user["role"] == "admin" or op.key in NON_ADMIN_OK


async def _context(user: dict) -> str:
    from lib.data_sqlite import AIProvidersSQLiteRepository, AutomationSQLiteRepository
    runtime = get_auth_repository().runtime
    providers = AIProvidersSQLiteRepository(runtime).list()
    automations = AutomationSQLiteRepository(runtime).list()
    if user["role"] != "admin":
        automations = [item for item in automations if item.get("created_by") == user["username"]]
    autos = [{"title": item["title"], "enabled": item["enabled"]} for item in automations]
    providers = [{"slug": item["slug"], "name": item["name"], "models": item["models"], "enabled": item["enabled"]} for item in providers]
    prefs = await get_user(user["id"])
    return json.dumps({"current": prefs.model_dump(), "providers": providers, "automations": autos}, ensure_ascii=False, default=str)


PROMPT = """Görevin: kullanıcının Türkçe cümlesini MERIS ayar işlemlerine çevirmek. SADECE JSON döndür:
{"ops":[{"key":"...","value":...}],"refused":["..."],"not_settings":false}
İzinli anahtarlar:
- Kişisel: voice.voice_reply(bool), voice.engine("openai"|"browser"), voice.openai_voice(kadın: nova|shimmer|coral|sage, erkek: onyx|echo|ash|fable),
  voice.tts_model("tts-1"|"tts-1-hd"), voice.rate(0.5-2.0), voice.pitch(0.5-2.0), voice.volume(0-1),
  conversation.ai_chat(bool), conversation.auto_memory(bool), conversation.history_turns(0-30), conversation.reply_length("short"|"normal"|"detailed"),
  conversation.natural_pauses(bool), conversation.pause_ms(0-1500), conversation.continuous_voice(bool),
  general.subtitles|boot_animation|greeting|gear_rotation(bool), general.panel_idle_seconds(10-180), general.accent("blue"|"cyan"|"ice"), general.startup_panel("none"|"tasks"|"admin"|"system"|"conversation")
- Sistem: ai.default {"provider":slug,"model":model}, ai.provider_enabled {"provider":slug,"enabled":bool}, automation.enabled {"automation":başlık,"enabled":bool},
  permissions.<file_read|file_write|file_delete|app_management|browser|desktop_access|mouse_keyboard>(bool), internet.<internet_access|web_research|browser_link>(bool), security.<security_toasts|robot_security_warning>(bool)
  Eşleştirme: dosya okuma→file_read, dosya yazma/oluşturma→file_write, dosya silme→file_delete, uygulama açma/yönetme→app_management,
  tarayıcı kontrolü→browser, masaüstü/ekran erişimi→desktop_access, fare ve klavye→mouse_keyboard, internet erişimi→internet_access,
  web araştırması→web_research, tarayıcı bağlantısı→browser_link, güvenlik bildirimleri→security_toasts, robotun güvenlik uyarısı→robot_security_warning.
- Kritik: memory.clear_all, chat.clear_history, ai.provider_clear_key {"provider":slug}
- Reddedilecek (refused listesine yaz): account.password, ai.api_key, account.users
Kurallar: "kadın sesi" → voice.openai_voice "nova" + voice.engine "openai" + voice.voice_reply true; "erkek sesi" → "onyx" (aynı şekilde).
"uzun süreli hafızayı etkinleştir" → conversation.auto_memory true ve history_turns 0 ise 10. Hız "1.2x" → 1.2. "daha hızlı/yavaş konuş" → voice.rate mevcut değere ±0.2.
Sayıyı ASLA izin verilen aralığa kırpma veya yuvarlama: kullanıcı hangi sayıyı söylediyse aynen yaz (sunucu doğrular ve kullanıcıya sınırı bildirir).
Model adı belirtilmezse sağlayıcının ilk modelini kullan. Cümle bir ayar isteği değilse {"ops":[],"refused":[],"not_settings":true} döndür.
Mevcut durum ve seçenekler: """


def _parse_json(text: str) -> dict:
    m = re.search(r"\{.*\}", text, re.S)
    return json.loads(m.group(0)) if m else {}


def _fmt(v: Any) -> str:
    if isinstance(v, bool):
        return "açık" if v else "kapalı"
    if isinstance(v, float):
        return f"{v:g}"
    if isinstance(v, dict):
        return " · ".join(_fmt(x) for x in v.values())
    return str(v)


def _limits(model: type, field: str) -> tuple[float | None, float | None, str]:
    f = model.model_fields[field]
    lo = next((m.ge for m in f.metadata if getattr(m, "ge", None) is not None), None)
    hi = next((m.le for m in f.metadata if getattr(m, "le", None) is not None), None)
    if lo is not None and hi is not None:
        return lo, hi, f"izin verilen aralık {_fmt(float(lo))}–{_fmt(float(hi))}"
    opts = get_args(f.annotation)
    return None, None, ("seçenekler: " + ", ".join(map(str, opts))) if opts else ""


def classify(raw: dict, message: str = "") -> SettingOp | str:
    """Whitelist validation → SettingOp, or an error string that states the real limit."""
    key, value = str(raw.get("key", "")), raw.get("value")
    if key in REFUSE:
        return REFUSE[key]
    if key in PERSONAL:
        sec, field, model, label = PERSONAL[key]
        lo, hi, hint = _limits(model, field)
        if lo is not None and isinstance(value, (int, float)) and not isinstance(value, bool):
            # the model sometimes clamps "5x" to 2.0 — compare with the numbers the user actually said
            said = [float(n.replace(",", ".")) for n in re.findall(r"\d+(?:[.,]\d+)?", message)]
            outside = [n for n in said if not lo <= n <= hi]
            if outside and value not in said and value * 100 not in said:
                return f"{label} için {_fmt(outside[0])} geçersiz; {hint}. Ayar değiştirilmedi."
        try:
            model(**{field: value})  # pydantic range/enum validation
        except Exception:
            return f"{label} için {_fmt(value)} geçersiz{'; ' + hint if hint else ''}. Ayar değiştirilmedi."
        return SettingOp(key=key, value=value, label=label, level="personal")
    sec, _, field = key.partition(".")
    if sec in SYSTEM_BOOL and field in SYSTEM_BOOL[sec][0].model_fields and isinstance(value, bool):
        return SettingOp(key=key, value=value, label=f"{SYSTEM_BOOL[sec][1]}: {field}", level="system")
    if key in ("ai.default", "ai.provider_enabled", "automation.enabled") and isinstance(value, dict):
        return SettingOp(key=key, value=value, label={"ai.default": "Varsayılan model", "ai.provider_enabled": "Sağlayıcı durumu", "automation.enabled": "Otomasyon"}[key], level="system")
    if key in CRITICAL:
        return SettingOp(key=key, value=value, label=CRITICAL[key], level="critical")
    return f"Desteklenmeyen ayar: {key}"


async def _provider_id(slug: str) -> str:
    from lib.data_sqlite import AIProvidersSQLiteRepository
    provider = AIProvidersSQLiteRepository(get_auth_repository().runtime).get_slug(slug)
    if not provider:
        providers = AIProvidersSQLiteRepository(get_auth_repository().runtime).list()
        provider = next((item for item in providers if item["name"].lower() == slug.lower()), None)
    if not provider:
        raise HTTPException(status_code=404, detail=f"Sağlayıcı bulunamadı: {slug}")
    return provider["id"]


async def _find_automation(title: str, user: dict) -> dict:
    from lib.data_sqlite import AutomationSQLiteRepository
    matches = AutomationSQLiteRepository(get_auth_repository().runtime).list()
    doc = next((item for item in matches if re.search(re.escape(title), item["title"], re.I)), None)
    if not doc:
        raise HTTPException(status_code=404, detail=f"Otomasyon bulunamadı: {title}")
    if user["role"] != "admin" and doc.get("created_by") != user["username"]:
        raise HTTPException(status_code=403, detail="Bu otomasyon size ait değil")
    return doc


async def _field(collection, doc_id: str, field: str) -> Any:
    return None


async def apply_op(op: SettingOp, user: dict) -> AppliedChange:
    """Applies one op through the SAME route functions the Settings Center uses, then re-reads to verify.
    Never raises: a provider/automation deleted mid-operation becomes a failed change, not an HTTP 500."""
    from routers import ai, automations, chat, memory, settings as st
    try:
        if not allowed(op, user):
            raise HTTPException(status_code=403, detail="Bu işlem yönetici yetkisi gerektirir")
        if op.level == "personal":
            sec, field, model, _ = PERSONAL[op.key]
            current = getattr(await get_user(user["id"]), sec)
            await set_user_section(user["id"], sec, model(**{**current.model_dump(), field: op.value}).model_dump())
            stored = getattr(getattr(await get_user(user["id"]), sec), field)
            verified = stored == model(**{field: op.value}).model_dump()[field]
            await record(actor=f"jarvis:{user['username']}", event="assistant.setting_changed", entity_type="settings", entity_id=user["id"],
                         summary=f"MERIS ayarı değiştirdi: {op.label} → {_fmt(op.value)}", details={"key": op.key, "verified": verified})
            return AppliedChange(key=op.key, label=op.label, value_text=_fmt(op.value), ok=True, verified=verified)
        sec, _, field = op.key.partition(".")
        if sec in SYSTEM_BOOL:
            model, fn = SYSTEM_BOOL[sec][0], {"permissions": st.put_permissions, "internet": st.put_internet, "security": st.put_security}[sec]
            await fn(model(**{**getattr(await get_system(), sec).model_dump(), field: op.value}), user)
            verified = getattr(getattr(await get_system(), sec), field) == op.value
        elif op.key == "ai.default":
            pid = await _provider_id(str(op.value.get("provider", "")))
            await ai.set_default(AiDefault(provider_id=pid, model=op.value.get("model") or None), user)
            verified = (await get_system()).ai_default.provider_id == pid
        elif op.key == "ai.provider_enabled":
            pid = await _provider_id(str(op.value.get("provider", "")))
            await ai.update_provider(pid, AiProviderUpdate(enabled=bool(op.value.get("enabled"))), user)
            provider = AIProvidersSQLiteRepository(get_auth_repository().runtime).get_id(pid)
            verified = bool(provider and provider["enabled"] == bool(op.value.get("enabled")))
        elif op.key == "automation.enabled":
            doc = await _find_automation(str(op.value.get("automation", "")), user)
            await automations.set_enabled(doc["id"], AutomationEnabledUpdate(enabled=bool(op.value.get("enabled"))), user)
            automation = AutomationSQLiteRepository(get_auth_repository().runtime).get(doc["id"])
            verified = bool(automation and automation["enabled"] == bool(op.value.get("enabled")))
        elif op.key == "memory.clear_all":
            await memory.clear_entries(user)
            verified = MemorySQLiteRepository(get_auth_repository().runtime).count_by_kind(user["id"]) == {}
        elif op.key == "chat.clear_history":
            await chat.clear_history(user)
            verified = ChatSQLiteRepository(get_auth_repository().runtime).count(user["id"]) == 0
        elif op.key == "ai.provider_clear_key":
            pid = await _provider_id(str((op.value or {}).get("provider", "")))
            await ai.update_provider(pid, AiProviderUpdate(clear_key=True), user)
            doc = AIProvidersSQLiteRepository(get_auth_repository().runtime).get_id(pid)
            verified = doc is not None and not doc.get("api_key_enc")
        else:
            raise HTTPException(status_code=400, detail="Desteklenmeyen işlem")
        return AppliedChange(key=op.key, label=op.label, value_text=_fmt(op.value), ok=True, verified=verified)
    except HTTPException as exc:
        return AppliedChange(key=op.key, label=op.label, value_text=_fmt(op.value), ok=False, verified=False, error=str(exc.detail))
    except Exception:
        log.exception("assistant op failed: %s", op.key)
        return AppliedChange(key=op.key, label=op.label, value_text=_fmt(op.value), ok=False, verified=False,
                             error="İşlem sırasında beklenmeyen bir hata oluştu (ilgili kayıt silinmiş olabilir)")


def _report(changes: list[AppliedChange]) -> str:
    parts = []
    for c in changes:
        if c.ok and c.verified:
            parts.append(f"{c.label}: {c.value_text} olarak kaydedildi ve doğrulandı")
        elif c.ok:
            parts.append(f"{c.label} kaydedildi ama doğrulanamadı")
        else:
            parts.append(f"{c.label} değiştirilemedi: {c.error}")
    return ". ".join(parts) + "."


async def _claim_diagnostics_slot() -> int:
    """Atomic global cooldown. 0 → caller may run now; otherwise seconds left to wait."""
    now = utcnow()
    runtime = get_auth_repository().runtime
    with runtime.immediate_transaction() as connection:
        row = connection.execute("SELECT until FROM instance WHERE _id='diagnostics_lock'").fetchone()
        until = None
        if row and row["until"]:
            parsed = __import__("datetime").datetime.fromisoformat(row["until"].replace("Z", "+00:00"))
            until = parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
        if until is not None and until > now:
            return max(1, int((until - now).total_seconds()) + 1)
        connection.execute(
            "INSERT INTO instance(_id,instance_id,until) VALUES('diagnostics_lock',NULL,?) "
            "ON CONFLICT(_id) DO UPDATE SET until=excluded.until",
            ((now + timedelta(seconds=COOLDOWN)).isoformat(timespec="seconds"),),
        )
    return 0


@router.post("/command", response_model=AssistantResult)
async def command(body: AssistantCommand, user: dict = Depends(require_user)) -> AssistantResult:
    message, masked = redact(body.message)  # secrets never reach the model, the archive or the audit log
    masked += message.count(MASK)  # the browser already masks before sending
    text = message.lower()
    if PASSWORD_INTENT.search(text) and not is_diagnostic_question(text):
        return AssistantResult(handled=True, reply=" ".join(filter(None, [REFUSE["account.password"], MASKED_NOTE if masked else ""])),
                               refused=[REFUSE["account.password"]])
    if masked:
        return AssistantResult(handled=True, reply=f"{MASKED_NOTE} {REFUSE['ai.api_key']}", refused=[REFUSE["ai.api_key"]])
    if ABILITY_Q.search(text):  # "Neler yapabiliyorsun?" → answered from the live capability registry, never invented
        from lib.capabilities import spoken_guide
        return AssistantResult(handled=True, reply=await spoken_guide(user))
    if model_tracker.is_model_question(text):  # "Hangi yapay zekâ modelini kullanıyorsun?" → provider-verified, never self-described
        reply, _served = await model_tracker.answer_model_question(user)
        return AssistantResult(handled=True, reply=reply)
    if is_diagnostic_question(text):  # "Sistemde çalışmayan bir şey var mı?" → real checks (admin only, rate-limited)
        if user["role"] != "admin":
            return AssistantResult(handled=True, reply="Sistem denetimini yalnızca yönetici başlatabilir.")
        wait = await _claim_diagnostics_slot()
        if wait:
            from lib.core_sqlite import DiagnosticRunsSQLiteRepository
            last = DiagnosticRunsSQLiteRepository(get_auth_repository().runtime).latest()
            note = f"Az önce bir denetim yaptım; yenisini {wait} saniye sonra başlatabilirim."
            return AssistantResult(handled=True, reply=f"{note} Son sonuç: {last['summary']}" if last else note, report_id=last["id"] if last else None)
        report = await _run_diagnostics(user)
        return AssistantResult(handled=True, reply=report.summary, pending=report.pending[0] if report.pending else None, report_id=report.id)
    if not (NOUNS.search(text) and VERBS.search(text)):
        return AssistantResult(handled=False)
    doc = {"kind": "emergent"} if emergent_key() else None
    model = "gemini/gemini-3-flash-preview"
    if not doc:
        from routers.chat import resolve_default
        doc, model, reason = await resolve_default(user["id"])
        if not doc:
            return AssistantResult(handled=True, reply=f"Ayar komutlarını anlamak için yapay zekâ bağlantısı gerekiyor: {reason}.")
    try:
        parsed = _parse_json(await complete(doc, model, PROMPT + await _context(user), [{"role": "user", "content": message}], timeout=40, source="assistant", user_id=user["id"]))
    except (LlmError, ValueError) as exc:
        return AssistantResult(handled=True, reply=f"Ayar komutunu çözümleyemedim: {exc}")
    if parsed.get("not_settings") or (not parsed.get("ops") and not parsed.get("refused")):
        return AssistantResult(handled=False)
    ops, errors = [], [REFUSE.get(r, f"Bu işlem sohbetten yapılamaz: {r}") for r in parsed.get("refused", [])]
    for raw in parsed.get("ops", [])[:8]:
        r = classify(raw if isinstance(raw, dict) else {}, message)
        (ops.append(r) if isinstance(r, SettingOp) else errors.append(r))
    applied = [await apply_op(op, user) for op in ops if op.level == "personal"]
    gated = []
    for op in (o for o in ops if o.level != "personal"):  # never create a confirmation the user could not apply
        if not allowed(op, user):
            if "Sistem ayarlarını değiştirmek için yönetici yetkisi gerekiyor." not in errors:
                errors.append("Sistem ayarlarını değiştirmek için yönetici yetkisi gerekiyor.")
            continue
        if op.key == "automation.enabled":
            try:
                await _find_automation(str((op.value or {}).get("automation", "")), user)
            except HTTPException as exc:
                errors.append(str(exc.detail))
                continue
        gated.append(op)
    pending = None
    if gated:
        level = "critical" if any(op.level == "critical" for op in gated) else "system"
        pending = PendingAction(user_id=user["id"], level=level, ops=gated, summary=" · ".join(o.label if o.level == "critical" else f"{o.label}: {_fmt(o.value)}" for o in gated))
        AssistantPendingSQLiteRepository(get_auth_repository().runtime).create_many([pending.model_dump(mode="json")])
    reply = " ".join(filter(None, [_report(applied) if applied else "", f"Şu işlem onayınızı bekliyor: {pending.summary}." if pending else "", " ".join(errors)]))
    return AssistantResult(handled=True, reply=reply or "Değiştirilecek bir ayar bulamadım.", applied=applied, pending=pending, refused=errors)


async def _load_pending(pending_id: str, user: dict) -> PendingAction:
    doc = AssistantPendingSQLiteRepository(get_auth_repository().runtime).get(pending_id, user["id"])
    if not doc:
        raise HTTPException(status_code=404, detail="Onay bekleyen işlem bulunamadı")
    p = PendingAction(**doc)
    if p.status == "pending" and p.expires_at < utcnow():
        AssistantPendingSQLiteRepository(get_auth_repository().runtime).set_status(p.id, "expired")
        raise HTTPException(status_code=410, detail="Onay süresi doldu; komutu yeniden verin")
    if p.status != "pending":
        raise HTTPException(status_code=409, detail="Bu işlem zaten sonuçlandı")
    return p


@router.get("/pending", response_model=list[PendingAction])
async def list_pending(user: dict = Depends(require_user)) -> list[PendingAction]:
    docs = AssistantPendingSQLiteRepository(get_auth_repository().runtime).list(user["id"], utcnow())
    return [PendingAction(**d) for d in docs]


@router.post("/pending/{pending_id}/confirm", response_model=AssistantResult)
async def confirm(pending_id: str, user: dict = Depends(require_user)) -> AssistantResult:
    p = await _load_pending(pending_id, user)
    if not all(allowed(op, user) for op in p.ops):  # role may have changed since the request
        AssistantPendingSQLiteRepository(get_auth_repository().runtime).set_status(p.id, "cancelled", "yetki yok")
        raise HTTPException(status_code=403, detail="Bu işlemi onaylama yetkiniz yok")
    applied = [await apply_op(op, user) for op in p.ops]  # apply_op re-checks the role for every op
    ok = all(a.ok and a.verified for a in applied)
    AssistantPendingSQLiteRepository(get_auth_repository().runtime).set_status(p.id, "applied" if ok else "failed", _report(applied))
    return AssistantResult(handled=True, reply=_report(applied), applied=applied)


@router.post("/pending/{pending_id}/cancel", response_model=AssistantResult)
async def cancel(pending_id: str, user: dict = Depends(require_user)) -> AssistantResult:
    p = await _load_pending(pending_id, user)
    AssistantPendingSQLiteRepository(get_auth_repository().runtime).set_status(p.id, "cancelled")
    return AssistantResult(handled=True, reply=f"İptal edildi: {p.summary}.")


async def _run_diagnostics(user: dict) -> DiagnosticReport:
    started = time.perf_counter()
    results, pending = await run_checks(user)
    if pending:
        AssistantPendingSQLiteRepository(get_auth_repository().runtime).create_many([p.model_dump(mode="json") for p in pending])
    counts: dict[str, int] = {}
    for r in results:
        counts[r.status] = counts.get(r.status, 0) + 1
    problems = [r for r in results if r.status in ("failing", "connection_error", "not_configured")]
    repairs = sum(1 for r in results if r.repaired)
    summary = (f"{len(results)} kontrol çalıştırdım: {counts.get('ok', 0)} çalışıyor"
               + (f", {len(problems)} sorun var: " + "; ".join(f"{r.name} {STATUS_TR[r.status]} ({(r.cause or r.detail)[:110]})" for r in problems[:4]) if problems else ", çalışmayan bir şey bulmadım")
               + f". {counts.get('not_implemented', 0)} özellik henüz uygulanmadı, {counts.get('untestable', 0)} kontrol tarayıcıda doğrulanmalı."
               + (f" {repairs} güvenli onarım yaptım." if repairs else "") + (f" {len(pending)} onarım onayınızı bekliyor." if pending else ""))
    report = DiagnosticReport(actor=user["username"], results=results, counts=counts, repairs=repairs, pending=pending, summary=summary,
                              duration_ms=int((time.perf_counter() - started) * 1000))
    await record(actor=f"jarvis:{user['username']}", event="assistant.diagnostics", entity_type="system", entity_id=report.id,
                 summary=f"Sistem denetimi: {counts.get('ok', 0)}/{len(results)} çalışıyor, {len(problems)} sorun, {repairs} onarım", details=counts)
    return report


@router.post("/diagnostics", response_model=DiagnosticReport)
async def diagnostics(user: dict = Depends(require_admin)) -> DiagnosticReport:
    wait = await _claim_diagnostics_slot()
    if wait:
        raise HTTPException(status_code=429, detail=f"Sistem denetimi az önce çalıştı; {wait} saniye sonra tekrar deneyin.")
    return await _run_diagnostics(user)


@router.get("/diagnostics/latest", response_model=DiagnosticReport | None)
async def latest(user: dict = Depends(require_admin)) -> DiagnosticReport | None:
    doc = None
    return DiagnosticReport(**doc) if doc else None


from lib.capabilities import static  # noqa: E402

static("settings_chat", "Sohbetten ayar değiştirme", "Ayarlar", "Ses, hız, izinler gibi ayarları konuşarak değiştirme (sistem ayarları onayla)", module="assistant", status="active", detail="")
static("diagnostics", "Sistem denetimi ve onarım", "Sistem", "Bağlantıları test edip güvenli arızaları onarma", module="assistant", status="active", detail="", admin_only=True)
static("web_research", "İnternet araştırması", "İnternet", "Web'de arama yapıp özetleme", module="assistant", status="unavailable", detail="arama servisi bağlanmadı")
