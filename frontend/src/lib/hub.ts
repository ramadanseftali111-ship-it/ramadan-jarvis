// TS mirrors of backend/models/hub.py — keep both in sync by hand.
import { useQuery } from "@tanstack/react-query";
import { apiGet } from "@/lib/api";

export type Method = "api" | "oauth" | "rest" | "webhook" | "url" | "browser" | "desktop" | "internal";
export type ConnStatus = "test_mode" | "connected" | "error" | "needs_user" | "configured";
export type OpKind = "read" | "draft" | "write";
export type Risk = "low" | "medium" | "high" | "critical";
export type AgentState = "idle" | "running" | "stopped" | "error" | "disabled";
export type HubTaskStatus = "queued" | "running" | "awaiting_approval" | "succeeded" | "failed" | "cancelled" | "rejected";
export type DataMode = "live" | "test" | "internal" | "none";
export type LiveSupport = "real" | "partial" | "none" | "internal";

export interface CredField { key: string; label: string; secret: boolean; required: boolean; placeholder: string }
export interface OpDef { key: string; name: string; kind: OpKind; risk: Risk; approval: boolean; live: boolean; schedulable: boolean; admin_only: boolean; desc: string }
export interface MethodState { method: Method; available: boolean; note: string }

export interface PlatformCard {
  slug: string; name: string; category: string; icon: string; color: string; methods: Method[]; auth: string;
  live_support: LiveSupport; live_note: string; platform_limits: string; docs_url: string;
  agent_slug: string | null; agent_state: AgentState | null; agent_enabled: boolean;
  status: ConnStatus; status_note: string; last_tested_at: string | null;
}
export interface PlatformDetail extends PlatformCard {
  fields: CredField[]; config: Record<string, string>; secret_masks: Record<string, string>; granted_scopes: string[];
  oauth_ready: boolean; oauth_connected: boolean; webhook_url: string; browser_allowed: boolean; method_states: MethodState[]; ops: OpDef[];
}
export interface ConnectionUpdate { values: Record<string, string>; clear: string[]; browser_allowed?: boolean | null }
export interface ConnectionTestResult { ok: boolean; status: ConnStatus; message: string; method: string; granted_scopes: string[] }
export interface OAuthStart { authorize_url: string }

export interface AgentSchedule { enabled: boolean; every_minutes: number; ops: string[]; next_run_at: string | null }
export interface AgentStats { tasks_total: number; succeeded: number; failed: number; avg_ms: number; last_run_at: string | null; last_error: string }
export interface AgentView {
  slug: string; name: string; platform_slug: string; category: string; expertise: string; instructions: string; enabled: boolean; state: AgentState;
  permissions: Record<string, boolean>; schedule: AgentSchedule; stats: AgentStats; handoff_to: string[]; ops: OpDef[]; data_mode: DataMode;
  queued: number; pending_approvals: number;
}
export interface AgentControl { action: "stop" | "start" | "restart" }
export interface AgentUpdate { enabled?: boolean; instructions?: string; permissions?: Record<string, boolean>; schedule_enabled?: boolean; every_minutes?: number; schedule_ops?: string[] }
export interface AgentMemoryEntry { id: string; agent_slug: string; kind: "result" | "note" | "handoff"; content: string; task_id: string | null; created_at: string }

