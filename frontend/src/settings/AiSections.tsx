import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { apiDelete, apiGet, apiPatch, apiPost, apiPut } from "@/lib/api";
import { formatDateTime } from "@/lib/ops";
import type { ChatReply, ChatRequest, ChatStatus } from "@/lib/settings";
import { chatStatusKey } from "@/lib/settings";
import type { AiDefault, AiOverview, AiProvider, AiProviderCreate, AiProviderUpdate, AiTestRequest, AiTestResult, ProviderStatus, SettingsBundle } from "@/lib/settings";
import { PROVIDER_STATUS_LABEL, settingsKeys, useSettingsMutation } from "@/lib/settings";
import type { ChipState } from "@/settings/ui";
import { Card, Chip, Empty, Notice, ReadOnlyNotice, Row, SectionHead, Toggle } from "@/settings/ui";
import { RoutingCard } from "@/settings/RegistrySections";

const STATUS_CHIP: Record<ProviderStatus, ChipState> = { ok: "ok", error: "error", no_key: "off", untested: "warn" };
const KIND_LABEL = { openai: "OpenAI", routellm: "Abacus RouteLLM", emergent: "Emergent", custom: "Özel (OpenAI uyumlu)" } as const;

export function useAiOverview() {
  return useQuery({ queryKey: settingsKeys.ai, queryFn: () => apiGet<AiOverview>("/ai/overview"), retry: false });
}

/** One chip for the whole truth: disabled wins over the last test result, so "BAĞLI" never shows on an inactive provider. */
function ProviderStatusChip({ p }: { p: AiProvider }) {
  if (!p.enabled) return <Chip state="off" testId={`provider-status-${p.slug}`}>DEVRE DIŞI{p.status === "ok" ? " · TEST BAŞARILI" : ""}</Chip>;
  return <Chip state={STATUS_CHIP[p.status]} testId={`provider-status-${p.slug}`}>{p.status === "ok" ? "ETKİN · BAĞLI" : PROVIDER_STATUS_LABEL[p.status]}</Chip>;
}

function ProviderTestCard({ p, canEdit }: { p: AiProvider; canEdit: boolean }) {
  const [model, setModel] = useState(p.model);
  const [result, setResult] = useState<AiTestResult | null>(null);
  useEffect(() => setModel(p.model), [p.model]);
  const test = useSettingsMutation((b: AiTestRequest) => apiPost<AiTestResult>(`/ai/providers/${p.id}/test`, b), undefined, setResult);
  const toggle = useSettingsMutation((enabled: boolean) => apiPatch<AiProvider>(`/ai/providers/${p.id}`, { enabled }), undefined);
  return (
    <Card title={p.name} aside={<ProviderStatusChip p={p} />} testId={`ai-provider-card-${p.slug}`}>
      <Row label="Tür"><span>{KIND_LABEL[p.kind]}</span></Row>
      <Row label="Etkin" hint={p.enabled ? "Sohbette ve varsayılan model seçiminde kullanılabilir" : "Devre dışı: varsayılan seçilemez, sohbette kullanılmaz"}>
        <Toggle checked={p.enabled} disabled={!canEdit || toggle.isPending} onChange={(v) => toggle.mutate(v)} testId={`ai-provider-enabled-switch-${p.slug}`} label="Etkin" />
      </Row>
      <Row label="API anahtarı"><code data-testid={`ai-provider-key-mask-${p.slug}`}>{p.has_key ? p.key_mask || "kayıtlı" : "girilmemiş"}</code></Row>
      <Row label="Son test" hint={p.last_error || undefined}>
        <span data-testid={`ai-provider-last-test-${p.slug}`}>{p.last_tested_at ? `${formatDateTime(p.last_tested_at)}${p.last_latency_ms ? ` · ${p.last_latency_ms} ms` : ""}` : "henüz yok"}</span>
      </Row>
      <Row label="Test modeli">
        <div className="sc-inline">
          <select className="sc-input" value={model} onChange={(e) => setModel(e.target.value)} data-testid={`ai-provider-test-model-${p.slug}`}>
            {p.models.map((m) => <option key={m} value={m}>{m}</option>)}
          </select>
          <button className="sc-btn sc-btn-primary" disabled={!canEdit || test.isPending} onClick={() => { setResult(null); test.mutate({ model }); }}
            data-testid={`ai-provider-test-button-${p.slug}`}>{test.isPending ? "Test ediliyor…" : "Bağlantıyı test et"}</button>
        </div>
      </Row>
      {result && (
        <div className={`sc-result ${result.ok ? "is-ok" : "is-error"}`} data-testid={`ai-provider-test-result-${p.slug}`}>
          <strong>{result.ok ? "BAŞARILI" : "BAŞARISIZ"}</strong> {result.message}
          {result.ok && <span> · {result.latency_ms} ms · yanıt: “{result.reply_preview}”</span>}
        </div>
      )}
    </Card>
  );
}

