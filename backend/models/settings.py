"""Settings Center models (Ayarlar Merkezi).

Every model here has a hand-written TS mirror in frontend/src/lib/settings.ts — change both together.
"""

from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field, field_validator, model_validator

from models.core import DUE_DATE, SLUG_PATTERN, Doc, Task, TaskPriority, new_id, utcnow


# ---------- A. General + H. Voice (per user) ----------
Accent = Literal["blue", "cyan", "ice"]
StartupPanel = Literal["none", "tasks", "admin", "conversation", "system"]


class GeneralSettings(BaseModel):
    language: Literal["tr"] = "tr"  # only Turkish ships today
    accent: Accent = "blue"  # Settings Center accent; the holographic main screen keeps its palette
    boot_animation: bool = True
    greeting: bool = True
    subtitles: bool = True
    gear_rotation: bool = True
    panel_idle_seconds: int = Field(default=30, ge=10, le=180)
    startup_panel: StartupPanel = "none"


OpenAiVoice = Literal["nova", "shimmer", "coral", "sage", "alloy", "onyx", "echo", "ash", "fable"]
FEMALE_VOICES = ["nova", "shimmer", "coral", "sage"]
MALE_VOICES = ["onyx", "echo", "ash", "fable"]


class VoiceSettings(BaseModel):
    microphone_id: str = Field(default="", max_length=300)
    microphone_label: str = Field(default="", max_length=300)
    voice_reply: bool = True  # replies are voice-only (no text on screen), so new users hear JARVIS by default
    engine: Literal["openai", "browser", "elevenlabs"] = "openai"  # openai = Emergent key; browser = device voices; elevenlabs = admin's ElevenLabs key
    eleven_voice_id: str = Field(default="", max_length=64)  # "" → the provider's default voice
    always_listen: bool = False  # microphone stays on (wake word "Jarvis") and starts with the app
    openai_voice: OpenAiVoice = "nova"
    tts_model: Literal["tts-1", "tts-1-hd"] = "tts-1"
    voice_name: str = Field(default="", max_length=200)  # browser voice
    rate: float = Field(default=1.0, ge=0.5, le=2.0)
    pitch: float = Field(default=1.0, ge=0.5, le=2.0)  # browser engine only (OpenAI voices have no pitch control)
    volume: float = Field(default=0.8, ge=0.0, le=1.0)


class ConversationSettings(BaseModel):
    ai_chat: bool = True  # unrecognised commands go to the default model
    auto_memory: bool = True  # JARVIS stores durable facts it hears ([[HATIRLA: ...]])
    history_turns: int = Field(default=10, ge=0, le=30)
    reply_length: Literal["short", "normal", "detailed"] = "short"
    natural_pauses: bool = True
    pause_ms: int = Field(default=350, ge=0, le=1500)
    continuous_voice: bool = True  # sentence-by-sentence audio with prefetch, so playback never gaps


class UserSettings(BaseModel):
    general: GeneralSettings = Field(default_factory=GeneralSettings)
    voice: VoiceSettings = Field(default_factory=VoiceSettings)
    conversation: ConversationSettings = Field(default_factory=ConversationSettings)


class ProfileUpdate(BaseModel):
    display_name: str = Field(min_length=1, max_length=80)


# ---------- system-wide (admin) ----------
class PermissionSettings(BaseModel):
    """Enforced on POST /api/actions for the mapped action kinds; desktop/mouse have no executor yet."""
    file_read: bool = True
    file_write: bool = True
    file_delete: bool = True
    app_management: bool = True
    browser: bool = True
    desktop_access: bool = False
    mouse_keyboard: bool = False


class InternetSettings(BaseModel):
    internet_access: bool = False
    web_research: bool = False
    browser_link: bool = False


class SecurityPrefs(BaseModel):
    security_toasts: bool = True
    robot_security_warning: bool = True


class AiDefault(BaseModel):
    provider_id: str | None = None
    model: str | None = None


