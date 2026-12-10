// Hand-written mirrors of backend/models/core.py — change both sides in the same edit.
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { ApiError } from "@/lib/api";

// ---------- Tasks ----------
export type TaskStatus = "todo" | "in_progress" | "done" | "cancelled";
export type TaskPriority = "low" | "medium" | "high";

export interface TaskCreate { title: string; description: string; priority: TaskPriority; due_date?: string | null }
/** Partial edit (PATCH /tasks/{id}); `clear_due_date` removes the due date. */
export interface TaskUpdate { title?: string; priority?: TaskPriority; due_date?: string; clear_due_date?: boolean }
export interface TaskStatusUpdate { status: TaskStatus }
export interface Task {
  id: string;
  title: string;
  description: string;
  priority: TaskPriority;
  due_date: string | null;
  status: TaskStatus;
  created_at: string;
  updated_at: string;
}

// ---------- Windows agents ----------
export type AgentStatus = "online" | "offline" | "never_seen";

export interface AgentRegister { name: string; hostname: string; os_version: string; agent_version: string }
export interface AgentHeartbeat { agent_version: string | null }
export interface Agent {
  id: string;
  name: string;
  hostname: string;
  os_version: string;
  agent_version: string;
  registered_at: string;
  last_heartbeat_at: string | null;
  heartbeat_count: number;
  control_enabled: boolean;
  revoked: boolean;
  revoked_at: string | null;
}
export interface AgentView extends Agent { status: AgentStatus; seconds_since_heartbeat: number | null }
export interface AgentRegistration { agent: AgentView; agent_token: string }

// ---------- Safe actions ----------
export type ActionKind = "fs.read" | "fs.write" | "fs.delete" | "process.start" | "process.stop" | "browser.navigate";
export type RiskLevel = "low" | "medium" | "high" | "critical";
export type ActionStatus = "pending_approval" | "approved" | "rejected" | "expired";

export interface ActionCreate { agent_id: string; kind: ActionKind; target: string; reason: string; requested_by: string }
export interface ActionDecision { decision: "approved" | "rejected"; approver?: string; confirm_target: string; note: string }
export interface SafeAction {
  id: string;
  agent_id: string;
  agent_name: string;
  kind: ActionKind;
  risk: RiskLevel;
  target: string;
  reason: string;
  requested_by: string;
  status: ActionStatus;
  requires_target_confirmation: boolean;
  created_at: string;
  expires_at: string;
  decided_at: string | null;
  decided_by: string | null;
  decision_note: string;
  execution_status: "not_executed";
}

// ---------- Audit ----------
export interface AuditEvent {
  id: string;
  timestamp: string;
  actor: string;
  event: string;
  entity_type: string;
  entity_id: string;
  summary: string;
  details: Record<string, unknown>;
}

// ---------- Plugins ----------
export interface CapabilityIn { key: string; name: string; description: string; risk: RiskLevel; requires_approval: boolean }
export type Capability = CapabilityIn;
export interface PluginCreate {
  slug: string;
  name: string;
  version: string;
  description: string;
  category: string;
  capabilities: CapabilityIn[];
}
export interface PluginEnabledUpdate { enabled: boolean }
export interface Plugin {
  id: string;
  slug: string;
  name: string;
  version: string;
  description: string;
  category: string;
  capabilities: Capability[];
  enabled: boolean;
  connection_status: "not_connected";
  created_at: string;
  updated_at: string;
}
export interface CapabilityListing extends Capability {
  plugin_id: string;
  plugin_slug: string;
  plugin_name: string;
  plugin_enabled: boolean;
}

// ---------- System status ----------
export interface ExternalService { key: string; name: string; state: "not_connected" | "connected"; note: string }
export interface SystemStatus {
  server_time: string;
  today: string;
  database: "connected" | "error";
  tasks_total: number;
  tasks_open: number;
  tasks_done: number;
  agents_total: number;
  agents_online: number;
  actions_pending: number;
  plugins_total: number;
  plugins_enabled: number;
  capabilities_total: number;
  audit_total: number;
  computer_control_enabled: boolean;
  external_services: ExternalService[];
}

// ---------- Query keys + labels ----------
// Every live-data key starts with "ops" so one invalidation refreshes counters, lists and the audit trail together.
export const opsKeys = {
  all: ["ops"] as const,
  system: ["ops", "system"] as const,
  tasks: ["ops", "tasks"] as const,
  agents: ["ops", "agents"] as const,
  actions: ["ops", "actions"] as const,
  plugins: ["ops", "plugins"] as const,
  audit: (entityType: string) => ["ops", "audit", entityType] as const,
};

export const TASK_STATUS_LABEL: Record<TaskStatus, string> = { todo: "YAPILACAK", in_progress: "SÜRÜYOR", done: "TAMAMLANDI", cancelled: "İPTAL" };
export const PRIORITY_LABEL: Record<TaskPriority, string> = { low: "DÜŞÜK", medium: "ORTA", high: "YÜKSEK" };
export const AGENT_STATUS_LABEL: Record<AgentStatus, string> = { online: "ÇEVRİMİÇİ", offline: "ÇEVRİMDIŞI", never_seen: "HİÇ BAĞLANMADI" };
export const RISK_LABEL: Record<RiskLevel, string> = { low: "DÜŞÜK", medium: "ORTA", high: "YÜKSEK", critical: "KRİTİK" };
export const ACTION_STATUS_LABEL: Record<ActionStatus, string> = { pending_approval: "ONAY BEKLİYOR", approved: "ONAYLANDI", rejected: "REDDEDİLDİ", expired: "SÜRESİ DOLDU" };
export const ACTION_KIND_LABEL: Record<ActionKind, string> = {
  "fs.read": "Dosya oku",
  "fs.write": "Dosya yaz",
  "fs.delete": "Dosya sil",
  "process.start": "Program başlat",
  "process.stop": "Program durdur",
  "browser.navigate": "Tarayıcıda aç",
};

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    const detail = (error.body as { detail?: unknown } | null)?.detail;
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail)) return "Form alanlarını kontrol edin (doğrulama hatası)";
    return `İstek başarısız (${error.status})`;
  }
  return "Sunucuya ulaşılamadı";
}

export function formatDateTime(iso: string | null): string {
  if (!iso) return "—";
  return new Intl.DateTimeFormat("tr-TR", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit", second: "2-digit" }).format(new Date(iso));
}

// Shared mutation wrapper: toast on success/failure, then refresh every live-data query.
export function useOpsMutation<TVars, TResult>(fn: (vars: TVars) => Promise<TResult>, successText: string, onDone?: () => void) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: () => {
      toast.success(successText);
      onDone?.();
    },
    onError: (error) => {
      toast.error(errorMessage(error));
      if (error instanceof ApiError && error.status === 401) void queryClient.invalidateQueries({ queryKey: ["auth"] });
    },
    onSettled: () => queryClient.invalidateQueries({ queryKey: opsKeys.all }),
  });
}
