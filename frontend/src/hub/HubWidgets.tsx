// Reusable hub views: task feed, approvals, activity/error log, handoffs. Used by the App Center and the platform detail page.
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { apiPost } from "@/lib/api";
import { errorMessage, formatDateTime } from "@/lib/ops";
import { hubKeys, ORIGIN_LABEL, RISK_LABEL, TASK_CHIP, TASK_LABEL } from "@/lib/hub";
import type { ActivityEntry, Approval, ApprovalDecision, HandoffEntry, HubTask } from "@/lib/hub";
import { Chip, Empty } from "@/settings/ui";

export function TaskFeed({ tasks, names, admin, testId }: { tasks: HubTask[]; names: Record<string, string>; admin: boolean; testId: string }) {
  const qc = useQueryClient();
  const cancel = useMutation({
    mutationFn: (id: string) => apiPost<HubTask>(`/hub/tasks/${id}/cancel`),
    onSuccess: () => { toast.success("Görev iptal edildi"); void qc.invalidateQueries({ queryKey: hubKeys.all }); },
    onError: (e) => toast.error(errorMessage(e)),
  });
  if (!tasks.length) return <Empty testId={`${testId}-empty`}>Henüz görev yok.</Empty>;
  return (
    <div data-testid={testId}>
      {tasks.map((t) => {
        const live = t.status === "running" || t.status === "queued";
        return (
          <div key={t.id} className="hc-task" data-testid={`hub-task-${t.id}`}>
            <div className="hc-task-head">
              <Chip state={TASK_CHIP[t.status]} testId={`hub-task-status-${t.id}`}>{TASK_LABEL[t.status]}</Chip>
              <strong>{names[t.agent_slug] ?? t.agent_slug} · {t.op_name}</strong>
              <span className="hc-tag">{t.environment === "desktop" ? "WINDOWS" : "BULUT"}</span>
              {t.method && <span className="hc-tag">{t.method.toUpperCase()}</span>}
              <span className="hc-tag">{ORIGIN_LABEL[t.origin]}</span>
              <span className="hc-mono" style={{ marginLeft: "auto" }}>{formatDateTime(t.created_at)}{t.duration_ms != null ? ` · ${(t.duration_ms / 1000).toFixed(1)} sn` : ""}</span>
              {admin && (t.status === "queued" || t.status === "awaiting_approval") && (
                <button className="sc-btn sc-btn-ghost" onClick={() => cancel.mutate(t.id)} disabled={cancel.isPending} data-testid={`hub-task-cancel-${t.id}`}>İptal</button>
              )}
            </div>
            {live && (
              <div style={{ marginTop: 8 }}>
                <div className={`hc-progress${t.status === "running" ? " is-live" : ""}`}><i style={{ width: `${t.progress}%` }} /></div>
                <small className="hc-mono">%{t.progress} · {t.progress_note || (t.status === "queued" ? (t.environment === "desktop" ? "Windows ajanını bekliyor" : "Bulut işçisini bekliyor") : "")}</small>
              </div>
            )}
            {t.result?.summary && <p className="hc-task-body" data-testid={`hub-task-summary-${t.id}`}>{t.result.summary}</p>}
            {t.result?.draft && <div className="hc-draft" data-testid={`hub-task-draft-${t.id}`}>{t.result.draft}</div>}
            {t.error && <p className="hc-task-body is-error" data-testid={`hub-task-error-${t.id}`}>{t.error}</p>}
          </div>
        );
      })}
    </div>
  );
}

export function ApprovalList({ items, admin }: { items: Approval[]; admin: boolean }) {
  const qc = useQueryClient();
  const decide = useMutation({
    mutationFn: ({ id, body }: { id: string; body: ApprovalDecision }) => apiPost<Approval>(`/hub/approvals/${id}/decision`, body),
    onSuccess: (a) => { toast.success(a.status === "approved" ? "Onaylandı — ajan işlemi şimdi uygulayacak" : "Reddedildi"); void qc.invalidateQueries({ queryKey: hubKeys.all }); },
    onError: (e) => toast.error(errorMessage(e)),
  });
  if (!items.length) return <Empty testId="hub-approvals-empty">Onay bekleyen işlem yok.</Empty>;
  return (
    <div data-testid="hub-approvals">
      {items.map((a) => (
        <div key={a.id} className={`hc-approval risk-${a.risk}`} data-testid={`hub-approval-${a.id}`}>
          <div>
            <div className="hc-task-head">
              <Chip state={a.risk === "critical" ? "error" : "warn"}>{RISK_LABEL[a.risk]} RİSK</Chip>
              <strong>{a.title}</strong>
              <span className="hc-mono">son: {formatDateTime(a.expires_at)}</span>
            </div>
            <p>{a.summary}</p>
          </div>
          {admin ? (
            <div className="sc-actions" style={{ alignItems: "center" }}>
              <button className="sc-btn sc-btn-ghost" onClick={() => decide.mutate({ id: a.id, body: { decision: "rejected", note: "" } })} disabled={decide.isPending} data-testid={`hub-approval-reject-${a.id}`}>Reddet</button>
              <button className="sc-btn sc-btn-primary" onClick={() => decide.mutate({ id: a.id, body: { decision: "approved", note: "" } })} disabled={decide.isPending} data-testid={`hub-approval-approve-${a.id}`}>Onayla</button>
            </div>
          ) : <small className="hc-mono">Yönetici onayı gerekir</small>}
        </div>
      ))}
    </div>
  );
}

export function LogList({ items, testId, empty }: { items: ActivityEntry[]; testId: string; empty: string }) {
  if (!items.length) return <Empty testId={`${testId}-empty`}>{empty}</Empty>;
  return (
    <div data-testid={testId}>
      {items.map((e) => (
        <div key={e.id} className={`hc-log lv-${e.level}`}><time>{formatDateTime(e.at)}</time><i /><span><b className="hc-mono">{e.agent_slug || e.platform_slug || "jarvis"}</b> · {e.message}</span></div>
      ))}
    </div>
  );
}

export function HandoffList({ items, names }: { items: HandoffEntry[]; names: Record<string, string> }) {
  if (!items.length) return <Empty testId="hub-handoffs-empty">Ajanlar arası görev aktarımı henüz olmadı.</Empty>;
  const kind = { handoff: "DEVİR", request: "İSTEK", response: "YANIT" } as const;
  return (
    <div data-testid="hub-handoffs">
      {items.map((h) => (
        <div key={h.id} className="hc-log"><time>{formatDateTime(h.at)}</time><i /><span><span className="hc-tag">{kind[h.kind]}</span> {names[h.from_agent] ?? h.from_agent} → {names[h.to_agent] ?? h.to_agent}: {h.summary}</span></div>
      ))}
    </div>
  );
}