class SystemSettings(BaseModel):
    permissions: PermissionSettings = Field(default_factory=PermissionSettings)
    internet: InternetSettings = Field(default_factory=InternetSettings)
    security: SecurityPrefs = Field(default_factory=SecurityPrefs)
    ai_default: AiDefault = Field(default_factory=AiDefault)
    ai_routing: "AiRouting" = Field(default_factory=lambda: AiRouting())


RouteTask = Literal["simple", "complex", "coding", "research"]


class AiRoute(BaseModel):
    provider_id: str = ""  # "" → use the default model
    model: str = ""


class AiRouting(BaseModel):
    """Task-based model selection (Model Yönetimi). Context + memory live in our DB, so switching models keeps them."""
    enabled: bool = True
    escalate: bool = True  # on failure try the next stronger usable route, then the default
    simple: AiRoute = Field(default_factory=AiRoute)
    complex: AiRoute = Field(default_factory=AiRoute)
    coding: AiRoute = Field(default_factory=AiRoute)
    research: AiRoute = Field(default_factory=AiRoute)


class AiRouteStatus(BaseModel):
    task: RouteTask
    provider_id: str
    provider_name: str
    model: str
    usable: bool
    reason: str = ""


class AiRoutingView(BaseModel):
    routing: AiRouting
    effective: list[AiRouteStatus]


class RouteTestResult(BaseModel):
    task: RouteTask
    reason: str


class RuntimeInfo(BaseModel):
    mode: str
    session_idle_minutes: int
    session_max_hours: int
    max_user_failures: int
    max_ip_failures: int
    failure_window_minutes: int
    approval_ttl_minutes: int
    encryption_ready: bool


class SettingsBundle(BaseModel):
    user: UserSettings
    system: SystemSettings
    runtime: RuntimeInfo
    can_edit_system: bool


# ---------- B/C. AI providers ----------
ProviderKind = Literal["openai", "routellm", "emergent", "custom"]
ProviderStatus = Literal["untested", "ok", "error", "no_key"]
ENDPOINT = r"^https://[^\s]{4,}$"


def _clean_models(value: list[str] | None) -> list[str] | None:
    if value is None:
        return None
    out = [m.strip() for m in value if m.strip()]
    if len(out) > 30 or any(len(m) > 120 for m in out):
        raise ValueError("En fazla 30 model, her biri en fazla 120 karakter")
    return list(dict.fromkeys(out))


class AiProviderCreate(BaseModel):
    slug: str = Field(pattern=SLUG_PATTERN)
    name: str = Field(min_length=1, max_length=80)
    kind: Literal["openai", "routellm", "custom"] = "custom"
    endpoint_url: str = Field(pattern=ENDPOINT, max_length=500)
    model: str = Field(min_length=1, max_length=120)
    models: list[str] = Field(default_factory=list)
    api_key: str | None = Field(default=None, min_length=8, max_length=500)

    @field_validator("models")
    @classmethod
    def _v_models(cls, v):
        return _clean_models(v)


class AiProviderUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    endpoint_url: str | None = Field(default=None, pattern=ENDPOINT, max_length=500)
    model: str | None = Field(default=None, min_length=1, max_length=120)
    models: list[str] | None = None
    api_key: str | None = Field(default=None, min_length=8, max_length=500)
    clear_key: bool = False
    enabled: bool | None = None

    @field_validator("models")
    @classmethod
    def _v_models(cls, v):
        return _clean_models(v)


class AiProvider(Doc):
    """Public view: the encrypted key never leaves the server, only `has_key` + a short mask."""
    id: str
    slug: str
    name: str
    kind: ProviderKind
    endpoint_url: str
    model: str
    models: list[str] = Field(default_factory=list)
    has_key: bool
    key_mask: str = ""
    enabled: bool = True
    builtin: bool = False
    status: ProviderStatus = "untested"
    last_tested_at: datetime | None = None
    last_latency_ms: int | None = None
    last_error: str = ""
    created_at: datetime
    updated_at: datetime