export function AiSection({ bundle }: { bundle: SettingsBundle }) {
  const ai = useAiOverview();
  const providers = ai.isError ? [] : ai.data?.providers ?? [];
  return (
    <>
      <SectionHead code="B" title="Yapay Zekâ Sağlayıcıları" desc="OpenAI, Emergent ve Abacus RouteLLM bağlantıları: etkinlik durumu ve gerçek bağlantı testleri." />
      <ReadOnlyNotice show={!bundle.can_edit_system} />
      {ai.isError && <Notice tone="warn" testId="ai-overview-error">Sağlayıcı listesi alınamadı. Sunucu bağlantısını kontrol edin.</Notice>}
      <div className="sc-grid">
        {ai.isPending && <Empty>Sağlayıcılar yükleniyor…</Empty>}
        {providers.map((p) => <ProviderTestCard key={p.id} p={p} canEdit={bundle.can_edit_system} />)}
      </div>
    </>
  );
}

export function ModelSection({ bundle }: { bundle: SettingsBundle }) {
  const ai = useAiOverview();
  const canEdit = bundle.can_edit_system;
  const providers = ai.isError ? [] : ai.data?.providers ?? [];
  const current = ai.data?.default ?? bundle.system.ai_default;
  const [pick, setPick] = useState<AiDefault>(current);
  useEffect(() => setPick({ provider_id: current.provider_id, model: current.model }), [current.provider_id, current.model]);
  const chosen = providers.find((p) => p.id === pick.provider_id);
  const saveDefault = useSettingsMutation((b: AiDefault) => apiPut<AiDefault>("/ai/default", b), "Varsayılan model kaydedildi");
  const status = useQuery({ queryKey: chatStatusKey, queryFn: () => apiGet<ChatStatus>("/chat/status"), retry: false });
  const [msg, setMsg] = useState("Merhaba JARVIS, kendini bir cümleyle tanıtır mısın?");
  const [reply, setReply] = useState<ChatReply | null>(null);
  const chat = useSettingsMutation((b: ChatRequest) => apiPost<ChatReply>("/chat", b), undefined, setReply);
  const s = status.data;
  return (
    <>
      <SectionHead code="C" title="Model Yönetimi" desc="Varsayılan modeli seçin, değiştirin ve JARVIS sohbetinin gerçekten bu modelle yanıt verdiğini deneyin." />
      <ReadOnlyNotice show={!canEdit} />
      <div className="sc-grid">
        <Card title="Varsayılan model" wide testId="ai-default-card"
          aside={<Chip state={s?.connected ? "ok" : "off"} testId="ai-default-status">{s?.connected ? `SOHBET BAĞLI · ${s.provider_name} · ${s.model}` : "SOHBET BAĞLI DEĞİL"}</Chip>}>
          {s && !s.connected && <Notice tone="warn" testId="chat-status-reason">{s.reason}</Notice>}
          <Row label="Sağlayıcı" hint="Yalnızca etkin ve anahtarı girilmiş sağlayıcılar seçilebilir">
            <select className="sc-input" value={pick.provider_id ?? ""} disabled={!canEdit}
              onChange={(e) => { const p = providers.find((x) => x.id === e.target.value); setPick({ provider_id: p?.id ?? null, model: p?.model ?? null }); }} data-testid="ai-default-provider-select">
              <option value="">— seçilmedi —</option>
              {providers.map((p) => <option key={p.id} value={p.id} disabled={!p.enabled || !p.has_key}>{p.name}{!p.enabled ? " (devre dışı)" : !p.has_key ? " (anahtar yok)" : ""}</option>)}
            </select>
          </Row>
          <Row label="Model">
            <select className="sc-input" value={pick.model ?? ""} disabled={!canEdit || !chosen} onChange={(e) => setPick((d) => ({ ...d, model: e.target.value }))} data-testid="ai-default-model-select">
              {!chosen && <option value="">—</option>}
              {chosen?.models.map((m) => <option key={m} value={m}>{m}</option>)}
            </select>
          </Row>
          <div className="sc-actions">
            <button className="sc-btn sc-btn-primary" disabled={!canEdit || saveDefault.isPending || (pick.provider_id === current.provider_id && pick.model === current.model)}
              onClick={() => saveDefault.mutate(pick)} data-testid="ai-default-save-button">Varsayılanı kaydet</button>
          </div>
        </Card>
        <RoutingCard bundle={bundle} overview={ai.data} />
        <Card title="Gerçek sohbet testi" wide testId="model-chat-test-card">
          <p className="sc-dim">Bu mesaj JARVIS'in ana ekranda kullandığı sohbet hattından geçer: hafıza, konuşma geçmişi ve varsayılan model dahil. Cevap konuşma geçmişine kaydedilir.</p>
          <div className="sc-inline">
            <input className="sc-input" value={msg} maxLength={2000} onChange={(e) => setMsg(e.target.value)} data-testid="model-chat-input" />
            <button className="sc-btn sc-btn-primary" disabled={!msg.trim() || chat.isPending || !s?.connected} onClick={() => { setReply(null); chat.mutate({ message: msg.trim() }); }} data-testid="model-chat-send-button">{chat.isPending ? "Yanıt bekleniyor…" : "Gönder"}</button>
          </div>
          {reply && (
            <div className="sc-result is-ok" data-testid="model-chat-reply">
              <strong>{reply.provider_name} · {reply.model}{reply.model_verified ? ` → yanıtlayan: ${reply.served_model}` : " · model doğrulanamadı"} · {reply.latency_ms} ms</strong>
              <p>{reply.reply}</p>
              <small className="mono">kullanılan hafıza: {reply.memories_used} · geçmiş mesaj: {reply.history_used}{reply.memories_saved.length ? ` · hafızaya eklendi: ${reply.memories_saved.join(" | ")}` : ""}</small>
            </div>
          )}
        </Card>
      </div>
    </>
  );
}

