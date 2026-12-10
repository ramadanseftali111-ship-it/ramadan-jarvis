import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { PackageOpen, Plus, Power, Trash2, X } from "lucide-react";
import { apiDelete, apiGet, apiPatch, apiPost } from "@/lib/api";
import { RISK_LABEL, formatDateTime, opsKeys, useOpsMutation } from "@/lib/ops";
import type { CapabilityIn, Plugin, PluginCreate, RiskLevel } from "@/lib/ops";
import { OpsEmpty, OpsError, OpsField, OpsHead, Tag } from "@/components/ops/shared";
import type { Tone } from "@/components/ops/shared";

const RISK_TONE: Record<RiskLevel, Tone> = { low: "green", medium: "cyan", high: "amber", critical: "rose" };
const EMPTY_PLUGIN: PluginCreate = { slug: "", name: "", version: "0.1.0", description: "", category: "general", capabilities: [] };
const EMPTY_CAP: CapabilityIn = { key: "", name: "", description: "", risk: "low", requires_approval: true };

function PluginCard({ plugin }: { plugin: Plugin }) {
  const [cap, setCap] = useState<CapabilityIn>(EMPTY_CAP);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const toggle = useOpsMutation((enabled: boolean) => apiPatch<Plugin>(`/plugins/${plugin.id}`, { enabled }), "Eklenti durumu güncellendi");
  const addCap = useOpsMutation((body: CapabilityIn) => apiPost<Plugin>(`/plugins/${plugin.id}/capabilities`, body), "Yetenek eklendi", () => setCap(EMPTY_CAP));
  const removeCap = useOpsMutation((key: string) => apiDelete<Plugin>(`/plugins/${plugin.id}/capabilities/${encodeURIComponent(key)}`), "Yetenek kaldırıldı");
  const remove = useOpsMutation(() => apiDelete<void>(`/plugins/${plugin.id}`), "Eklenti kayıttan silindi");

  return (
    <div className="hud-card ops-plugin" data-testid={`plugin-card-${plugin.slug}`}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <span className="ops-row-title" data-testid="plugin-card-name">{plugin.name}</span>
            <span className="mono text-[10px] text-slate-500">{plugin.slug} · v{plugin.version} · {plugin.category}</span>
          </div>
          {plugin.description && <p className="ops-row-text">{plugin.description}</p>}
          <div className="mt-2 flex flex-wrap gap-2">
            <Tag tone={plugin.enabled ? "green" : "slate"} testId="plugin-card-enabled">{plugin.enabled ? "ETKİN" : "DEVRE DIŞI"}</Tag>
            <Tag tone="amber" testId="plugin-card-connection">SERVİS BAĞLI DEĞİL</Tag>
          </div>
        </div>
        <div className="ops-row-actions">
          <button className="outline-button" disabled={toggle.isPending} onClick={() => toggle.mutate(!plugin.enabled)} data-testid="plugin-toggle-button"><Power size={14} /> {plugin.enabled ? "DEVRE DIŞI BIRAK" : "ETKİNLEŞTİR"}</button>
          {confirmDelete ? (
            <>
              <button className="outline-button ops-danger" disabled={remove.isPending} onClick={() => remove.mutate(undefined)} data-testid="plugin-delete-confirm-button"><Trash2 size={14} /> EMİNİM, SİL</button>
              <button className="icon-button" onClick={() => setConfirmDelete(false)} aria-label="Silmeyi iptal et" data-testid="plugin-delete-cancel-button"><X size={14} /></button>
            </>
          ) : <button className="icon-button" onClick={() => setConfirmDelete(true)} aria-label="Eklentiyi sil" data-testid="plugin-delete-button"><Trash2 size={14} /></button>}
        </div>
      </div>

      <div className="eyebrow mt-4">YETENEKLER · {plugin.capabilities.length}</div>
      <div className="mt-2 flex flex-col gap-2" data-testid="plugin-capability-list">
        {plugin.capabilities.length === 0 && <span className="text-xs text-slate-500">Henüz yetenek tanımlanmadı.</span>}
        {plugin.capabilities.map((c) => (
          <div className="ops-cap" key={c.key} data-testid={`plugin-capability-${c.key}`}>
            <span className="mono text-[11px] text-cyan-200">{c.key}</span>
            <span className="text-xs text-slate-300">{c.name}</span>
            <Tag tone={RISK_TONE[c.risk]}>{RISK_LABEL[c.risk]}</Tag>
            {c.requires_approval && <Tag tone="blue">ONAY GEREKİR</Tag>}
            <button className="icon-button ml-auto !h-7 !w-7" disabled={removeCap.isPending} onClick={() => removeCap.mutate(c.key)} aria-label={`${c.key} yeteneğini kaldır`} data-testid="plugin-capability-remove-button"><X size={13} /></button>
          </div>
        ))}
      </div>

      <form className="ops-cap-form" onSubmit={(e) => { e.preventDefault(); if (cap.key && cap.name.trim()) addCap.mutate({ ...cap, name: cap.name.trim() }); }} data-testid="capability-add-form">
        <input className="ops-input mono" value={cap.key} onChange={(e) => setCap({ ...cap, key: e.target.value.toLowerCase() })} placeholder="anahtar (orders.read)" aria-label="Yetenek anahtarı" data-testid="capability-key-input" />
        <input className="ops-input" value={cap.name} onChange={(e) => setCap({ ...cap, name: e.target.value })} placeholder="Yetenek adı" aria-label="Yetenek adı" data-testid="capability-name-input" />
        <select className="ops-input" value={cap.risk} onChange={(e) => setCap({ ...cap, risk: e.target.value as RiskLevel })} aria-label="Yetenek riski" data-testid="capability-risk-select">
          {(Object.keys(RISK_LABEL) as RiskLevel[]).map((r) => <option key={r} value={r}>{RISK_LABEL[r]}</option>)}
        </select>
        <button type="submit" className="outline-button" disabled={!cap.key || !cap.name.trim() || addCap.isPending} data-testid="capability-add-submit-button"><Plus size={14} /> YETENEK</button>
      </form>
      <div className="ops-row-meta mono">KAYIT {formatDateTime(plugin.created_at)}</div>
    </div>
  );
}

