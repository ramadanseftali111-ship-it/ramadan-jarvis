import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { apiDelete, apiGet, apiPatch, apiPost } from "@/lib/api";
import { AGENT_STATUS_LABEL, formatDateTime } from "@/lib/ops";
import type { CapabilityListing } from "@/lib/ops";
import type { AiAgent, AiAgentCreate, MachineAgentStats, SettingsBundle } from "@/lib/settings";
import { settingsKeys, useSettingsMutation } from "@/lib/settings";
import { useAiOverview } from "@/settings/AiSections";
import { Card, Chip, Empty, Notice, ReadOnlyNotice, SectionHead, Stat, Toggle } from "@/settings/ui";

const EMPTY: AiAgentCreate = { name: "", role: "", description: "", provider_id: null, model: null, capabilities: [], duties: [], enabled: true };

function AgentForm({ initial, onSubmit, pending, onCancel, testId }: { initial: AiAgentCreate; onSubmit: (b: AiAgentCreate) => void; pending: boolean; onCancel?: () => void; testId: string }) {
  const ai = useAiOverview();
  const caps = useQuery({ queryKey: ["ops", "capabilities"], queryFn: () => apiGet<CapabilityListing[]>("/capabilities"), retry: false });
  const [f, setF] = useState(initial);
  const [duties, setDuties] = useState(initial.duties.join("\n"));
  const providers = ai.data?.providers ?? [];
  const provider = providers.find((p) => p.id === f.provider_id);
  const toggleCap = (key: string) => setF({ ...f, capabilities: f.capabilities.includes(key) ? f.capabilities.filter((k) => k !== key) : [...f.capabilities, key] });
  return (
    <div className="sc-editor" data-testid={testId}>
      <div className="sc-form-grid">
        <label>Ajan adı<input className="sc-input" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="ör. Araştırmacı" data-testid={`${testId}-name-input`} /></label>
        <label>Rol<input className="sc-input" value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })} placeholder="ör. Ürün ve reklam araştırması" data-testid={`${testId}-role-input`} /></label>
        <label className="sc-span-2">Açıklama<textarea className="sc-input" rows={2} value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} data-testid={`${testId}-description-input`} /></label>
        <label>Model sağlayıcısı
          <select className="sc-input" value={f.provider_id ?? ""} onChange={(e) => { const p = providers.find((x) => x.id === e.target.value); setF({ ...f, provider_id: p?.id ?? null, model: p?.model ?? null }); }} data-testid={`${testId}-provider-select`}>
            <option value="">— varsayılan modeli kullan —</option>
            {providers.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
        </label>
        <label>Model
          <select className="sc-input" value={f.model ?? ""} disabled={!provider} onChange={(e) => setF({ ...f, model: e.target.value })} data-testid={`${testId}-model-select`}>
            {!provider && <option value="">—</option>}
            {provider?.models.map((m) => <option key={m} value={m}>{m}</option>)}
          </select>
        </label>
        <label className="sc-span-2">Görevleri (her satıra bir görev)<textarea className="sc-input" rows={3} value={duties} onChange={(e) => setDuties(e.target.value)} placeholder={"Yeni ürün fikirlerini araştır\nRakip reklamlarını özetle"} data-testid={`${testId}-duties-input`} /></label>
      </div>
      <div className="sc-caps">
        <small>Yetenekler (eklenti kayıt defterinden)</small>
        {(caps.data ?? []).length === 0 && <Empty>Kayıtlı yetenek yok. Entegrasyonlar bölümünden eklenti ekleyebilirsiniz.</Empty>}
        {(caps.data ?? []).map((c) => (
          <button key={`${c.plugin_slug}.${c.key}`} className={`sc-cap${f.capabilities.includes(c.key) ? " is-on" : ""}`} onClick={() => toggleCap(c.key)} data-testid={`${testId}-cap-${c.key}`}>{c.name}<em>{c.plugin_name}</em></button>
        ))}
      </div>
      <div className="sc-actions">
        {onCancel && <button className="sc-btn sc-btn-ghost" onClick={onCancel} data-testid={`${testId}-cancel-button`}>Vazgeç</button>}
        <button className="sc-btn sc-btn-primary" disabled={!f.name.trim() || pending} onClick={() => onSubmit({ ...f, name: f.name.trim(), duties: duties.split("\n").map((d) => d.trim()).filter(Boolean).slice(0, 20) })} data-testid={`${testId}-save-button`}>Kaydet</button>
      </div>
    </div>
  );
}

