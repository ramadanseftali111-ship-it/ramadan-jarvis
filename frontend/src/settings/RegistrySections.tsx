import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { apiGet, apiPost, apiPut } from "@/lib/api";
import { errorMessage, formatDateTime } from "@/lib/ops";
import type { AiOverview, AiRouting, AiRoutingView, CapabilityPublic, CapabilityStatus, RouteTask, SettingsBundle, VoiceProviderPublic, VoiceProviderUpdate, VoiceSettings } from "@/lib/settings";
import { stopSpeech, ttsBlob } from "@/lib/speech";
import type { ChipState } from "@/settings/ui";
import { Card, Chip, Empty, Notice, Row, SectionHead, Toggle } from "@/settings/ui";

const TASK_LABEL: Record<RouteTask, [string, string]> = {
  simple: ["Basit sohbet ve komutlar", "Hızlı model · selamlaşma, kısa sorular"],
  complex: ["Karmaşık analiz", "Güçlü model · planlama, değerlendirme"],
  coding: ["Kodlama", "Kodlama modeli · kod, hata ayıklama"],
  research: ["Araştırma", "Kapsamlı analiz · karşılaştırma, rapor"],
};
const TASKS: RouteTask[] = ["simple", "complex", "coding", "research"];
const routingKey = ["settings", "ai-routing"];