export interface HubTaskCreate { agent_slug: string; op: string; input: Record<string, unknown> }
export interface HubTaskResult { summary?: string; metrics?: Record<string, unknown>; items?: Record<string, unknown>[]; draft?: string }
export interface HubTask {
  id: string; agent_slug: string; op: string; op_name: string; input: Record<string, unknown>; status: HubTaskStatus; progress: number; progress_note: string;
  method: string; environment: "cloud" | "desktop"; data_mode: DataMode; result: HubTaskResult | null; error: string; requires_approval: boolean; approved: boolean;
  approval_id: string | null; parent_id: string | null; run_id: string | null; origin: "user" | "jarvis" | "schedule" | "webhook" | "handoff"; created_by: string;
  attempts: number; created_at: string; started_at: string | null; finished_at: string | null; duration_ms: number | null;
}
export interface Approval {
  id: string; task_id: string; agent_slug: string; op: string; title: string; summary: string; risk: Risk; payload: Record<string, unknown>; data_mode: DataMode;
  status: "pending" | "approved" | "rejected" | "expired"; created_at: string; expires_at: string; decided_by: string; decided_at: string | null; note: string;
}
export interface ApprovalDecision { decision: "approved" | "rejected"; note: string }
export interface ActivityEntry { id: string; agent_slug: string; platform_slug: string; task_id: string | null; level: "info" | "warn" | "error"; event: string; message: string; at: string }
export interface HandoffEntry { id: string; from_agent: string; to_agent: string; kind: "handoff" | "request" | "response"; task_id: string | null; child_task_id: string | null; summary: string; at: string }
export interface WebhookEvent { id: string; platform_slug: string; topic: string; verified: boolean; payload_preview: string; task_ids: string[]; received_at: string }
export interface PlanStep { agent_slug: string; op: string; input: Record<string, unknown>; reason: string }
export interface HubRun { id: string; message: string; planner: "ai" | "rules"; plan: PlanStep[]; task_ids: string[]; status: "running" | "done" | "partial"; summary: string; created_by: string; created_at: string }
export interface OrchestrateRequest { message: string; wait_seconds?: number }
export interface OrchestrateReply { handled: boolean; reply: string; run: HubRun | null; tasks: HubTask[] }
export interface HubHealth {
  worker_alive: boolean; worker_heartbeat_at: string | null; browser_engine: "ready" | "missing"; queue_depth: number; running: number; awaiting_approval: number;
  failed_24h: number; agents_total: number; agents_enabled: number; agents_error: number; connections_live: number; connections_test: number; connections_error: number;
}
export interface EnvironmentState { id: "cloud" | "desktop"; name: string; online: boolean; note: string; counts: Record<"queued" | "running" | "failed" | "succeeded", number>; last_error: string }

// GET /hub/security-check (admin) — mirrors models/hub.py HubSecurityCheck / WebhookSecretState
export interface WebhookSecretState {
  slug: string;
  name: string;
  webhook_url_created: boolean;
  secret_set: boolean;
  state: "ready" | "blocked" | "not_configured";
}
export interface HubSecurityCheck {
  netguard_test_allow_env: boolean;
  netguard_test_allow_effective: boolean;
  browser_engine: "ready" | "missing";
  webhooks: WebhookSecretState[];
}

export const hubKeys = {
  all: ["hub"] as const,
  platforms: ["hub", "platforms"] as const,
  platform: (slug: string) => ["hub", "platform", slug] as const,
  agents: ["hub", "agents"] as const,
  tasks: (agent?: string) => ["hub", "tasks", agent ?? "all"] as const,
  approvals: ["hub", "approvals"] as const,
  activity: (agent?: string) => ["hub", "activity", agent ?? "all"] as const,
  errors: (agent?: string) => ["hub", "errors", agent ?? "all"] as const,
  handoffs: ["hub", "handoffs"] as const,
  health: ["hub", "health"] as const,
  envs: ["hub", "envs"] as const,
  memory: (slug: string) => ["hub", "memory", slug] as const,
  events: (slug?: string) => ["hub", "events", slug ?? "all"] as const,
  runs: ["hub", "runs"] as const,
};

const live = { refetchInterval: 3000 };
export const usePlatforms = () => useQuery({ queryKey: hubKeys.platforms, queryFn: () => apiGet<PlatformCard[]>("/hub/platforms"), ...live });
export const usePlatform = (slug: string) => useQuery({ queryKey: hubKeys.platform(slug), queryFn: () => apiGet<PlatformDetail>(`/hub/platforms/${slug}`), refetchInterval: 5000 });
export const useAgents = () => useQuery({ queryKey: hubKeys.agents, queryFn: () => apiGet<AgentView[]>("/hub/agents"), ...live });
export const useHubTasks = (agent?: string) => useQuery({ queryKey: hubKeys.tasks(agent), queryFn: () => apiGet<HubTask[]>(`/hub/tasks?limit=60${agent ? `&agent=${agent}` : ""}`), refetchInterval: 2000 });
export const useApprovals = () => useQuery({ queryKey: hubKeys.approvals, queryFn: () => apiGet<Approval[]>("/hub/approvals"), ...live });
export const useActivity = (agent?: string) => useQuery({ queryKey: hubKeys.activity(agent), queryFn: () => apiGet<ActivityEntry[]>(`/hub/activity?limit=60${agent ? `&agent=${agent}` : ""}`), ...live });
export const useHubErrors = (agent?: string) => useQuery({ queryKey: hubKeys.errors(agent), queryFn: () => apiGet<ActivityEntry[]>(`/hub/errors${agent ? `?agent=${agent}` : ""}`), ...live });
export const useHandoffs = (enabled = true) => useQuery({ queryKey: hubKeys.handoffs, queryFn: () => apiGet<HandoffEntry[]>("/hub/handoffs"), enabled, ...live });
export const useHubHealth = () => useQuery({ queryKey: hubKeys.health, queryFn: () => apiGet<HubHealth>("/hub/health"), ...live });
export const useEnvironments = () => useQuery({ queryKey: hubKeys.envs, queryFn: () => apiGet<EnvironmentState[]>("/hub/environments"), ...live });
// memory, webhook events and handoffs are admin-only on the server (least privilege) — operators never request them
export const useAgentMemory = (slug: string, enabled = true) => useQuery({ queryKey: hubKeys.memory(slug), queryFn: () => apiGet<AgentMemoryEntry[]>(`/hub/agents/${slug}/memory`), enabled, refetchInterval: 5000 });
export const useEvents = (slug?: string, enabled = true) => useQuery({ queryKey: hubKeys.events(slug), queryFn: () => apiGet<WebhookEvent[]>(`/hub/events${slug ? `?slug=${slug}` : ""}`), enabled, refetchInterval: 5000 });

