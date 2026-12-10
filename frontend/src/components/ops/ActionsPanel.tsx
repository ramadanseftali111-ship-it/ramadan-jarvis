import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Check, ShieldAlert, ShieldCheck, X } from "lucide-react";
import { apiGet, apiPost } from "@/lib/api";
import { ACTION_KIND_LABEL, ACTION_STATUS_LABEL, RISK_LABEL, formatDateTime, opsKeys, useOpsMutation } from "@/lib/ops";
import type { ActionCreate, ActionDecision, ActionKind, ActionStatus, AgentView, RiskLevel, SafeAction } from "@/lib/ops";
import { OpsEmpty, OpsError, OpsField, OpsHead, Tag } from "@/components/ops/shared";
import type { Tone } from "@/components/ops/shared";

const RISK_TONE: Record<RiskLevel, Tone> = { low: "green", medium: "cyan", high: "amber", critical: "rose" };
const STATUS_TONE: Record<ActionStatus, Tone> = { pending_approval: "amber", approved: "green", rejected: "rose", expired: "slate" };
const KIND_RISK: Record<ActionKind, RiskLevel> = { "fs.read": "low", "browser.navigate": "medium", "fs.write": "high", "process.start": "high", "process.stop": "high", "fs.delete": "critical" };
const EMPTY_FORM: Omit<ActionCreate, "agent_id" | "requested_by"> = { kind: "fs.read", target: "", reason: "" };

type DecisionVars = ActionDecision & { id: string };

function PendingAction({ action, approver, onDecide, busy }: { action: SafeAction; approver: string; onDecide: (vars: DecisionVars) => void; busy: boolean }) {
  const [confirm, setConfirm] = useState("");
  const confirmed = !action.requires_target_confirmation || confirm.trim() === action.target;
  const decide = (decision: ActionDecision["decision"]) => onDecide({ id: action.id, decision, approver: approver.trim() || "RAMAZAN", confirm_target: confirm, note: "" });
  return (
    <div className="ops-row ops-row-pending" data-testid={`pending-action-${action.id}`}>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          <span className="ops-row-title">{ACTION_KIND_LABEL[action.kind]}</span>
          <Tag tone={RISK_TONE[action.risk]} testId="pending-action-risk">RİSK: {RISK_LABEL[action.risk]}</Tag>
          <Tag tone="slate">{action.agent_name}</Tag>
        </div>
        <p className="ops-row-text mono" data-testid="pending-action-target">{action.target}</p>
        <p className="ops-row-text">Gerekçe: {action.reason}</p>
        <div className="ops-row-meta mono">İSTEYEN {action.requested_by} · SON GEÇERLİLİK {formatDateTime(action.expires_at)}</div>
        {action.requires_target_confirmation && (
          <input className="ops-input mt-3 max-w-md" value={confirm} onChange={(e) => setConfirm(e.target.value)} placeholder="Onay için hedefi birebir yazın" aria-label="Hedef onayı" data-testid="pending-action-confirm-input" />
        )}
      </div>
      <div className="ops-row-actions">
        <button className="primary-button" disabled={busy || !confirmed} onClick={() => decide("approved")} data-testid="pending-action-approve-button"><Check size={14} /> ONAYLA</button>
        <button className="outline-button ops-danger" disabled={busy} onClick={() => decide("rejected")} data-testid="pending-action-reject-button"><X size={14} /> REDDET</button>
      </div>
    </div>
  );
}