// ---------------- Model Yönetimi › Görev bazlı model seçimi ----------------
export function RoutingCard({ bundle, overview }: { bundle: SettingsBundle; overview?: AiOverview }) {
  const qc = useQueryClient();
  const canEdit = bundle.can_edit_system;
  const view = useQuery({ queryKey: routingKey, queryFn: () => apiGet<AiRoutingView>("/ai/routing") });
  const [form, setForm] = useState<AiRouting | null>(null);
  const [probe, setProbe] = useState("");
  const [probeResult, setProbeResult] = useState("");
  const data = form ?? view.data?.routing;
  const providers = (overview?.providers ?? []).filter((p) => p.has_key && p.enabled);
  if (!data) return <Card title="Görev bazlı model seçimi" wide testId="ai-routing-card"><Empty>Yükleniyor…</Empty></Card>;
  const set = (patch: Partial<AiRouting>) => setForm({ ...data, ...patch });
  const save = async () => {
    try { await apiPut<AiRoutingView>("/ai/routing", data); setForm(null); await qc.invalidateQueries({ queryKey: routingKey }); toast.success("Model seçimi kaydedildi"); }
    catch (e) { toast.error(errorMessage(e)); }
  };
  const test = async () => {
    if (!probe.trim()) return;
    try { const r = await apiGet<{ task: RouteTask; reason: string }>(`/ai/routing/classify?q=${encodeURIComponent(probe)}`); setProbeResult(`${TASK_LABEL[r.task][0]} — ${r.reason}`); }
    catch (e) { setProbeResult(errorMessage(e)); }
  };
  return (
    <Card title="Görev bazlı model seçimi" wide testId="ai-routing-card" aside={<Chip state={data.enabled ? "ok" : "off"} testId="ai-routing-status">{data.enabled ? "AKILLI SEÇİM AÇIK" : "HEP VARSAYILAN"}</Chip>}>
      <p className="sc-dim sc-note">Her mesaj göreve göre sınıflandırılır ve o görevin modeliyle cevaplanır. Konuşma geçmişi ve hafıza JARVIS'in kendi veritabanında tutulduğu için model değişse de bağlam korunur.</p>
      <Row label="Akıllı model seçimi" hint="Kapalıyken her şey varsayılan modelle cevaplanır">
        <Toggle checked={data.enabled} onChange={(v) => set({ enabled: v })} disabled={!canEdit} testId="ai-routing-enabled-switch" label="Akıllı model seçimi" />
      </Row>
      <Row label="Gerekirse güçlü modele geç" hint="Seçilen model hata verirse sırayla güçlü modeli, sonra varsayılanı dener">
        <Toggle checked={data.escalate} onChange={(v) => set({ escalate: v })} disabled={!canEdit} testId="ai-routing-escalate-switch" label="Güçlü modele geç" />
      </Row>
      {TASKS.map((t) => {
        const route = data[t];
        const eff = view.data?.effective.find((e) => e.task === t);
        const prov = providers.find((p) => p.id === route.provider_id);
        return (
          <Row key={t} label={TASK_LABEL[t][0]} hint={eff && !eff.usable ? `Kullanılamıyor: ${eff.reason}` : TASK_LABEL[t][1]}>
            <div className="sc-inline">
              <select className="sc-input" value={route.provider_id} disabled={!canEdit} data-testid={`ai-route-${t}-provider`}
                onChange={(e) => { const p = providers.find((x) => x.id === e.target.value); set({ [t]: { provider_id: e.target.value, model: p?.model ?? "" } } as Partial<AiRouting>); }}>
                <option value="">Varsayılan model</option>
                {providers.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </select>
              {prov && (
                <select className="sc-input" value={route.model} disabled={!canEdit} data-testid={`ai-route-${t}-model`}
                  onChange={(e) => set({ [t]: { ...route, model: e.target.value } } as Partial<AiRouting>)}>
                  {prov.models.map((m) => <option key={m} value={m}>{m}</option>)}
                </select>
              )}
              {eff && <Chip state={eff.usable ? "ok" : route.provider_id ? "error" : "off"} testId={`ai-route-${t}-status`}>{eff.usable ? "HAZIR" : route.provider_id ? "SORUNLU" : "VARSAYILAN"}</Chip>}
            </div>
          </Row>
        );
      })}
      <Row label="Sınıflandırma testi" hint="Bir mesaj yazın; hangi görev modeline gideceğini görün (model çağrılmaz)">
        <div className="sc-inline">
          <input className="sc-input" value={probe} onChange={(e) => setProbe(e.target.value)} placeholder="ör. Bu Python hatasını çöz" data-testid="ai-routing-probe-input" />
          <button className="sc-btn" onClick={() => void test()} data-testid="ai-routing-probe-button">Dene</button>
        </div>
      </Row>
      {probeResult && <Notice testId="ai-routing-probe-result">{probeResult}</Notice>}
      {canEdit && form && <div className="sc-actions"><button className="sc-btn" onClick={() => setForm(null)} data-testid="ai-routing-reset-button">Vazgeç</button><button className="sc-btn sc-btn-primary" onClick={() => void save()} data-testid="ai-routing-save-button">Model seçimini kaydet</button></div>}
    </Card>
  );
}

// ---------------- Ses Ayarları › ElevenLabs ----------------
const vpKey = ["settings", "voice-providers"];
const PREVIEW = "Merhaba Ramadan. Bu ses profilini deniyorsun; beğenirsen varsayılan yapabilirsin.";

export function ElevenLabsCard({ bundle, form, setVoice }: { bundle: SettingsBundle; form: VoiceSettings; setVoice: (id: string) => void }) {
  const qc = useQueryClient();
  const admin = bundle.can_edit_system;
  const q = useQuery({ queryKey: vpKey, queryFn: () => apiGet<VoiceProviderPublic[]>("/voice-providers") });
  const p = q.data?.[0];
  const [key, setKey] = useState("");
  const [gender, setGender] = useState<"all" | "female" | "male">("all");
  const [busy, setBusy] = useState("");
  const run = async (label: string, fn: () => Promise<unknown>, ok?: string) => {
    setBusy(label);
    try { await fn(); await qc.invalidateQueries({ queryKey: vpKey }); if (ok) toast.success(ok); } catch (e) { toast.error(errorMessage(e)); } finally { setBusy(""); }
  };
  const update = (b: VoiceProviderUpdate, ok: string) => run("save", () => apiPut<VoiceProviderPublic>("/voice-providers/elevenlabs", b), ok);
  const preview = (id: string) => run(`prev-${id}`, async () => {
    stopSpeech();
    const blob = await ttsBlob(PREVIEW, { ...form, engine: "elevenlabs", eleven_voice_id: id });
    const url = URL.createObjectURL(blob); const a = new Audio(url); a.onended = () => URL.revokeObjectURL(url); await a.play();
  });
  if (!p) return null;
  const state: ChipState = !p.configured ? "off" : p.status === "ok" ? "ok" : p.status === "error" ? "error" : "warn";
  const voices = p.voices.filter((v) => gender === "all" || v.gender === gender);
  const chosen = form.eleven_voice_id || p.default_voice_id;
  return (
    <Card title="ElevenLabs (harici ses)" wide testId="voice-eleven-card"
      aside={<Chip state={state} testId="voice-eleven-status">{!p.configured ? "BAĞLI DEĞİL" : p.status === "ok" ? `BAĞLI · ${p.voices.length} SES` : p.status === "error" ? "HATA" : "TEST EDİLMEDİ"}</Chip>}>
      <p className="sc-dim sc-note">ElevenLabs çok doğal Türkçe sesler sunar (kendi hesabınız, ücretli). Çalışmazsa JARVIS otomatik olarak doğal sese (OpenAI) geri döner.</p>
      {p.last_error && <Notice tone="warn" testId="voice-eleven-error">{p.last_error}</Notice>}
      {admin ? (
        <Row label="API anahtarı" hint={p.configured ? `Kayıtlı: ${p.key_mask} (şifreli saklanır, geri gösterilmez)` : "elevenlabs.io › Profile › API Keys"}>
          <div className="sc-inline">
            <input className="sc-input" type="password" autoComplete="off" value={key} onChange={(e) => setKey(e.target.value)} placeholder="sk_…" data-testid="voice-eleven-key-input" />
            <button className="sc-btn sc-btn-primary" disabled={key.trim().length < 10 || !!busy} onClick={() => { void update({ api_key: key.trim() }, "Anahtar kaydedildi"); setKey(""); }} data-testid="voice-eleven-key-save">Kaydet</button>
            <button className="sc-btn" disabled={!p.configured || !!busy} onClick={() => void run("test", () => apiPost<VoiceProviderPublic>("/voice-providers/elevenlabs/test"))} data-testid="voice-eleven-test-button">{busy === "test" ? "Test ediliyor…" : "Bağlantıyı test et"}</button>
            {p.configured && <button className="sc-btn" disabled={!!busy} onClick={() => void update({ clear_key: true }, "Anahtar silindi")} data-testid="voice-eleven-clear-button">Anahtarı sil</button>}
          </div>
        </Row>
      ) : <Notice testId="voice-eleven-admin-note">Anahtarı yalnızca yönetici girebilir.</Notice>}
      {admin && p.configured && (
        <Row label="Ses modeli" hint="Multilingual v2: en iyi Türkçe kalite · Flash v2.5: en düşük gecikme">
          <select className="sc-input" value={p.model_id} onChange={(e) => void update({ model_id: e.target.value as VoiceProviderUpdate["model_id"] }, "Model kaydedildi")} data-testid="voice-eleven-model-select">
            <option value="eleven_multilingual_v2">Multilingual v2 (kalite)</option>
            <option value="eleven_flash_v2_5">Flash v2.5 (hız)</option>
            <option value="eleven_turbo_v2_5">Turbo v2.5</option>
          </select>
        </Row>
      )}
      {p.voices.length > 0 && (
        <>
          <Row label="Ses profili" hint="Kadın, erkek veya tüm sesler">
            <div className="sc-swatches" role="radiogroup">
              {(["all", "female", "male"] as const).map((g) => <button key={g} role="radio" aria-checked={gender === g} className={`sc-swatch${gender === g ? " is-on" : ""}`} onClick={() => setGender(g)} data-testid={`voice-eleven-gender-${g}`}>{{ all: "Tümü", female: "Kadın", male: "Erkek" }[g]}</button>)}
            </div>
          </Row>
          <div className="sc-list" data-testid="voice-eleven-voice-list">
            {voices.map((v) => (
              <div key={v.id} className="sc-list-item" data-testid={`voice-eleven-voice-${v.id}`}>
                <div className="sc-list-main"><strong>{v.name}</strong> <span className="sc-dim sc-note">{[v.gender === "female" ? "kadın" : v.gender === "male" ? "erkek" : v.gender, v.accent, v.age, v.description].filter(Boolean).join(" · ")}</span></div>
                <div className="sc-inline">
                  {chosen === v.id && <Chip state="ok">SEÇİLİ</Chip>}
                  {p.default_voice_id === v.id && <Chip state="info">VARSAYILAN</Chip>}
                  <button className="sc-btn" disabled={!!busy} onClick={() => void preview(v.id)} data-testid={`voice-eleven-preview-${v.id}`}>{busy === `prev-${v.id}` ? "…" : "Dinle"}</button>
                  <button className="sc-btn" onClick={() => setVoice(v.id)} data-testid={`voice-eleven-pick-${v.id}`}>Benim sesim yap</button>
                  {admin && p.default_voice_id !== v.id && <button className="sc-btn" onClick={() => void update({ default_voice_id: v.id }, "Varsayılan ses kaydedildi")} data-testid={`voice-eleven-default-${v.id}`}>Varsayılan</button>}
                </div>
              </div>
            ))}
          </div>
          {p.last_tested_at && <p className="sc-dim sc-note">Son test: {formatDateTime(p.last_tested_at)}</p>}
        </>
      )}
    </Card>
  );
}

// ---------------- S. Yetenek Kataloğu ----------------
const CAP_STATE: Record<CapabilityStatus, [ChipState, string]> = {
  active: ["ok", "AKTİF"], passive: ["off", "KAPALI"], disconnected: ["warn", "BAĞLANTISIZ"], unavailable: ["error", "KULLANILAMAZ"],
};

export function CapabilitySection() {
  const q = useQuery({ queryKey: ["settings", "capability-registry"], queryFn: () => apiGet<CapabilityPublic[]>("/capability-registry"), refetchInterval: 15000 });
  const caps = q.data ?? [];
  const groups = [...new Set(caps.map((c) => c.category))];
  const count = (s: CapabilityStatus) => caps.filter((c) => c.status === s).length;
  return (
    <section data-testid="settings-panel-yetenekler-content">
      <SectionHead code="S" title="Yetenek Kataloğu" desc="JARVIS'in gerçek yetenekleri — canlı durumdan okunur; 'Neler yapabiliyorsun?' cevabı buradan gelir" />
      <Notice testId="capability-summary">{q.isLoading ? "Yükleniyor…" : `${count("active")} aktif · ${count("passive")} kapalı · ${count("disconnected")} bağlantısız · ${count("unavailable")} kullanılamaz`}</Notice>
      <div className="sc-grid">
        {groups.map((g) => (
          <Card key={g} title={g} testId={`capability-group-${g}`}>
            {caps.filter((c) => c.category === g).map((c) => (
              <Row key={c.id} label={c.name} hint={[c.description, c.detail].filter(Boolean).join(" — ")}>
                <Chip state={CAP_STATE[c.status][0]} testId={`capability-${c.id}`}>{CAP_STATE[c.status][1]}</Chip>
              </Row>
            ))}
          </Card>
        ))}
      </div>
    </section>
  );
}
