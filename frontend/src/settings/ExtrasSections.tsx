import { useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { apiDelete, apiGet, apiPatch, apiPost, apiUpload } from "@/lib/api";
import { formatDateTime, opsKeys } from "@/lib/ops";
import type { Plugin, PluginCreate, SystemStatus } from "@/lib/ops";
import type { ApkFile, ApkUpdate, SettingsBundle } from "@/lib/settings";
import { formatBytes, settingsKeys, useSettingsMutation } from "@/lib/settings";
import { useAiOverview } from "@/settings/AiSections";
import { Card, Chip, Empty, Notice, ReadOnlyNotice, Row, SectionHead, Stat, Toggle } from "@/settings/ui";

// ---------------- J. Integrations ----------------
const EMPTY_PLUGIN = { slug: "", name: "", version: "1.0.0", category: "general", description: "" };

export function IntegrationsSection({ bundle, onJump }: { bundle: SettingsBundle; onJump: (id: string) => void }) {
  const canEdit = bundle.can_edit_system;
  const sys = useQuery({ queryKey: opsKeys.system, queryFn: () => apiGet<SystemStatus>("/system/status"), retry: false });
  const plugins = useQuery({ queryKey: opsKeys.plugins, queryFn: () => apiGet<Plugin[]>("/plugins"), retry: false });
  const ai = useAiOverview();
  const [f, setF] = useState(EMPTY_PLUGIN);
  const [confirm, setConfirm] = useState<string | null>(null);
  const create = useSettingsMutation((b: PluginCreate) => apiPost<Plugin>("/plugins", b), "Entegrasyon kaydedildi", () => setF(EMPTY_PLUGIN));
  const toggle = useSettingsMutation(({ id, enabled }: { id: string; enabled: boolean }) => apiPatch<Plugin>(`/plugins/${id}`, { enabled }), undefined);
  const remove = useSettingsMutation((id: string) => apiDelete<void>(`/plugins/${id}`), "Entegrasyon silindi", () => setConfirm(null));
  const list = plugins.isError ? [] : plugins.data ?? [];
  const providers = ai.data?.providers ?? [];
  const valid = /^[a-z0-9][a-z0-9_.-]{1,63}$/.test(f.slug) && f.name.trim() && /^\d+\.\d+\.\d+$/.test(f.version);
  return (
    <>
      <SectionHead code="O" title="Entegrasyonlar" desc="Harici servisler, uygulama bağlantıları ve yeni entegrasyonların kaydı." />
      <ReadOnlyNotice show={!canEdit} />
      <div className="sc-stats">
        <Stat label="Kayıtlı entegrasyon" value={list.length} testId="integrations-stat-total" />
        <Stat label="Açık" value={list.filter((p) => p.enabled).length} testId="integrations-stat-enabled" />
        <Stat label="Bağlı yapay zekâ sağlayıcısı" value={providers.filter((p) => p.status === "ok").length} testId="integrations-stat-ai" tone="ok" />
      </div>
      <div className="sc-grid">
        <Card title="Harici servisler" testId="integrations-services-card">
          {(sys.data?.external_services ?? []).map((s) => (
            <Row key={s.key} label={s.name} hint={s.note} testId={`integrations-service-${s.key}`}><Chip state="off">BAĞLI DEĞİL</Chip></Row>
          ))}
          {sys.isError && <Empty>Servis listesi alınamadı.</Empty>}
        </Card>
        <Card title="Yapay zekâ bağlantıları" testId="integrations-ai-card">
          {providers.map((p) => <Row key={p.id} label={p.name} hint={p.model}><Chip state={p.status === "ok" ? "ok" : p.status === "error" ? "error" : "off"}>{p.status === "ok" ? "BAĞLANTI TESTİ BAŞARILI" : p.status === "error" ? "HATA" : p.status === "no_key" ? "ANAHTAR YOK" : "TEST EDİLMEDİ"}</Chip></Row>)}
          <div className="sc-actions"><button className="sc-btn sc-btn-ghost" onClick={() => onJump("api")} data-testid="integrations-go-api-button">API Yönetimi'ne git</button></div>
        </Card>
        <Card title="Uygulama bağlantıları (eklenti kayıt defteri)" wide testId="integrations-plugins-card">
          <Notice>Kayıtlı entegrasyonlar JARVIS'in yetenek listesine eklenir ve ajanlara atanabilir. Gerçek üçüncü taraf bağlantısı henüz yapılmadığı için hepsi “BAĞLI DEĞİL” görünür. Yetenek eklemek için <Link to="/panel">eski paneli</Link> kullanabilirsiniz.</Notice>
          {plugins.isPending && <Empty>Yükleniyor…</Empty>}
          {!plugins.isPending && list.length === 0 && <Empty testId="integrations-plugins-empty">Henüz entegrasyon kaydı yok.</Empty>}
          {list.map((p) => (
            <div key={p.id} className="sc-list-item" data-testid={`integration-row-${p.slug}`}>
              <div className="sc-list-main">
                <strong>{p.name} <em>v{p.version} · {p.category}</em></strong>
                {p.description && <span>{p.description}</span>}
                <span className="mono sc-dim">{p.slug} · {p.capabilities.length} yetenek · {formatDateTime(p.created_at)}</span>
              </div>
              <div className="sc-list-side">
                <Chip state="off">BAĞLI DEĞİL</Chip>
                <div className="sc-inline">
                  <Toggle checked={p.enabled} disabled={!canEdit} onChange={(v) => toggle.mutate({ id: p.id, enabled: v })} testId={`integration-enabled-switch-${p.slug}`} label="Açık" />
                  {confirm === p.id
                    ? <button className="sc-btn sc-btn-danger" onClick={() => remove.mutate(p.id)} data-testid={`integration-confirm-delete-button-${p.slug}`}>Emin misiniz?</button>
                    : <button className="sc-btn sc-btn-ghost" disabled={!canEdit} onClick={() => setConfirm(p.id)} data-testid={`integration-delete-button-${p.slug}`}>Sil</button>}
                </div>
              </div>
            </div>
          ))}
        </Card>
        {canEdit && (
          <Card title="Yeni entegrasyon ekle" wide testId="integrations-new-card">
            <div className="sc-form-grid">
              <label>Ad<input className="sc-input" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="ör. Firebase siparişleri" data-testid="integration-new-name-input" /></label>
              <label>Kimlik<input className="sc-input" value={f.slug} onChange={(e) => setF({ ...f, slug: e.target.value.toLowerCase() })} placeholder="ör. firebase-orders" data-testid="integration-new-slug-input" /></label>
              <label>Sürüm<input className="sc-input" value={f.version} onChange={(e) => setF({ ...f, version: e.target.value })} data-testid="integration-new-version-input" /></label>
              <label>Kategori<input className="sc-input" value={f.category} onChange={(e) => setF({ ...f, category: e.target.value })} data-testid="integration-new-category-input" /></label>
              <label className="sc-span-2">Açıklama<textarea className="sc-input" rows={2} value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} data-testid="integration-new-description-input" /></label>
            </div>
            <div className="sc-actions">
              <button className="sc-btn sc-btn-primary" disabled={!valid || create.isPending} onClick={() => create.mutate({ ...f, name: f.name.trim(), capabilities: [] })} data-testid="integration-new-save-button">Entegrasyonu kaydet</button>
            </div>
          </Card>
        )}
      </div>
    </>
  );
}