class AiTestRequest(BaseModel):
    model: str | None = Field(default=None, min_length=1, max_length=120)


class AiTestResult(BaseModel):
    provider_id: str
    ok: bool
    status: ProviderStatus
    model: str
    latency_ms: int | None = None
    message: str
    reply_preview: str = ""


class AiOverview(BaseModel):
    providers: list[AiProvider]
    default: AiDefault
    chat_connected: bool = False  # Jarvis chat is not wired to a model yet (user decision)


# ---------- D. Memory ----------
MemoryKind = Literal["fact", "preference", "note", "profile"]


def _clean_tags(value: list[str] | None) -> list[str] | None:
    if value is None:
        return None
    out = [t.strip().replace("İ", "i").replace("I", "ı").lower() for t in value if t.strip()]  # Turkish-aware lower
    if len(out) > 10 or any(len(t) > 30 for t in out):
        raise ValueError("En fazla 10 etiket, her biri en fazla 30 karakter")
    return list(dict.fromkeys(out))


class MemoryCreate(BaseModel):
    kind: MemoryKind = "note"
    content: str = Field(min_length=1, max_length=2000)
    tags: list[str] = Field(default_factory=list)

    @field_validator("tags")
    @classmethod
    def _v_tags(cls, v):
        return _clean_tags(v)


class MemoryUpdate(BaseModel):
    kind: MemoryKind | None = None
    content: str | None = Field(default=None, min_length=1, max_length=2000)
    tags: list[str] | None = None

    @field_validator("tags")
    @classmethod
    def _v_tags(cls, v):
        return _clean_tags(v)


class MemoryEntry(Doc):
    id: str = Field(default_factory=new_id)
    user_id: str
    kind: MemoryKind
    content: str
    tags: list[str] = Field(default_factory=list)
    source: Literal["manual", "auto"] = "manual"
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class MemoryOverview(BaseModel):
    entries_total: int
    by_kind: dict[str, int]
    tasks_total: int
    tasks_open: int
    tasks_done: int
    conversation_persistent: bool = False
    ai_uses_memory: bool = False


class MemorySearchResult(BaseModel):
    entries: list[MemoryEntry]
    tasks: list[Task]


# ---------- E. Agents ----------
class AiAgentCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    role: str = Field(default="", max_length=80)
    description: str = Field(default="", max_length=600)
    provider_id: str | None = None
    model: str | None = Field(default=None, max_length=120)
    capabilities: list[str] = Field(default_factory=list, max_length=30)
    duties: list[str] = Field(default_factory=list, max_length=20)
    enabled: bool = True


class AiAgentUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    role: str | None = Field(default=None, max_length=80)
    description: str | None = Field(default=None, max_length=600)
    provider_id: str | None = None
    model: str | None = Field(default=None, max_length=120)
    capabilities: list[str] | None = Field(default=None, max_length=30)
    duties: list[str] | None = Field(default=None, max_length=20)
    enabled: bool | None = None


class AiAgent(Doc):
    id: str = Field(default_factory=new_id)
    name: str
    role: str = ""
    description: str = ""
    provider_id: str | None = None
    model: str | None = None
    capabilities: list[str] = Field(default_factory=list)
    duties: list[str] = Field(default_factory=list)
    enabled: bool = True
    runtime: Literal["not_connected"] = "not_connected"  # no execution engine yet: profiles only
    runs: int = 0
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class MachineAgentStats(Doc):
    agent_id: str
    name: str
    hostname: str
    status: Literal["online", "offline", "never_seen"]
    revoked: bool
    last_heartbeat_at: datetime | None = None
    heartbeat_count: int
    actions_total: int
    pending: int
    approved: int
    rejected: int
    expired: int
    last_action_at: datetime | None = None


# ---------- I. Automations ----------
ScheduleType = Literal["daily", "weekly", "monthly", "once"]
TIME = r"^([01]\d|2[0-3]):[0-5]\d$"