// ---------------- C. API Management ----------------
const EMPTY_NEW: AiProviderCreate & { models_text: string; api_key: string } = { slug: "", name: "", kind: "custom", endpoint_url: "https://", model: "", models: [], models_text: "", api_key: "" };
const splitModels = (t: string) => t.split(",").map((s) => s.trim()).filter(Boolean);

function ProviderEditor({ p, canEdit, onClose }: { p: AiProvider; canEdit: boolean; onClose: () => void }) {
  const emergent = p.kind === "emergent";
  const [f, setF] = useState({ name: p.name, endpoint_url: p.endpoint_url, model: p.model, models_text: p.models.join(", "), api_key: "", clear_key: false, enabled: p.enabled });
  const save = useSettingsMutation((b: AiProviderUpdate) => apiPatch<AiProvider>(`/ai/providers/${p.id}`, b), "Sağlayıcı güncellendi", onClose);
  const submit = () => {
    const body: AiProviderUpdate = { name: f.name, model: f.model, models: splitModels(f.models_text), enabled: f.enabled };
    if (!emergent) { body.endpoint_url = f.endpoint_url; if (f.api_key.trim()) body.api_key = f.api_key.trim(); else if (f.clear_key) body.clear_key = true; }
    save.mutate(body);
  };
  return (
    <div className="sc-editor" data-testid={`api-provider-editor-${p.slug}`}>
      <label>Ad<input className="sc-input" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} data-testid="api-edit-name-input" /></label>
      <label>API adresi<input className="sc-input" value={emergent ? "Emergent tarafından yönetilir" : f.endpoint_url} disabled={emergent} onChange={(e) => setF({ ...f, endpoint_url: e.target.value })} data-testid="api-edit-url-input" /></label>
      <label>Varsayılan model adı<input className="sc-input" value={f.model} onChange={(e) => setF({ ...f, model: e.target.value })} data-testid="api-edit-model-input" /></label>
      <label>Diğer modeller (virgülle)<input className="sc-input" value={f.models_text} onChange={(e) => setF({ ...f, models_text: e.target.value })} data-testid="api-edit-models-input" /></label>
      {!emergent && (
        <label>Yeni API anahtarı <small>(boş bırakılırsa mevcut anahtar korunur)</small>
          <input className="sc-input" type="password" autoComplete="new-password" value={f.api_key} onChange={(e) => setF({ ...f, api_key: e.target.value })} placeholder={p.has_key ? p.key_mask : "anahtar girilmemiş"} data-testid="api-edit-key-input" />
        </label>
      )}
      <div className="sc-editor-flags">
        {!emergent && p.has_key && <label className="sc-check"><input type="checkbox" checked={f.clear_key} onChange={(e) => setF({ ...f, clear_key: e.target.checked })} data-testid="api-edit-clear-key-checkbox" /> Kayıtlı anahtarı sil</label>}
        <div className="sc-check"><Toggle checked={f.enabled} onChange={(v) => setF({ ...f, enabled: v })} testId="api-edit-enabled-switch" label="Etkin" /> <span>{f.enabled ? "Etkin" : "Devre dışı"}</span></div>
      </div>
      <div className="sc-actions">
        <button className="sc-btn sc-btn-ghost" onClick={onClose} data-testid="api-edit-cancel-button">Vazgeç</button>
        <button className="sc-btn sc-btn-primary" disabled={!canEdit || save.isPending || !f.name.trim() || !f.model.trim()} onClick={submit} data-testid="api-edit-save-button">Kaydet</button>
      </div>
    </div>
  );
}

