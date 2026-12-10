// Hand-written mirrors of backend/models/settings.py — change both sides in the same edit.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { apiGet } from "@/lib/api";
import { errorMessage, opsKeys } from "@/lib/ops";
import type { Task, TaskPriority } from "@/lib/ops";

// ---------- A. General + H. Voice (per user) ----------
export type Accent = "blue" | "cyan" | "ice";
export type StartupPanel = "none" | "tasks" | "admin" | "conversation" | "system";
export interface GeneralSettings {
  language: "tr";
  accent: Accent;
  boot_animation: boolean;
  greeting: boolean;
  subtitles: boolean;
  gear_rotation: boolean;
  panel_idle_seconds: number;
  startup_panel: StartupPanel;
}
export type OpenAiVoice = "nova" | "shimmer" | "coral" | "sage" | "alloy" | "onyx" | "echo" | "ash" | "fable";
export interface VoiceSettings {
  microphone_id: string; microphone_label: string; voice_reply: boolean; engine: "openai" | "browser" | "elevenlabs"; eleven_voice_id: string; always_listen: boolean; openai_voice: OpenAiVoice;
  tts_model: "tts-1" | "tts-1-hd"; voice_name: string; rate: number; pitch: number; volume: number;
}
export interface ConversationSettings {
  ai_chat: boolean; auto_memory: boolean; history_turns: number; reply_length: "short" | "normal" | "detailed";
  natural_pauses: boolean; pause_ms: number; continuous_voice: boolean;
}
export interface UserSettings { general: GeneralSettings; voice: VoiceSettings; conversation: ConversationSettings }
export interface ProfileUpdate { display_name: string }

// ---------- system-wide ----------
export interface PermissionSettings {
  file_read: boolean; file_write: boolean; file_delete: boolean; app_management: boolean; browser: boolean; desktop_access: boolean; mouse_keyboard: boolean;
}
export type PermissionKey = keyof PermissionSettings;
export interface InternetSettings { internet_access: boolean; web_research: boolean; browser_link: boolean }
export interface SecurityPrefs { security_toasts: boolean; robot_security_warning: boolean }
export interface AiDefault { provider_id: string | null; model: string | null }
export interface SystemSettings { permissions: PermissionSettings; internet: InternetSettings; security: SecurityPrefs; ai_default: AiDefault; ai_routing: AiRouting }
export type RouteTask = "simple" | "complex" | "coding" | "research";
export interface AiRoute { provider_id: string; model: string }
export interface AiRouting { enabled: boolean; escalate: boolean; simple: AiRoute; complex: AiRoute; coding: AiRoute; research: AiRoute }
export interface AiRouteStatus { task: RouteTask; provider_id: string; provider_name: string; model: string; usable: boolean; reason: string }
export interface AiRoutingView { routing: AiRouting; effective: AiRouteStatus[] }
export interface RouteTestResult { task: RouteTask; reason: string }
export interface VoiceProviderVoice { id: string; name: string; gender: string; accent: string; age: string; description: string; category: string; preview_url: string }
export type ElevenModel = "eleven_multilingual_v2" | "eleven_flash_v2_5" | "eleven_turbo_v2_5";
export interface VoiceProviderPublic { slug: "elevenlabs"; name: string; configured: boolean; key_mask: string; status: "untested" | "ok" | "error"; last_error: string; last_tested_at: string | null; model_id: string; default_voice_id: string; voices: VoiceProviderVoice[] }
export interface VoiceProviderUpdate { api_key?: string | null; clear_key?: boolean; model_id?: ElevenModel | null; default_voice_id?: string | null }
export type CapabilityStatus = "active" | "passive" | "disconnected" | "unavailable";
export interface CapabilityPublic { id: string; name: string; category: string; description: string; module: string; status: CapabilityStatus; detail: string; admin_only: boolean }
export interface GreetingReply { text: string; source: "ai" | "local" }
export interface RuntimeInfo {
  mode: string; session_idle_minutes: number; session_max_hours: number; max_user_failures: number; max_ip_failures: number;
  failure_window_minutes: number; approval_ttl_minutes: number; encryption_ready: boolean;
}
export interface SettingsBundle { user: UserSettings; system: SystemSettings; runtime: RuntimeInfo; can_edit_system: boolean }

