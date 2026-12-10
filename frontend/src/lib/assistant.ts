// Hand-written mirrors of backend/models/assistant.py — change both sides together.
import type { QueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { apiPost } from "@/lib/api";
import { errorMessage, opsKeys } from "@/lib/ops";
import { settingsKeys } from "@/lib/settings";

export type OpLevel = "personal" | "system" | "critical";
export type CheckStatus = "ok" | "failing" | "connection_error" | "not_configured" | "not_implemented" | "untestable";
export interface AssistantCommand { message: string }
export interface SettingOp { key: string; value: unknown; label: string; level: OpLevel }
export interface AppliedChange { key: string; label: string; value_text: string; ok: boolean; verified: boolean; error: string }
export interface PendingAction {
  id: string; user_id: string; summary: string; level: OpLevel; ops: SettingOp[]; status: "pending" | "applied" | "cancelled" | "expired" | "failed";
  source: "command" | "diagnostics"; result: string; created_at: string; expires_at: string;
}
export interface AssistantResult { handled: boolean; reply: string; applied: AppliedChange[]; pending: PendingAction | null; refused: string[]; report_id: string | null }
export interface CheckResult { id: string; area: string; name: string; status: CheckStatus; detail: string; cause: string; fix: string; section: string; repaired: boolean; repair_note: string }
export interface DiagnosticReport { id: string; actor: string; results: CheckResult[]; counts: Record<string, number>; repairs: number; pending: PendingAction[]; summary: string; duration_ms: number; created_at: string }

export const STATUS_LABEL: Record<CheckStatus, string> = {
  ok: "ÇALIŞIYOR", failing: "ÇALIŞMIYOR", connection_error: "BAĞLANTI HATASI", not_configured: "YAPILANDIRILMAMIŞ", not_implemented: "HENÜZ UYGULANMADI", untestable: "TEST EDİLEMEDİ",
};
export const assistantKeys = { latest: ["settings", "diagnostics", "latest"] as const, pending: ["settings", "assistant-pending"] as const };

/** Confirmation card for system/critical changes; the server re-checks authorization on confirm. */
export function promptPending(p: PendingAction, qc: QueryClient, onResult?: (r: AssistantResult) => void) {
  const refresh = () => { void qc.invalidateQueries({ queryKey: settingsKeys.all }); void qc.invalidateQueries({ queryKey: opsKeys.all }); };
  toast(p.level === "critical" ? "Kritik işlem — onayınız gerekiyor" : "Sistem ayarı — onayınız gerekiyor", {
    description: p.summary, duration: 120_000,
    action: { label: "Onayla", onClick: () => { apiPost<AssistantResult>(`/assistant/pending/${p.id}/confirm`).then((r) => { refresh(); onResult?.(r); (r.applied.every((a) => a.ok && a.verified) ? toast.success : toast.error)(r.reply); }).catch((e) => toast.error(errorMessage(e))); } },
    cancel: { label: "İptal", onClick: () => { apiPost<AssistantResult>(`/assistant/pending/${p.id}/cancel`).then((r) => { refresh(); onResult?.(r); }).catch((e) => toast.error(errorMessage(e))); } },
  });
}