// ---------------- K. APK / app management ----------------
function ApkRow({ a, canEdit }: { a: ApkFile; canEdit: boolean }) {
  const [edit, setEdit] = useState(false);
  const [form, setForm] = useState<ApkUpdate>({ label: a.label, notes: a.notes });
  const [confirm, setConfirm] = useState(false);
  const save = useSettingsMutation((b: ApkUpdate) => apiPatch<ApkFile>(`/apks/${a.id}`, b), "Uygulama bilgisi kaydedildi", () => setEdit(false));
  const del = useSettingsMutation(() => apiDelete<void>(`/apks/${a.id}`), "APK silindi");
  return (
    <div className="sc-list-item" data-testid={`apk-row-${a.id}`}>
      <div className="sc-list-main">
        <strong>{a.label || a.filename} {a.label && <em>{a.filename}</em>}</strong>
        <span className="mono" data-testid={`apk-package-${a.id}`}>paket: {a.package_name ?? "okunamadı"} · sürüm: {a.version_name ?? "?"} ({a.version_code ?? "?"}) · min SDK: {a.min_sdk ?? "?"}</span>
        <span className="mono sc-dim">{formatBytes(a.size)} · SHA-256 {a.sha256.slice(0, 16)}… · {formatDateTime(a.uploaded_at)} · {a.uploaded_by}</span>
        {a.notes && <span className="sc-dim">{a.notes}</span>}
      </div>
      <div className="sc-list-side">
        <Chip state="off" testId={`apk-device-status-${a.id}`}>CİHAZ BAĞLI DEĞİL</Chip>
        <div className="sc-inline">
          <a className="sc-btn sc-btn-ghost" href={`/api/apks/${a.id}/download`} data-testid={`apk-download-button-${a.id}`}>İndir</a>
          <button className="sc-btn sc-btn-ghost" disabled={!canEdit} onClick={() => setEdit(!edit)} data-testid={`apk-edit-button-${a.id}`}>Düzenle</button>
          {confirm
            ? <button className="sc-btn sc-btn-danger" disabled={del.isPending} onClick={() => del.mutate(undefined)} data-testid={`apk-confirm-delete-button-${a.id}`}>Emin misiniz?</button>
            : <button className="sc-btn sc-btn-ghost" disabled={!canEdit} onClick={() => setConfirm(true)} data-testid={`apk-delete-button-${a.id}`}>Sil</button>}
        </div>
      </div>
      {edit && (
        <div className="sc-editor">
          <input className="sc-input" value={form.label} maxLength={100} onChange={(e) => setForm({ ...form, label: e.target.value })} placeholder="Uygulama adı (ör. Müşteri Arama)" data-testid="apk-edit-label-input" />
          <textarea className="sc-input" rows={2} maxLength={500} value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} placeholder="Notlar" data-testid="apk-edit-notes-input" />
          <div className="sc-actions">
            <button className="sc-btn sc-btn-ghost" onClick={() => setEdit(false)} data-testid="apk-edit-cancel-button">Vazgeç</button>
            <button className="sc-btn sc-btn-primary" disabled={save.isPending} onClick={() => save.mutate(form)} data-testid="apk-edit-save-button">Kaydet</button>
          </div>
        </div>
      )}
    </div>
  );
}