export default function ActionsPanel() {
  const [form, setForm] = useState(EMPTY_FORM);
  const [agentId, setAgentId] = useState("");
  const [approver, setApprover] = useState("RAMAZAN");
  const agents = useQuery({ queryKey: opsKeys.agents, queryFn: () => apiGet<AgentView[]>("/agents") });
  const actions = useQuery({ queryKey: opsKeys.actions, queryFn: () => apiGet<SafeAction[]>("/actions"), refetchInterval: 30000 });
  const create = useOpsMutation((body: ActionCreate) => apiPost<SafeAction>("/actions", body), "Eylem onay kuyruğuna alındı", () => setForm(EMPTY_FORM));
  const decide = useOpsMutation(({ id, ...body }: DecisionVars) => apiPost<SafeAction>(`/actions/${id}/decision`, body), "Karar denetim kaydına yazıldı");

  const agentList = agents.isError ? [] : agents.data ?? [];
  const selectedAgent = agentId || agentList[0]?.id || "";
  const list = actions.isError ? [] : actions.data ?? [];
  const pending = list.filter((a) => a.status === "pending_approval");
  const history = list.filter((a) => a.status !== "pending_approval");
  const canSubmit = !!selectedAgent && form.target.trim() && form.reason.trim() && !create.isPending;

  return (
    <div className="report-page" data-testid="actions-page">
      <OpsHead eyebrow="OPERASYON / GÜVENLİ EYLEMLER · CANLI VERİ" title="Onay merkezi" description="Her bilgisayar eylemi önce öneri olarak kaydedilir ve sizin açık onayınızı bekler. Yüksek/kritik riskte hedef birebir yazılmadan onay verilemez. Bu fazda onaylanan eylemler ajana GÖNDERİLMEZ." aside={<Tag tone={pending.length ? "amber" : "green"} testId="actions-pending-tag"><ShieldAlert size={12} /> {pending.length} ONAY BEKLİYOR</Tag>} />

      <form className="hud-card ops-form" data-testid="action-create-form" onSubmit={(e) => { e.preventDefault(); if (canSubmit) create.mutate({ ...form, target: form.target.trim(), reason: form.reason.trim(), agent_id: selectedAgent, requested_by: "dashboard" }); }}>
        <OpsField label="HEDEF AJAN" htmlFor="action-agent">
          <select id="action-agent" className="ops-input" value={selectedAgent} onChange={(e) => setAgentId(e.target.value)} disabled={!agentList.length} data-testid="action-agent-select">
            {agentList.length ? agentList.map((a) => <option key={a.id} value={a.id}>{a.name} ({a.hostname})</option>) : <option value="">Kayıtlı ajan yok</option>}
          </select>
        </OpsField>
        <OpsField label="EYLEM TÜRÜ" htmlFor="action-kind">
          <select id="action-kind" className="ops-input" value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value as ActionKind })} data-testid="action-kind-select">
            {(Object.keys(ACTION_KIND_LABEL) as ActionKind[]).map((k) => <option key={k} value={k}>{ACTION_KIND_LABEL[k]} · {RISK_LABEL[KIND_RISK[k]]}</option>)}
          </select>
        </OpsField>
        <OpsField label="ONAYLAYAN ADI" htmlFor="action-approver">
          <input id="action-approver" className="ops-input" value={approver} maxLength={100} onChange={(e) => setApprover(e.target.value)} data-testid="action-approver-input" />
        </OpsField>
        <OpsField label="HEDEF (YOL / URL / PROGRAM)" htmlFor="action-target" className="ops-span-2">
          <input id="action-target" className="ops-input mono" value={form.target} maxLength={500} onChange={(e) => setForm({ ...form, target: e.target.value })} placeholder="C:\Users\Ramazan\Belgeler\rapor.txt" data-testid="action-target-input" />
        </OpsField>
        <OpsField label="GEREKÇE" htmlFor="action-reason">
          <input id="action-reason" className="ops-input" value={form.reason} maxLength={500} onChange={(e) => setForm({ ...form, reason: e.target.value })} placeholder="Neden gerekli?" data-testid="action-reason-input" />
        </OpsField>
        <div className="ops-form-foot ops-span-3">
          <span className="text-[11px] text-slate-500">{agentList.length ? `Seçilen tür riski: ${RISK_LABEL[KIND_RISK[form.kind]]} · onay süresi 15 dk` : "Eylem önermek için önce bir Windows ajanı kaydolmalı (Ajanlar sayfası)."}</span>
          <button type="submit" className="primary-button" disabled={!canSubmit} data-testid="action-create-submit-button"><ShieldCheck size={14} /> ONAYA GÖNDER</button>
        </div>
      </form>

      <OpsError show={actions.isError} testId="actions-error" />
      <div className="section-heading !mt-8"><div><div className="eyebrow">KARAR BEKLEYENLER</div></div></div>
      <div className="ops-list" data-testid="pending-action-list">
        {actions.isLoading ? <div className="ops-skeleton" /> : pending.length === 0 ? <OpsEmpty text="Onay bekleyen eylem yok." testId="pending-action-empty-state" /> : pending.map((a) => <PendingAction key={a.id} action={a} approver={approver} busy={decide.isPending} onDecide={(vars) => decide.mutate(vars)} />)}
      </div>

      <div className="section-heading !mt-8"><div><div className="eyebrow">KARAR GEÇMİŞİ</div></div></div>
      <div className="ops-list" data-testid="action-history-list">
        {history.length === 0 ? <OpsEmpty text="Henüz karara bağlanmış eylem yok." testId="action-history-empty-state" /> : history.map((a) => (
          <div className="ops-row" key={a.id} data-testid={`action-history-${a.id}`}>
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2">
                <span className="ops-row-title">{ACTION_KIND_LABEL[a.kind]}</span>
                <Tag tone={STATUS_TONE[a.status]} testId="action-history-status">{ACTION_STATUS_LABEL[a.status]}</Tag>
                <Tag tone={RISK_TONE[a.risk]}>RİSK: {RISK_LABEL[a.risk]}</Tag>
                <Tag tone="slate" testId="action-history-execution">YÜRÜTÜLMEDİ</Tag>
              </div>
              <p className="ops-row-text mono">{a.target} · {a.agent_name}</p>
              <div className="ops-row-meta mono">KARAR {formatDateTime(a.decided_at)}{a.decided_by ? ` · ${a.decided_by}` : ""}</div>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