export function ApiSection({ bundle }: { bundle: SettingsBundle }) {
  const ai = useAiOverview();
  const canEdit = bundle.can_edit_system;
  const providers = ai.isError ? [] : ai.data?.providers ?? [];
  const [editing, setEditing] = useState<string | null>(null);
  const [form, setForm] = useState(EMPTY_NEW);
  const [confirmDelete, setConfirmDelete] = useState<string | null>(null);
  const create = useSettingsMutation((b: AiProviderCreate) => apiPost<AiProvider>("/ai/providers", b), "Yeni sağlayıcı eklendi", () => setForm(EMPTY_NEW));
  const remove = useSettingsMutation((id: string) => apiDelete<void>(`/ai/providers/${id}`), "Sağlayıcı silindi", () => setConfirmDelete(null));
  const valid = /^[a-z0-9][a-z0-9_.-]{1,63}$/.test(form.slug) && form.name.trim() && /^https:\/\/\S{4,}$/.test(form.endpoint_url) && form.model.trim();

  return (
    <>
      <SectionHead code="D" title="API Yönetimi" desc="Sağlayıcı ekleme, düzenleme, silme ve bağlantı durumları. Tüm istekler mevcut JARVIS sunucusu üzerinden yapılır." />
      <Notice testId="api-security-notice">Anahtarlar sunucuda şifrelenerek (Fernet / AES) saklanır. Arayüzde yalnızca maskeli hali görünür, kayıtlara (log) ve denetim günlüğüne yazılmaz, tarayıcıya geri gönderilmez.</Notice>
      {!bundle.runtime.encryption_ready && <Notice tone="warn">Şifreleme anahtarı yapılandırılmamış: yeni API anahtarı kaydedilemez.</Notice>}
      <ReadOnlyNotice show={!canEdit} />
      <Card title="Kayıtlı sağlayıcılar" wide testId="api-provider-list">
        {ai.isPending && <Empty>Yükleniyor…</Empty>}
        {providers.map((p) => (
          <div key={p.id} className="sc-list-item" data-testid={`api-provider-row-${p.slug}`}>
            <div className="sc-list-main">
              <strong>{p.name} {p.builtin && <em>YERLEŞİK</em>}</strong>
              <span className="mono">kimlik: {p.slug} · model: {p.model}</span>
              <span className="mono sc-dim">{p.kind === "emergent" ? "Emergent yönetimli uç nokta" : p.endpoint_url}</span>
              <span className="mono sc-dim">anahtar: {p.has_key ? p.key_mask || "kayıtlı" : "girilmemiş"}</span>
            </div>
            <div className="sc-list-side">
              <ProviderStatusChip p={p} />
              <div className="sc-inline">
                <button className="sc-btn sc-btn-ghost" disabled={!canEdit} onClick={() => setEditing(editing === p.id ? null : p.id)} data-testid={`api-provider-edit-button-${p.slug}`}>Düzenle</button>
                {!p.builtin && (confirmDelete === p.id
                  ? <button className="sc-btn sc-btn-danger" disabled={remove.isPending} onClick={() => remove.mutate(p.id)} data-testid={`api-provider-confirm-delete-button-${p.slug}`}>Emin misiniz? Sil</button>
                  : <button className="sc-btn sc-btn-ghost" disabled={!canEdit} onClick={() => setConfirmDelete(p.id)} data-testid={`api-provider-delete-button-${p.slug}`}>Sil</button>)}
              </div>
            </div>
            {editing === p.id && <ProviderEditor p={p} canEdit={canEdit} onClose={() => setEditing(null)} />}
          </div>
        ))}
      </Card>
      <Card title="Yeni API sağlayıcısı ekle" wide testId="api-new-provider-card">
        <div className="sc-form-grid">
          <label>Görünen ad<input className="sc-input" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="ör. Groq" data-testid="api-new-name-input" /></label>
          <label>Sağlayıcı kimliği<input className="sc-input" value={form.slug} onChange={(e) => setForm({ ...form, slug: e.target.value.toLowerCase() })} placeholder="ör. ramadan-groq" data-testid="api-new-slug-input" /></label>
          <label className="sc-span-2">API adresi (chat/completions)<input className="sc-input" value={form.endpoint_url} onChange={(e) => setForm({ ...form, endpoint_url: e.target.value })} placeholder="https://…/v1/chat/completions" data-testid="api-new-url-input" /></label>
          <label>Model adı<input className="sc-input" value={form.model} onChange={(e) => setForm({ ...form, model: e.target.value })} placeholder="ör. llama-3.3-70b" data-testid="api-new-model-input" /></label>
          <label>Tür
            <select className="sc-input" value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value as AiProviderCreate["kind"] })} data-testid="api-new-kind-select">
              <option value="custom">Özel (OpenAI uyumlu)</option><option value="openai">OpenAI</option><option value="routellm">Abacus RouteLLM</option>
            </select>
          </label>
          <label>Diğer modeller (virgülle)<input className="sc-input" value={form.models_text} onChange={(e) => setForm({ ...form, models_text: e.target.value })} data-testid="api-new-models-input" /></label>
          <label>API anahtarı<input className="sc-input" type="password" autoComplete="new-password" value={form.api_key} onChange={(e) => setForm({ ...form, api_key: e.target.value })} placeholder="isteğe bağlı, sonra da eklenebilir" data-testid="api-new-key-input" /></label>
        </div>
        <div className="sc-actions">
          <button className="sc-btn sc-btn-primary" disabled={!canEdit || !valid || create.isPending}
            onClick={() => create.mutate({ slug: form.slug, name: form.name.trim(), kind: form.kind, endpoint_url: form.endpoint_url.trim(), model: form.model.trim(), models: splitModels(form.models_text), api_key: form.api_key.trim() || null })}
            data-testid="api-new-save-button">Sağlayıcıyı ekle</button>
        </div>
      </Card>
    </>
  );
}