export function ApkSection({ bundle }: { bundle: SettingsBundle }) {
  const canEdit = bundle.can_edit_system;
  const list = useQuery({ queryKey: settingsKeys.apks, queryFn: () => apiGet<ApkFile[]>("/apks"), retry: false });
  const fileRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const upload = useSettingsMutation((f: File) => { const form = new FormData(); form.append("file", f); return apiUpload<ApkFile>("/apks", form); }, "APK yüklendi",
    () => { setFile(null); if (fileRef.current) fileRef.current.value = ""; });
  const items = list.isError ? [] : list.data ?? [];
  return (
    <>
      <SectionHead code="P" title="APK / Uygulama Yönetimi" desc="Android uygulama dosyalarını yükleyin, bilgilerini görüntüleyin ve bağlı uygulamaları yönetin." />
      <ReadOnlyNotice show={!canEdit} />
      <Notice tone="warn" testId="apk-device-notice">APK dosyaları veritabanında güvenle saklanır ve paket bilgileri dosyadan okunur. Telefon / ADB köprüsü henüz olmadığı için uygulamalar bir cihaza kurulmaz; bağlantı durumu “CİHAZ BAĞLI DEĞİL” olarak gösterilir.</Notice>
      <div className="sc-stats">
        <Stat label="APK dosyası" value={items.length} testId="apk-stat-total" />
        <Stat label="Adlandırılmış uygulama" value={items.filter((a) => a.label).length} testId="apk-stat-labeled" />
        <Stat label="Toplam boyut" value={formatBytes(items.reduce((n, a) => n + a.size, 0))} testId="apk-stat-size" />
      </div>
      <div className="sc-grid">
        {canEdit && (
          <Card title="APK yükle" wide testId="apk-upload-card">
            <div className="sc-dropzone">
              <input ref={fileRef} type="file" accept=".apk,application/vnd.android.package-archive" onChange={(e) => setFile(e.target.files?.[0] ?? null)} data-testid="apk-file-input" />
              <span>{file ? `${file.name} · ${formatBytes(file.size)}` : "En fazla 150 MB · yalnızca .apk"}</span>
              <button className="sc-btn sc-btn-primary" disabled={!file || upload.isPending} onClick={() => file && upload.mutate(file)} data-testid="apk-upload-button">{upload.isPending ? "Yükleniyor…" : "Yükle"}</button>
            </div>
          </Card>
        )}
        <Card title="Dosyalar ve bağlı uygulamalar" wide testId="apk-list-card">
          {list.isPending && <Empty>Yükleniyor…</Empty>}
          {!list.isPending && items.length === 0 && <Empty testId="apk-empty">Henüz APK yüklenmedi.</Empty>}
          {items.map((a) => <ApkRow key={a.id} a={a} canEdit={canEdit} />)}
        </Card>
      </div>
    </>
  );
}