function AgentRow({ a, canEdit, providerName }: { a: AiAgent; canEdit: boolean; providerName?: string }) {
  const [edit, setEdit] = useState(false);
  const save = useSettingsMutation((b: Partial<AiAgentCreate>) => apiPatch<AiAgent>(`/ai-agents/${a.id}`, b), "Ajan güncellendi", () => setEdit(false));
  const del = useSettingsMutation(() => apiDelete<void>(`/ai-agents/${a.id}`), "Ajan silindi");
  return (
    <div className="sc-list-item" data-testid={`ai-agent-row-${a.id}`}>
      <div className="sc-list-main">
        <strong>{a.name} {a.role && <em>{a.role}</em>}</strong>
        {a.description && <span>{a.description}</span>}
        <span className="mono sc-dim">model: {a.model ? `${providerName ?? "?"} · ${a.model}` : "varsayılan model"} · çalıştırma: {a.runs}</span>
        {a.duties.length > 0 && <ul className="sc-duties">{a.duties.map((d) => <li key={d}>{d}</li>)}</ul>}
        {a.capabilities.length > 0 && <div className="sc-tags">{a.capabilities.map((c) => <span key={c}>{c}</span>)}</div>}
      </div>
      <div className="sc-list-side">
        <Chip state="off" testId={`ai-agent-runtime-${a.id}`}>TANIMLI · ÇALIŞMA MOTORU BAĞLI DEĞİL</Chip>
        <div className="sc-inline">
          <Toggle checked={a.enabled} disabled={!canEdit} onChange={(v) => save.mutate({ enabled: v })} testId={`ai-agent-enabled-switch-${a.id}`} label="Etkin" />
          <button className="sc-btn sc-btn-ghost" disabled={!canEdit} onClick={() => setEdit(!edit)} data-testid={`ai-agent-edit-button-${a.id}`}>Düzenle</button>
          <button className="sc-btn sc-btn-ghost" disabled={!canEdit || del.isPending} onClick={() => del.mutate(undefined)} data-testid={`ai-agent-delete-button-${a.id}`}>Sil</button>
        </div>
      </div>
      {edit && <AgentForm initial={a} pending={save.isPending} onSubmit={(b) => save.mutate(b)} onCancel={() => setEdit(false)} testId="ai-agent-edit" />}
    </div>
  );
}

export default function AgentsSection({ bundle }: { bundle: SettingsBundle }) {
  const canEdit = bundle.can_edit_system;
  const agents = useQuery({ queryKey: settingsKeys.aiAgents, queryFn: () => apiGet<AiAgent[]>("/ai-agents"), retry: false });
  const machines = useQuery({ queryKey: settingsKeys.machines, queryFn: () => apiGet<MachineAgentStats[]>("/ai-agents/machines"), retry: false, refetchInterval: 15000 });
  const ai = useAiOverview();
  const [formKey, setFormKey] = useState(0);
  const create = useSettingsMutation((b: AiAgentCreate) => apiPost<AiAgent>("/ai-agents", b), "Ajan oluşturuldu", () => setFormKey((k) => k + 1));
  const list = agents.isError ? [] : agents.data ?? [];
  const ms = machines.isError ? [] : machines.data ?? [];
  const providerName = (id: string | null) => ai.data?.providers.find((p) => p.id === id)?.name;

  return (
    <>
      <SectionHead code="K" title="Ajan Yönetimi" desc="Uzman yapay zekâ ajan profilleri ve bilgisayarınıza kurulan Windows ajanlarının gerçek durumu." />
      <ReadOnlyNotice show={!canEdit} />
      <div className="sc-stats">
        <Stat label="Ajan profili" value={list.length} testId="agents-stat-profiles" />
        <Stat label="Windows ajanı" value={ms.length} testId="agents-stat-machines" />
        <Stat label="Çevrimiçi" value={ms.filter((m) => m.status === "online").length} testId="agents-stat-online" tone="ok" />
        <Stat label="Onay bekleyen görev" value={ms.reduce((n, m) => n + m.pending, 0)} testId="agents-stat-pending" tone="warn" />
      </div>
      <div className="sc-grid">
        <Card title="Windows ajanları · çalışma durumu ve performans" wide testId="agents-machines-card">
          {machines.isPending && <Empty>Yükleniyor…</Empty>}
          {!machines.isPending && ms.length === 0 && <Empty testId="agents-machines-empty">Henüz kayıtlı Windows ajanı yok. Ajan yazılımı bilgisayarınıza kurulup kayıt kodu ile bağlandığında burada görünür.</Empty>}
          {ms.map((m) => (
            <div key={m.agent_id} className="sc-list-item" data-testid={`agents-machine-row-${m.agent_id}`}>
              <div className="sc-list-main">
                <strong>{m.name} <em>{m.hostname}</em></strong>
                <span className="mono sc-dim">son sinyal: {m.last_heartbeat_at ? formatDateTime(m.last_heartbeat_at) : "hiç"} · {m.heartbeat_count} sinyal · son görev: {m.last_action_at ? formatDateTime(m.last_action_at) : "yok"}</span>
                <div className="sc-tags"><span>toplam {m.actions_total}</span><span>onay bekleyen {m.pending}</span><span>onaylanan {m.approved}</span><span>reddedilen {m.rejected}</span><span>süresi dolan {m.expired}</span></div>
              </div>
              <div className="sc-list-side">
                <Chip state={m.revoked ? "error" : m.status === "online" ? "ok" : "off"}>{m.revoked ? "İPTAL EDİLDİ" : AGENT_STATUS_LABEL[m.status]}</Chip>
              </div>
            </div>
          ))}
        </Card>
        <Card title="Uzman ajan profilleri" wide testId="agents-profiles-card">
          <Notice testId="agents-runtime-notice">Ajan profilleri kalıcı olarak kaydedilir (ad, rol, model, yetenekler, görevler). Çoklu ajan çalıştırma motoru henüz bağlı olmadığı için ajanlar şu an kendi başına görev yürütmez.</Notice>
          {agents.isPending && <Empty>Yükleniyor…</Empty>}
          {!agents.isPending && list.length === 0 && <Empty testId="agents-profiles-empty">Henüz ajan profili yok.</Empty>}
          {list.map((a) => <AgentRow key={a.id} a={a} canEdit={canEdit} providerName={providerName(a.provider_id)} />)}
        </Card>
        {canEdit && (
          <Card title="Yeni ajan oluştur" wide testId="agents-new-card">
            <AgentForm key={formKey} initial={EMPTY} pending={create.isPending} onSubmit={(b) => create.mutate(b)} testId="ai-agent-new" />
          </Card>
        )}
      </div>
    </>
  );
}
