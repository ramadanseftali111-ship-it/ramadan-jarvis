import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { apiGet, apiPost, apiPut } from "@/lib/api";
import type { PasswordChange } from "@/lib/auth";
import { RISK_LABEL, opsKeys } from "@/lib/ops";
import type { CapabilityListing, RiskLevel, SystemStatus } from "@/lib/ops";
import type { InternetSettings, PermissionKey, PermissionSettings, SecurityPrefs, SettingsBundle } from "@/lib/settings";
import { useSettingsMutation } from "@/lib/settings";
import { Card, Chip, Empty, Notice, ReadOnlyNotice, Row, SaveBar, SectionHead, Stat, Toggle } from "@/settings/ui";

interface PermMeta { key: PermissionKey; label: string; hint: string; risk: RiskLevel; enforced: boolean }
const PERMS: PermMeta[] = [
  { key: "file_read", label: "Dosya okuma", hint: "fs.read eylemleri", risk: "low", enforced: true },
  { key: "file_write", label: "Dosya oluşturma / düzenleme", hint: "fs.write eylemleri", risk: "high", enforced: true },
  { key: "file_delete", label: "Dosya silme", hint: "fs.delete eylemleri", risk: "critical", enforced: true },
  { key: "app_management", label: "Uygulama yönetimi", hint: "program başlatma / durdurma (process.*)", risk: "high", enforced: true },
  { key: "browser", label: "Tarayıcı kontrolü", hint: "browser.navigate eylemleri", risk: "medium", enforced: true },
  { key: "desktop_access", label: "Masaüstü erişimi", hint: "ekran görüntüsü, pencere yönetimi — yürütücü henüz yok", risk: "high", enforced: false },
  { key: "mouse_keyboard", label: "Fare ve klavye kontrolü", hint: "fiziksel giriş taklidi — yürütücü henüz yok", risk: "critical", enforced: false },
];

function usePermissionForm(bundle: SettingsBundle) {
  const saved = bundle.system.permissions;
  const [form, setForm] = useState<PermissionSettings>(saved);
  useEffect(() => setForm(saved), [saved]);
  const save = useSettingsMutation((b: PermissionSettings) => apiPut<PermissionSettings>("/settings/permissions", b), "Yetkiler kaydedildi");
  return { form, setForm, saved, save, dirty: JSON.stringify(form) !== JSON.stringify(saved) };
}

function PermissionRows({ keys, perm, canEdit, testPrefix }: { keys: PermissionKey[]; perm: ReturnType<typeof usePermissionForm>; canEdit: boolean; testPrefix: string }) {
  return (
    <>
      {PERMS.filter((p) => keys.includes(p.key)).map((p) => (
        <Row key={p.key} label={p.label} testId={`${testPrefix}-row-${p.key}`}
          hint={<>{p.hint} · risk {RISK_LABEL[p.risk]} · {p.enforced ? "sunucuda uygulanır" : "henüz uygulanacak bir yürütücü yok"}</>}>
          <Toggle checked={perm.form[p.key]} disabled={!canEdit} onChange={(v) => perm.setForm((f) => ({ ...f, [p.key]: v }))} testId={`${testPrefix}-switch-${p.key}`} label={p.label} />
        </Row>
      ))}
    </>
  );
}