class AutomationCreate(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    task_title: str = Field(min_length=1, max_length=200)
    task_description: str = Field(default="", max_length=2000)
    task_priority: TaskPriority = "medium"
    schedule_type: ScheduleType
    time: str = Field(pattern=TIME)
    weekdays: list[int] = Field(default_factory=list)  # 0 = Monday … 6 = Sunday
    day_of_month: int | None = Field(default=None, ge=1, le=28)
    run_date: str | None = Field(default=None, pattern=DUE_DATE)
    timezone: str = Field(default="Europe/Istanbul", max_length=60)
    enabled: bool = True

    @model_validator(mode="after")
    def _check(self):
        try:
            ZoneInfo(self.timezone)
        except Exception as exc:
            raise ValueError("Geçersiz saat dilimi") from exc
        if any(d < 0 or d > 6 for d in self.weekdays):
            raise ValueError("Gün değerleri 0 (Pazartesi) ile 6 (Pazar) arasında olmalı")
        self.weekdays = sorted(set(self.weekdays))
        if self.schedule_type == "weekly" and not self.weekdays:
            raise ValueError("Haftalık plan için en az bir gün seçin")
        if self.schedule_type == "monthly" and self.day_of_month is None:
            raise ValueError("Aylık plan için ayın gününü seçin")
        if self.schedule_type == "once" and not self.run_date:
            raise ValueError("Tek seferlik plan için tarih seçin")
        return self


class AutomationEnabledUpdate(BaseModel):
    enabled: bool


class Automation(Doc):
    id: str = Field(default_factory=new_id)
    title: str
    task_title: str
    task_description: str = ""
    task_priority: TaskPriority = "medium"
    schedule_type: ScheduleType
    time: str
    weekdays: list[int] = Field(default_factory=list)
    day_of_month: int | None = None
    run_date: str | None = None
    timezone: str = "Europe/Istanbul"
    enabled: bool = True
    next_run_at: datetime | None = None
    last_run_at: datetime | None = None
    run_count: int = 0
    created_by: str = ""
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class AutomationRun(Doc):
    id: str = Field(default_factory=new_id)
    automation_id: str
    automation_title: str
    run_at: datetime = Field(default_factory=utcnow)
    trigger: Literal["schedule", "manual"]
    status: Literal["created", "failed"]
    task_id: str | None = None
    task_title: str = ""
    error: str = ""


# ---------- K. APK files ----------
class ApkUpdate(BaseModel):
    label: str = Field(default="", max_length=100)
    notes: str = Field(default="", max_length=500)


class ApkFile(Doc):
    id: str = Field(default_factory=new_id)
    filename: str
    size: int
    sha256: str
    valid_apk: bool
    package_name: str | None = None
    version_name: str | None = None
    version_code: str | None = None
    min_sdk: str | None = None
    label: str = ""
    notes: str = ""
    device_status: Literal["not_connected"] = "not_connected"  # no phone/ADB bridge yet
    uploaded_by: str = ""
    uploaded_at: datetime = Field(default_factory=utcnow)


# ---------- Chat (real model) + long-term conversation memory ----------
class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)


class ConversationMessage(Doc):
    id: str = Field(default_factory=new_id)
    user_id: str
    role: Literal["user", "assistant"]
    text: str
    provider_name: str = ""
    model: str = ""  # requested model (route / default)
    served_model: str = ""  # model the provider reported in its response ("" = not verified)
    created_at: datetime = Field(default_factory=utcnow)


class ChatReply(BaseModel):
    reply: str
    provider_name: str
    model: str  # requested model
    latency_ms: int
    memories_used: int
    history_used: int
    memories_saved: list[str] = Field(default_factory=list)
    redacted: int = 0  # secrets masked in the user's message before it reached the model / archive
    route_task: str = "simple"  # which task route answered (simple | complex | coding | research)
    fallback_used: bool = False  # the routed model failed and the next usable one answered
    served_model: str | None = None  # provider-reported model that produced this reply; None = could not be verified
    model_verified: bool = False