// ---------- B/C. AI providers ----------
export type ProviderKind = "openai" | "routellm" | "emergent" | "custom";
export type ProviderStatus = "untested" | "ok" | "error" | "no_key";
export interface AiProviderCreate { slug: string; name: string; kind: "openai" | "routellm" | "custom"; endpoint_url: string; model: string; models: string[]; api_key?: string | null }
export interface AiProviderUpdate { name?: string; endpoint_url?: string; model?: string; models?: string[]; api_key?: string; clear_key?: boolean; enabled?: boolean }
export interface AiProvider {
  id: string; slug: string; name: string; kind: ProviderKind; endpoint_url: string; model: string; models: string[];
  has_key: boolean; key_mask: string; enabled: boolean; builtin: boolean; status: ProviderStatus;
  last_tested_at: string | null; last_latency_ms: number | null; last_error: string; created_at: string; updated_at: string;
}
export interface AiTestRequest { model?: string | null }
export interface AiTestResult { provider_id: string; ok: boolean; status: ProviderStatus; model: string; latency_ms: number | null; message: string; reply_preview: string }
export interface AiOverview { providers: AiProvider[]; default: AiDefault; chat_connected: boolean }

// ---------- D. Memory ----------
export type MemoryKind = "fact" | "preference" | "note" | "profile";
export interface MemoryCreate { kind: MemoryKind; content: string; tags: string[] }
export interface MemoryUpdate { kind?: MemoryKind; content?: string; tags?: string[] }
export interface MemoryEntry { id: string; user_id: string; kind: MemoryKind; content: string; tags: string[]; source: "manual" | "auto"; created_at: string; updated_at: string }
export interface MemoryOverview {
  entries_total: number; by_kind: Record<string, number>; tasks_total: number; tasks_open: number; tasks_done: number;
  conversation_persistent: boolean; ai_uses_memory: boolean;
}
export interface MemorySearchResult { entries: MemoryEntry[]; tasks: Task[] }

// ---------- E. Agents ----------
export interface AiAgentCreate {
  name: string; role: string; description: string; provider_id: string | null; model: string | null; capabilities: string[]; duties: string[]; enabled: boolean;
}
export type AiAgentUpdate = Partial<AiAgentCreate>;
export interface AiAgent extends AiAgentCreate { id: string; runtime: "not_connected"; runs: number; created_at: string; updated_at: string }
export interface MachineAgentStats {
  agent_id: string; name: string; hostname: string; status: "online" | "offline" | "never_seen"; revoked: boolean;
  last_heartbeat_at: string | null; heartbeat_count: number; actions_total: number; pending: number; approved: number; rejected: number; expired: number; last_action_at: string | null;
}

// ---------- I. Automations ----------
export type ScheduleType = "daily" | "weekly" | "monthly" | "once";
export interface AutomationCreate {
  title: string; task_title: string; task_description: string; task_priority: TaskPriority; schedule_type: ScheduleType; time: string;
  weekdays: number[]; day_of_month: number | null; run_date: string | null; timezone: string; enabled: boolean;
}
export interface AutomationEnabledUpdate { enabled: boolean }
export interface Automation extends AutomationCreate {
  id: string; next_run_at: string | null; last_run_at: string | null; run_count: number; created_by: string; created_at: string; updated_at: string;
}
export interface AutomationRun {
  id: string; automation_id: string; automation_title: string; run_at: string; trigger: "schedule" | "manual"; status: "created" | "failed"; task_id: string | null; task_title: string; error: string;
}

// ---------- K. APK ----------
export interface ApkUpdate { label: string; notes: string }
export interface ApkFile {
  id: string; filename: string; size: number; sha256: string; valid_apk: boolean; package_name: string | null; version_name: string | null;
  version_code: string | null; min_sdk: string | null; label: string; notes: string; device_status: "not_connected"; uploaded_by: string; uploaded_at: string;
}

// ---------- query keys + hooks ----------
export const settingsKeys = {
  all: ["settings"] as const,
  bundle: ["settings", "bundle"] as const,
  ai: ["settings", "ai"] as const,
  memoryOverview: ["settings", "memory", "overview"] as const,
  memory: ["settings", "memory", "list"] as const,
  memorySearch: (q: string) => ["settings", "memory", "search", q] as const,
  aiAgents: ["settings", "ai-agents"] as const,
  machines: ["settings", "machines"] as const,
  automations: ["settings", "automations"] as const,
  runs: ["settings", "automation-runs"] as const,
  apks: ["settings", "apks"] as const,
};

export function useSettings(enabled = true) {
  return useQuery({ queryKey: settingsKeys.bundle, queryFn: () => apiGet<SettingsBundle>("/settings"), enabled, retry: false, staleTime: 10_000 });
}

/** Every Settings Center write: toast on success/failure, then refresh settings + live ops data. */
export function useSettingsMutation<TVars, TResult>(fn: (vars: TVars) => Promise<TResult>, successText?: string, onDone?: (r: TResult) => void) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: (r) => { if (successText) toast.success(successText); onDone?.(r); },
    onError: (error) => { toast.error(errorMessage(error)); },
    onSettled: () => { void qc.invalidateQueries({ queryKey: settingsKeys.all }); void qc.invalidateQueries({ queryKey: opsKeys.all }); },
  });
}