export default function PluginsPanel() {
  const [form, setForm] = useState<PluginCreate>(EMPTY_PLUGIN);
  const plugins = useQuery({ queryKey: opsKeys.plugins, queryFn: () => apiGet<Plugin[]>("/plugins") });
  const create = useOpsMutation((body: PluginCreate) => apiPost<Plugin>("/plugins", body), "Eklenti kayıt defterine eklendi", () => setForm(EMPTY_PLUGIN));
  const list = plugins.isError ? [] : plugins.data ?? [];
  const slugValid = /^[a-z0-9][a-z0-9_.-]{1,63}$/.test(form.slug);
  const versionValid = /^\d+\.\d+\.\d+$/.test(form.version);
  const canSubmit = slugValid && versionValid && !!form.name.trim() && !create.isPending;

  return (
    <div className="report-page" data-testid="plugins-page">
      <OpsHead eyebrow="OPERASYON / EKLENTİLER · CANLI VERİ" title="Eklenti kayıt defteri" description="Eklenti manifestleri ve yetenekleri kalıcı olarak kaydedilir. Kaydetmek veya etkinleştirmek hiçbir üçüncü taraf servise bağlanmaz; yüksek/kritik yetenekler her zaman onay gerektirir." aside={<Tag tone="cyan" testId="plugins-total-tag"><PackageOpen size={12} /> {list.filter((p) => p.enabled).length} / {list.length} ETKİN</Tag>} />

      <form className="hud-card ops-form" data-testid="plugin-create-form" onSubmit={(e) => { e.preventDefault(); if (canSubmit) create.mutate({ ...form, name: form.name.trim() }); }}>
        <OpsField label="SLUG (benzersiz)" htmlFor="plugin-slug">
          <input id="plugin-slug" className="ops-input mono" value={form.slug} onChange={(e) => setForm({ ...form, slug: e.target.value.toLowerCase() })} placeholder="firebase-orders" data-testid="plugin-slug-input" />
        </OpsField>
        <OpsField label="AD" htmlFor="plugin-name">
          <input id="plugin-name" className="ops-input" value={form.name} maxLength={100} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="Firebase Siparişleri" data-testid="plugin-name-input" />
        </OpsField>
        <OpsField label="SÜRÜM" htmlFor="plugin-version">
          <input id="plugin-version" className="ops-input mono" value={form.version} onChange={(e) => setForm({ ...form, version: e.target.value })} placeholder="0.1.0" data-testid="plugin-version-input" />
        </OpsField>
        <OpsField label="KATEGORİ" htmlFor="plugin-category">
          <input id="plugin-category" className="ops-input" value={form.category} maxLength={40} onChange={(e) => setForm({ ...form, category: e.target.value })} data-testid="plugin-category-input" />
        </OpsField>
        <OpsField label="AÇIKLAMA" htmlFor="plugin-description" className="ops-span-2">
          <input id="plugin-description" className="ops-input" value={form.description} maxLength={500} onChange={(e) => setForm({ ...form, description: e.target.value })} placeholder="Ne işe yarar?" data-testid="plugin-description-input" />
        </OpsField>
        <div className="ops-form-foot ops-span-3">
          <span className="text-[11px] text-slate-500">{form.slug && !slugValid ? "Slug: küçük harf, rakam, . _ - (2–64 karakter)" : form.version && !versionValid ? "Sürüm X.Y.Z biçiminde olmalı" : "Yetenekleri kayıttan sonra kart üzerinden ekleyin."}</span>
          <button type="submit" className="primary-button" disabled={!canSubmit} data-testid="plugin-create-submit-button"><Plus size={14} /> EKLENTİ KAYDET</button>
        </div>
      </form>

      <OpsError show={plugins.isError} testId="plugins-error" />
      <div className="ops-plugin-grid" data-testid="plugin-list">
        {plugins.isLoading ? <div className="ops-skeleton" /> : list.length === 0 ? <OpsEmpty text="Kayıtlı eklenti yok." testId="plugin-empty-state" /> : list.map((p) => <PluginCard key={p.id} plugin={p} />)}
      </div>
    </div>
  );
}