// ---------------- F. Internet & tools ----------------
export function ToolsSection({ bundle }: { bundle: SettingsBundle }) {
  const canEdit = bundle.can_edit_system;
  const saved = bundle.system.internet;
  const [form, setForm] = useState<InternetSettings>(saved);
  useEffect(() => setForm(saved), [saved]);
  const save = useSettingsMutation((b: InternetSettings) => apiPut<InternetSettings>("/settings/internet", b), "İnternet ayarları kaydedildi");
  const caps = useQuery({ queryKey: [...opsKeys.all, "capabilities"], queryFn: () => apiGet<CapabilityListing[]>("/capabilities"), retry: false });
  const rows: { key: keyof InternetSettings; label: string; hint: string }[] = [
    { key: "internet_access", label: "İnternet erişimi", hint: "JARVIS'in internetten veri çekmesine izin" },
    { key: "web_research", label: "Web araştırması", hint: "Arama servisi (Tavily / Brave vb.) henüz bağlanmadı" },
    { key: "browser_link", label: "Tarayıcı bağlantısı", hint: "Otomatik tarayıcı (Playwright) henüz bağlanmadı" },
  ];
  return (
    <>
      <SectionHead code="L" title="İnternet ve Araçlar" desc="İnternet erişim izinleri ve sisteme kayıtlı harici araçların bağlantı durumu." />
      <ReadOnlyNotice show={!canEdit} />
      <div className="sc-grid">
        <Card title="İnternet erişimi" wide testId="tools-internet-card">
          <Notice testId="tools-internet-notice">Bu anahtarlar izin tercihidir. Henüz bir arama servisi veya tarayıcı otomasyonu bağlı olmadığından durum “BAĞLANTI YOK” olarak gösterilir; izin açık olsa bile JARVIS internete çıkmaz.</Notice>
          {rows.map((r) => (
            <Row key={r.key} label={r.label} hint={r.hint} testId={`tools-row-${r.key}`}>
              <div className="sc-inline">
                <Chip state="off">BAĞLANTI YOK</Chip>
                <Toggle checked={form[r.key]} disabled={!canEdit} onChange={(v) => setForm((f) => ({ ...f, [r.key]: v }))} testId={`tools-switch-${r.key}`} label={r.label} />
              </div>
            </Row>
          ))}
        </Card>
        <Card title="Harici araçlar (yetenek kayıt defteri)" wide testId="tools-capabilities-card">
          {caps.isPending && <Empty>Yükleniyor…</Empty>}
          {!caps.isPending && (caps.data ?? []).length === 0 && <Empty testId="tools-capabilities-empty">Kayıtlı araç yok. Entegrasyonlar bölümünden eklenti ekleyebilirsiniz.</Empty>}
          {(caps.data ?? []).map((c) => (
            <Row key={`${c.plugin_id}-${c.key}`} label={`${c.name} · ${c.plugin_name}`} hint={`${c.key} · risk ${RISK_LABEL[c.risk]}${c.requires_approval ? " · onay gerekir" : ""}`} testId={`tools-capability-${c.key}`}>
              <div className="sc-inline"><Chip state={c.plugin_enabled ? "info" : "off"}>{c.plugin_enabled ? "EKLENTİ AÇIK" : "EKLENTİ KAPALI"}</Chip><Chip state="off">BAĞLI DEĞİL</Chip></div>
            </Row>
          ))}
        </Card>
      </div>
      <SaveBar dirty={JSON.stringify(form) !== JSON.stringify(saved)} pending={save.isPending} disabled={!canEdit} onSave={() => save.mutate(form)} onReset={() => setForm(saved)} testId="settings-internet" />
    </>
  );
}

// ---------------- G. Computer control ----------------
export function ComputerSection({ bundle }: { bundle: SettingsBundle }) {
  const canEdit = bundle.can_edit_system;
  const perm = usePermissionForm(bundle);
  const sys = useQuery({ queryKey: opsKeys.system, queryFn: () => apiGet<SystemStatus>("/system/status"), retry: false, refetchInterval: 15000 });
  const s = sys.isError ? undefined : sys.data;
  return (
    <>
      <SectionHead code="M" title="Bilgisayar Kontrolü" desc="Windows bilgisayar bağlantısı ve JARVIS'in bilgisayarınızda yapabileceği işlem türleri." />
      <ReadOnlyNotice show={!canEdit} />
      <div className="sc-stats">
        <Stat label="Kayıtlı bilgisayar" value={s?.agents_total ?? "—"} testId="computer-stat-agents" />
        <Stat label="Çevrimiçi" value={s?.agents_online ?? "—"} testId="computer-stat-online" tone={s?.agents_online ? "ok" : "off"} />
        <Stat label="Onay bekleyen eylem" value={s?.actions_pending ?? "—"} testId="computer-stat-pending" tone="warn" />
        <Stat label="Uzaktan yürütme" value={s?.computer_control_enabled ? "AÇIK" : "KAPALI"} testId="computer-stat-control" tone="off" />
      </div>
      <Notice tone="warn" testId="computer-control-notice">Bilgisayar bağlantı durumu: {s ? (s.agents_online ? `${s.agents_online} bilgisayar çevrimiçi` : "çevrimiçi bilgisayar yok") : "alınamadı"}. Onaylanan eylemler kayıt altına alınır ancak henüz bilgisayarda çalıştırılmaz (yürütücü bu aşamada devre dışı). Kapalı izinlerdeki eylemler ise onay kuyruğuna bile alınmaz.</Notice>
      <Card title="İşlem izinleri" wide testId="computer-permissions-card">
        <PermissionRows keys={["desktop_access", "mouse_keyboard", "browser", "file_read", "file_write", "app_management"]} perm={perm} canEdit={canEdit} testPrefix="computer-perm" />
      </Card>
      <SaveBar dirty={perm.dirty} pending={perm.save.isPending} disabled={!canEdit} onSave={() => perm.save.mutate(perm.form)} onReset={() => perm.setForm(perm.saved)} testId="settings-computer" />
    </>
  );
}