class ModelUse(BaseModel):
    provider_name: str
    requested_model: str
    served_model: str | None = None
    verified: bool
    task: str = ""
    source: str
    at: datetime


class ActiveModel(BaseModel):
    """GET /chat/model — the model that produced the latest answer (provider-verified) + recent per-request history."""
    state: Literal["verified", "unverified", "none"]
    current: ModelUse | None = None
    recent: list[ModelUse] = Field(default_factory=list)
    distinct_recent: list[str] = Field(default_factory=list)


class ChatStatus(BaseModel):
    connected: bool
    provider_name: str = ""
    model: str = ""
    reason: str = ""


class RecallPreview(BaseModel):
    entries: list[MemoryEntry]
    messages: list[ConversationMessage]


# ---------- Speech ----------
class TtsRequest(BaseModel):
    text: str = Field(min_length=1, max_length=600)
    engine: Literal["openai", "elevenlabs"] | None = None  # None → user's setting
    eleven_voice_id: str | None = Field(default=None, max_length=64)
    voice: OpenAiVoice | None = None
    model: Literal["tts-1", "tts-1-hd"] | None = None
    speed: float | None = Field(default=None, ge=0.5, le=2.0)


# ---------- Hardware + storage (read from the machine running the JARVIS server) ----------
class GpuInfo(BaseModel):
    name: str
    memory_total: int | None = None
    driver: str = ""


class HardwareInfo(BaseModel):
    runtime: str
    hostname: str
    os_name: str
    kernel: str
    arch: str
    python: str
    cpu_model: str
    cpu_physical: int | None
    cpu_logical: int
    cpu_freq_mhz: float | None
    cpu_percent: float
    load_avg: list[float]
    cpu_limit_cores: float | None
    ram_total: int
    ram_used: int
    ram_available: int
    ram_percent: float
    container_memory_limit: int | None
    container_memory_used: int | None
    gpus: list[GpuInfo]
    gpu_note: str
    uptime_seconds: int
    read_at: datetime


class DiskInfo(BaseModel):
    mount: str
    device: str
    fstype: str
    total: int
    used: int
    free: int
    percent: float


class JarvisDataUsage(BaseModel):
    db_data_bytes: int
    db_storage_bytes: int
    db_index_bytes: int
    collections: int
    apk_count: int
    apk_bytes: int
    memory_entries: int
    chat_messages: int


class StorageInfo(BaseModel):
    disks: list[DiskInfo]
    jarvis: JarvisDataUsage
    read_at: datetime


class VoiceProviderVoice(BaseModel):
    id: str
    name: str
    gender: str = ""  # male | female | neutral | ""
    accent: str = ""
    age: str = ""
    description: str = ""
    category: str = ""
    preview_url: str = ""


class VoiceProviderPublic(BaseModel):
    slug: Literal["elevenlabs"]
    name: str
    configured: bool
    key_mask: str = ""
    status: Literal["untested", "ok", "error"] = "untested"
    last_error: str = ""
    last_tested_at: datetime | None = None
    model_id: str
    default_voice_id: str = ""
    voices: list[VoiceProviderVoice] = Field(default_factory=list)


class VoiceProviderUpdate(BaseModel):
    api_key: str | None = Field(default=None, min_length=10, max_length=200)
    clear_key: bool = False
    model_id: Literal["eleven_multilingual_v2", "eleven_flash_v2_5", "eleven_turbo_v2_5"] | None = None
    default_voice_id: str | None = Field(default=None, max_length=64)


CapabilityStatus = Literal["active", "passive", "disconnected", "unavailable"]


class CapabilityPublic(BaseModel):
    id: str
    name: str
    category: str
    description: str
    module: str
    status: CapabilityStatus
    detail: str = ""
    admin_only: bool = False


class GreetingReply(BaseModel):
    text: str
    source: Literal["ai", "local"]


SystemSettings.model_rebuild()