export const CATEGORIES: { id: string; name: string }[] = [
  { id: "social", name: "Sosyal Medya" }, { id: "messaging", name: "Mesajlaşma" }, { id: "ads", name: "Reklam Yönetimi" }, { id: "ecommerce", name: "E-Ticaret" },
  { id: "websites", name: "Web Siteleri" }, { id: "logistics", name: "Kargo ve Lojistik" }, { id: "finance", name: "Finans ve Faturalandırma" },
  { id: "office", name: "Ofis ve Verimlilik" }, { id: "other", name: "Diğer Uygulamalar" },
];
export const CONN_LABEL: Record<ConnStatus, string> = { connected: "BAĞLI", configured: "TEST BEKLİYOR", test_mode: "BAĞLI DEĞİL", error: "HATA", needs_user: "YARDIM GEREKLİ" };
export const CONN_CHIP: Record<ConnStatus, "ok" | "warn" | "off" | "error" | "info"> = { connected: "ok", configured: "info", test_mode: "off", error: "error", needs_user: "warn" };
export const AGENT_LABEL: Record<AgentState, string> = { idle: "Hazır", running: "Çalışıyor", stopped: "Durduruldu", error: "Hata", disabled: "Devre dışı" };
export const TASK_LABEL: Record<HubTaskStatus, string> = { queued: "Sırada", running: "Çalışıyor", awaiting_approval: "Onay bekliyor", succeeded: "Tamamlandı", failed: "Başarısız", cancelled: "İptal", rejected: "Reddedildi" };
export const TASK_CHIP: Record<HubTaskStatus, "ok" | "warn" | "off" | "error" | "info"> = { queued: "info", running: "info", awaiting_approval: "warn", succeeded: "ok", failed: "error", cancelled: "off", rejected: "off" };
export const METHOD_LABEL: Record<Method, string> = { api: "API", oauth: "OAuth 2.0", rest: "REST / HTTP", webhook: "Webhook", url: "URL", browser: "Tarayıcı otomasyonu", desktop: "Windows masaüstü", internal: "Dahili" };
export const RISK_LABEL: Record<Risk, string> = { low: "Düşük", medium: "Orta", high: "Yüksek", critical: "Kritik" };
export const ORIGIN_LABEL: Record<HubTask["origin"], string> = { user: "Kullanıcı", jarvis: "JARVIS", schedule: "Zamanlayıcı", webhook: "Webhook", handoff: "Ajan devri" };

/** Agent state shown to the user: an agent on a disconnected platform is on standby, whatever its stored state is. */
export function agentBadge(card: Pick<PlatformCard, "agent_slug" | "agent_state" | "status">): { label: string; tone: "ok" | "warn" | "off" | "error" | "info" } {
  if (!card.agent_slug) return { label: "Ajan yok", tone: "off" };
  if (card.agent_state === "disabled") return { label: "Ajan devre dışı", tone: "off" };
  if (card.agent_state === "stopped") return { label: "Ajan durduruldu", tone: "warn" };
  if (card.status !== "connected") return { label: "Ajan beklemede", tone: "off" };
  if (card.agent_state === "running") return { label: "Ajan çalışıyor", tone: "info" };
  if (card.agent_state === "error") return { label: "Ajan hata verdi", tone: "error" };
  return { label: "Ajan hazır", tone: "ok" };
}

export const HUB_INTENT = /(ajan|instagram|facebook|whatsapp|tiktok|youtube|reklam|kampanya|roas|bütçe öneri|shopify|woocommerce|trendyol|hepsiburada|sipariş|kargo|gönderi|fatura|ödeme|müşteri sor|web site|sitemi|siteyi|yorum|içerik perform|stok|ürünler)/i;