// ---------------- L. Permissions & security ----------------
export function SecuritySection({ bundle }: { bundle: SettingsBundle }) {
  const canEdit = bundle.can_edit_system;
  const perm = usePermissionForm(bundle);
  const savedPrefs = bundle.system.security;
  const [prefs, setPrefs] = useState<SecurityPrefs>(savedPrefs);
  useEffect(() => setPrefs(savedPrefs), [savedPrefs]);
  const savePrefs = useSettingsMutation((b: SecurityPrefs) => apiPut<SecurityPrefs>("/settings/security", b), "Güvenlik tercihleri kaydedildi");
  const [pw, setPw] = useState({ current_password: "", new_password: "", repeat: "" });
  const changePw = useSettingsMutation((b: PasswordChange) => apiPost<void>("/auth/password", b), "Şifre değiştirildi; diğer oturumlar kapatıldı", () => setPw({ current_password: "", new_password: "", repeat: "" }));
  const r = bundle.runtime;
  const dirty = perm.dirty || JSON.stringify(prefs) !== JSON.stringify(savedPrefs);
  return (
    <>
      <SectionHead code="Q" title="Yetkiler ve Güvenlik" desc="Sistem, dosya, tarayıcı ve uygulama izinleri; oturum ve giriş güvenliği." />
      <ReadOnlyNotice show={!canEdit} />
      <div className="sc-grid">
        <Card title="Sistem erişim izinleri" wide testId="security-permissions-card">
          <PermissionRows keys={PERMS.map((p) => p.key)} perm={perm} canEdit={canEdit} testPrefix="security-perm" />
        </Card>
        <Card title="Güvenlik tercihleri" testId="security-prefs-card">
          <Row label="Güvenlik bildirimleri" hint="Yeni tehdit olaylarında ana ekranda bildirim">
            <Toggle checked={prefs.security_toasts} disabled={!canEdit} onChange={(v) => setPrefs((p) => ({ ...p, security_toasts: v }))} testId="security-toasts-switch" label="Güvenlik bildirimleri" />
          </Row>
          <Row label="Robot uyarısı" hint="JARVIS 'dur' işaretiyle sesli uyarı verir">
            <Toggle checked={prefs.robot_security_warning} disabled={!canEdit} onChange={(v) => setPrefs((p) => ({ ...p, robot_security_warning: v }))} testId="security-robot-warning-switch" label="Robot uyarısı" />
          </Row>
        </Card>
        <Card title="Sabit güvenlik kuralları" testId="security-policies-card">
          <Row label="Oturum boşta kalma"><span className="mono">{r.session_idle_minutes} dk</span></Row>
          <Row label="En uzun oturum"><span className="mono">{r.session_max_hours} saat</span></Row>
          <Row label="Giriş kilidi"><span className="mono">{r.max_user_failures} hata / kullanıcı · {r.max_ip_failures} / IP · {r.failure_window_minutes} dk</span></Row>
          <Row label="Onay süresi"><span className="mono">{r.approval_ttl_minutes} dk</span></Row>
          <Row label="Yüksek riskli eylem" hint="Onaylayan kişi hedefi birebir yeniden yazmalı"><Chip state="ok">HER ZAMAN AÇIK</Chip></Row>
          <Row label="API anahtarı şifreleme"><Chip state={r.encryption_ready ? "ok" : "error"} testId="security-encryption-status">{r.encryption_ready ? "HAZIR" : "YAPILANDIRILMAMIŞ"}</Chip></Row>
          <Row label="CSRF ve kaynak (Origin) koruması"><Chip state="ok">AÇIK</Chip></Row>
        </Card>
        <Card title="Şifre değiştir" testId="security-password-card">
          <input className="sc-input" type="password" autoComplete="current-password" placeholder="Mevcut şifre" value={pw.current_password} onChange={(e) => setPw({ ...pw, current_password: e.target.value })} data-testid="security-current-password-input" />
          <input className="sc-input" type="password" autoComplete="new-password" placeholder="Yeni şifre (en az 12 karakter)" value={pw.new_password} onChange={(e) => setPw({ ...pw, new_password: e.target.value })} data-testid="security-new-password-input" />
          <input className="sc-input" type="password" autoComplete="new-password" placeholder="Yeni şifre (tekrar)" value={pw.repeat} onChange={(e) => setPw({ ...pw, repeat: e.target.value })} data-testid="security-repeat-password-input" />
          {pw.repeat && pw.repeat !== pw.new_password && <small className="sc-error">Şifreler eşleşmiyor</small>}
          <div className="sc-actions">
            <button className="sc-btn sc-btn-primary" disabled={!pw.current_password || pw.new_password.length < 12 || pw.new_password !== pw.repeat || changePw.isPending}
              onClick={() => changePw.mutate({ current_password: pw.current_password, new_password: pw.new_password })} data-testid="security-password-save-button">Şifreyi değiştir</button>
          </div>
        </Card>
        <Card title="Denetim kaydı" testId="security-audit-card">
          <p className="sc-dim">Her ayar değişikliği, bağlantı testi ve engellenen eylem denetim kaydına yazılır.</p>
          <Link className="sc-btn sc-btn-ghost" to="/panel" data-testid="security-audit-link">Denetim kaydını panelde aç</Link>
        </Card>
      </div>
      <SaveBar dirty={dirty} pending={perm.save.isPending || savePrefs.isPending} disabled={!canEdit}
        onSave={() => { if (perm.dirty) perm.save.mutate(perm.form); if (JSON.stringify(prefs) !== JSON.stringify(savedPrefs)) savePrefs.mutate(prefs); }}
        onReset={() => { perm.setForm(perm.saved); setPrefs(savedPrefs); }} testId="settings-security" />
    </>
  );
}
