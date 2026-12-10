import { useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { apiPatch, apiPut } from "@/lib/api";
import { authKey } from "@/lib/auth";
import type { SessionInfo } from "@/lib/auth";
import { formatDateTime } from "@/lib/ops";
import type { Accent, GeneralSettings, ProfileUpdate, SettingsBundle, StartupPanel } from "@/lib/settings";
import { useSettingsMutation } from "@/lib/settings";
import { Card, Row, SaveBar, SectionHead, Toggle } from "@/settings/ui";

const ACCENTS: { id: Accent; label: string }[] = [{ id: "blue", label: "Holografik Mavi" }, { id: "cyan", label: "Neon Cyan" }, { id: "ice", label: "Buz Mavisi" }];
const STARTUP: { id: StartupPanel; label: string }[] = [
  { id: "none", label: "Sadece robot (boş sahne)" }, { id: "tasks", label: "Görev panosu" }, { id: "admin", label: "Yönetim Merkezi" },
  { id: "system", label: "Sistem durumu" }, { id: "conversation", label: "Konuşma geçmişi" },
];

export default function GeneralSection({ bundle, session, onAccentPreview }: { bundle: SettingsBundle; session: SessionInfo; onAccentPreview: (a: Accent) => void }) {
  const qc = useQueryClient();
  const [form, setForm] = useState<GeneralSettings>(bundle.user.general);
  const [name, setName] = useState(session.user.display_name);
  useEffect(() => setForm(bundle.user.general), [bundle.user.general]);
  useEffect(() => onAccentPreview(form.accent), [form.accent, onAccentPreview]);
  const dirty = JSON.stringify(form) !== JSON.stringify(bundle.user.general);
  const save = useSettingsMutation((b: GeneralSettings) => apiPut<GeneralSettings>("/settings/general", b), "Genel ayarlar kaydedildi");
  const saveName = useSettingsMutation((b: ProfileUpdate) => apiPatch<ProfileUpdate>("/settings/profile", b), "Profil güncellendi",
    () => void qc.invalidateQueries({ queryKey: authKey }));
  const set = <K extends keyof GeneralSettings>(k: K, v: GeneralSettings[K]) => setForm((f) => ({ ...f, [k]: v }));

  return (
    <>
      <SectionHead code="A" title="Genel Ayarlar" desc="Profil, dil, tema ve JARVIS'in açılış davranışı. Bu ayarlar yalnızca sizin hesabınıza uygulanır." />
      <div className="sc-grid">
        <Card title="Kullanıcı profili" testId="settings-profile-card">
          <Row label="Kullanıcı adı"><code data-testid="settings-profile-username">{session.user.username}</code></Row>
          <Row label="Rol"><span data-testid="settings-profile-role">{session.user.role === "admin" ? "Yönetici" : "Operatör"}</span></Row>
          <Row label="Hesap oluşturma"><span>{formatDateTime(session.user.created_at)}</span></Row>
          <Row label="Görünen ad" hint="JARVIS sizi bu adla selamlar">
            <div className="sc-inline">
              <input className="sc-input" value={name} maxLength={80} onChange={(e) => setName(e.target.value)} data-testid="settings-display-name-input" />
              <button className="sc-btn sc-btn-primary" disabled={!name.trim() || name.trim() === session.user.display_name || saveName.isPending}
                onClick={() => saveName.mutate({ display_name: name.trim() })} data-testid="settings-display-name-save-button">Kaydet</button>
            </div>
          </Row>
        </Card>

        <Card title="Dil ve tema" testId="settings-language-card">
          <Row label="Arayüz dili" hint="Şu an yalnızca Türkçe arayüz mevcut">
            <select className="sc-input" value={form.language} onChange={() => set("language", "tr")} data-testid="settings-language-select">
              <option value="tr">Türkçe</option>
              <option value="en" disabled>English (henüz yok)</option>
            </select>
          </Row>
          <Row label="Tema vurgusu" hint="Ayarlar Merkezi'nin vurgu rengi. Ana ekranın renk paleti değişmez.">
            <div className="sc-swatches" role="radiogroup">
              {ACCENTS.map((a) => (
                <button key={a.id} role="radio" aria-checked={form.accent === a.id} className={`sc-swatch sc-swatch-${a.id}${form.accent === a.id ? " is-on" : ""}`}
                  onClick={() => set("accent", a.id)} data-testid={`settings-accent-${a.id}-button`}><i />{a.label}</button>
              ))}
            </div>
          </Row>
        </Card>

        <Card title="Arayüz" testId="settings-interface-card">
          <Row label="Ayar simgesi dönüşü" hint="Ana ekrandaki 3D simgenin kendi ekseninde dönmesi">
            <Toggle checked={form.gear_rotation} onChange={(v) => set("gear_rotation", v)} testId="settings-gear-rotation-switch" label="Ayar simgesi dönüşü" />
          </Row>
          <Row label="Panel otomatik kapanma" hint={`İlgi gösterilmeyen panel ${form.panel_idle_seconds} sn sonra kapanır`}>
            <input type="range" className="sc-range" min={10} max={180} step={5} value={form.panel_idle_seconds}
              onChange={(e) => set("panel_idle_seconds", Number(e.target.value))} data-testid="settings-panel-idle-range" />
          </Row>
        </Card>

        <Card title="Başlangıç" testId="settings-startup-card">
          <Row label="Açılış animasyonu" hint="Giriş sırasında 1,9 sn'lik sistem açılış efekti">
            <Toggle checked={form.boot_animation} onChange={(v) => set("boot_animation", v)} testId="settings-boot-switch" label="Açılış animasyonu" />
          </Row>
          <Row label="Karşılama" hint="Giriş yapınca JARVIS el sallayıp selam verir">
            <Toggle checked={form.greeting} onChange={(v) => set("greeting", v)} testId="settings-greeting-switch" label="Karşılama" />
          </Row>
          <Row label="Açılışta panel" hint="Giriş yaptıktan sonra JARVIS'in kendiliğinden açacağı panel">
            <select className="sc-input" value={form.startup_panel} onChange={(e) => set("startup_panel", e.target.value as StartupPanel)} data-testid="settings-startup-panel-select">
              {STARTUP.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
            </select>
          </Row>
        </Card>
      </div>
      <SaveBar dirty={dirty} pending={save.isPending} onSave={() => save.mutate(form)} onReset={() => setForm(bundle.user.general)} testId="settings-general" />
    </>
  );
}