export const PROVIDER_STATUS_LABEL: Record<ProviderStatus, string> = { untested: "TEST EDİLMEDİ", ok: "BAĞLI", error: "HATA", no_key: "ANAHTAR YOK" };
export const MEMORY_KIND_LABEL: Record<MemoryKind, string> = { fact: "Bilgi", preference: "Tercih", note: "Not", profile: "Kullanıcı bilgisi" };
export const WEEKDAY_SHORT = ["Pzt", "Sal", "Çar", "Per", "Cum", "Cmt", "Paz"];

export function describeSchedule(a: Pick<AutomationCreate, "schedule_type" | "time" | "weekdays" | "day_of_month" | "run_date">): string {
  if (a.schedule_type === "daily") return `Her gün ${a.time}`;
  if (a.schedule_type === "weekly") return `Her ${a.weekdays.map((d) => WEEKDAY_SHORT[d]).join(", ")} ${a.time}`;
  if (a.schedule_type === "monthly") return `Her ayın ${a.day_of_month}. günü ${a.time}`;
  return `${(a.run_date ?? "").split("-").reverse().join(".")} ${a.time} (tek sefer)`;
}

export function formatBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  if (n < 1024 ** 3) return `${(n / 1024 / 1024).toFixed(1)} MB`;
  return `${(n / 1024 ** 3).toFixed(n < 1024 ** 4 ? 1 : 0)} GB`;
}

// ---------- Chat + long-term conversation memory ----------
export interface ChatRequest { message: string }
export interface ConversationMessage { id: string; user_id: string; role: "user" | "assistant"; text: string; provider_name: string; model: string; served_model: string; created_at: string }
export interface ChatReply { reply: string; provider_name: string; model: string; latency_ms: number; memories_used: number; history_used: number; memories_saved: string[]; redacted: number; route_task: string; fallback_used: boolean; served_model: string | null; model_verified: boolean }
// GET /chat/model — mirrors models/settings.py ModelUse / ActiveModel (provider-reported model per request)
export interface ModelUse { provider_name: string; requested_model: string; served_model: string | null; verified: boolean; task: string; source: string; at: string }
export interface ActiveModel { state: "verified" | "unverified" | "none"; current: ModelUse | null; recent: ModelUse[]; distinct_recent: string[] }
export const activeModelKey = ["chat", "active-model"] as const;
export interface ChatStatus { connected: boolean; provider_name: string; model: string; reason: string }
export interface RecallPreview { entries: MemoryEntry[]; messages: ConversationMessage[] }
export interface TtsRequest { text: string; engine?: "openai" | "elevenlabs" | null; eleven_voice_id?: string | null; voice?: OpenAiVoice | null; model?: "tts-1" | "tts-1-hd" | null; speed?: number | null }

// ---------- Hardware + storage ----------
export interface GpuInfo { name: string; memory_total: number | null; driver: string }
export interface HardwareInfo {
  runtime: string; hostname: string; os_name: string; kernel: string; arch: string; python: string; cpu_model: string;
  cpu_physical: number | null; cpu_logical: number; cpu_freq_mhz: number | null; cpu_percent: number; load_avg: number[]; cpu_limit_cores: number | null;
  ram_total: number; ram_used: number; ram_available: number; ram_percent: number; container_memory_limit: number | null; container_memory_used: number | null;
  gpus: GpuInfo[]; gpu_note: string; uptime_seconds: number; read_at: string;
}
export interface DiskInfo { mount: string; device: string; fstype: string; total: number; used: number; free: number; percent: number }
export interface JarvisDataUsage { db_data_bytes: number; db_storage_bytes: number; db_index_bytes: number; collections: number; apk_count: number; apk_bytes: number; memory_entries: number; chat_messages: number }
export interface StorageInfo { disks: DiskInfo[]; jarvis: JarvisDataUsage; read_at: string }

export const chatStatusKey = ["settings", "chat-status"] as const;
export const FEMALE_VOICES: OpenAiVoice[] = ["nova", "shimmer", "coral", "sage"];
export const MALE_VOICES: OpenAiVoice[] = ["onyx", "echo", "ash", "fable"];
export const VOICE_LABEL: Record<OpenAiVoice, string> = {
  nova: "Nova · enerjik", shimmer: "Shimmer · parlak", coral: "Coral · sıcak", sage: "Sage · ölçülü", alloy: "Alloy · nötr",
  onyx: "Onyx · derin, otoriter", echo: "Echo · sakin", ash: "Ash · net", fable: "Fable · anlatıcı",
};
