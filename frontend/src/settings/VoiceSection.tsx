import { useEffect, useState } from "react";
import { toast } from "sonner";
import { apiPut } from "@/lib/api";
import { errorMessage } from "@/lib/ops";
import type { ConversationSettings, OpenAiVoice, SettingsBundle, VoiceSettings } from "@/lib/settings";
import { FEMALE_VOICES, MALE_VOICES, VOICE_LABEL, useSettingsMutation } from "@/lib/settings";
import { speak, stopSpeech } from "@/lib/speech";
import { voiceInputSupport } from "@/lib/voiceInput";
import { Card, Chip, Notice, Row, SaveBar, SectionHead, Toggle } from "@/settings/ui";
import { ElevenLabsCard } from "@/settings/RegistrySections";

const SAMPLE = "Merhaba. Ben MERIS. Bugün senin için görevleri takip ediyorum. Hazır olduğunda başlayabiliriz.";

// ---------------- H. Ses Ayarları ----------------
export function VoiceSection({ bundle }: { bundle: SettingsBundle }) {
  const saved = bundle.user.voice;
  const [form, setForm] = useState<VoiceSettings>(saved);
  const [mics, setMics] = useState<MediaDeviceInfo[]>([]);
  const [micError, setMicError] = useState("");
  const [voices, setVoices] = useState<SpeechSynthesisVoice[]>([]);
  const [playing, setPlaying] = useState(false);
  useEffect(() => setForm(saved), [saved]);
  useEffect(() => () => stopSpeech(), []);
  const ttsSupported = typeof window !== "undefined" && "speechSynthesis" in window;
  useEffect(() => {
    if (!ttsSupported) return;
    const load = () => setVoices(window.speechSynthesis.getVoices());
    load();
    window.speechSynthesis.addEventListener("voiceschanged", load);
    return () => window.speechSynthesis.removeEventListener("voiceschanged", load);
  }, [ttsSupported]);
  const save = useSettingsMutation((b: VoiceSettings) => apiPut<VoiceSettings>("/settings/voice", b), "Ses ayarları kaydedildi");
  const set = <K extends keyof VoiceSettings>(k: K, v: VoiceSettings[K]) => setForm((f) => ({ ...f, [k]: v }));
  const trVoices = voices.filter((v) => v.lang.toLowerCase().startsWith("tr"));
  const openai = form.engine === "openai";

  const preview = async () => {
    setPlaying(true);
    try { await speak(SAMPLE, form, bundle.user.conversation); } catch (e) { toast.error(errorMessage(e)); } finally { setPlaying(false); }
  };
  const listMics = async () => {
    setMicError("");
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      stream.getTracks().forEach((t) => t.stop());
      setMics((await navigator.mediaDevices.enumerateDevices()).filter((d) => d.kind === "audioinput"));
    } catch { setMicError("Mikrofon izni verilmedi veya bu cihazda mikrofon bulunamadı."); }
  };
  const VoiceButtons = ({ list, gender }: { list: OpenAiVoice[]; gender: string }) => (
    <div className="sc-voice-grid" role="radiogroup" aria-label={gender}>
      {list.map((v) => (
        <button key={v} role="radio" aria-checked={form.openai_voice === v} className={`sc-voice${form.openai_voice === v ? " is-on" : ""}`}
          onClick={() => set("openai_voice", v)} data-testid={`voice-option-${v}`}><b>{VOICE_LABEL[v].split(" · ")[0]}</b><small>{VOICE_LABEL[v].split(" · ")[1]}</small></button>
      ))}
    </div>
  );

  return (
    <>
      <SectionHead code="H" title="Ses Ayarları" desc="Kadın ve erkek doğal Türkçe sesler, konuşma hızı, ses tonu, ses seviyesi ve mikrofon." />
      <div className="sc-grid">
        <Card title="Ses motoru" wide testId="voice-engine-card" aside={<Chip state={form.voice_reply ? "ok" : "off"} testId="voice-reply-status">{form.voice_reply ? (openai ? "AÇIK · DOĞAL SES" : form.engine === "elevenlabs" ? "AÇIK · ELEVENLABS" : "AÇIK · TARAYICI SESİ") : "SESLİ YANIT KAPALI"}</Chip>}>
          <Row label="Sesli yanıt" hint="MERIS'in cevapları sesli okunur">
            <Toggle checked={form.voice_reply} onChange={(v) => set("voice_reply", v)} testId="voice-reply-switch" label="Sesli yanıt" />
          </Row>
          <Row label="Ses kaynağı" hint={openai ? "OpenAI doğal sesleri: Emergent anahtarı veya Yapay Zekâ ayarlarına eklenen OpenAI anahtarı gerekir" : form.engine === "elevenlabs" ? "ElevenLabs hesabınızın sesleri (çalışmazsa doğal sese döner)" : "Cihazınızda yüklü sesler (ücretsiz)"}>
            <div className="sc-swatches" role="radiogroup">
              <button role="radio" aria-checked={openai} className={`sc-swatch${openai ? " is-on" : ""}`} onClick={() => set("engine", "openai")} data-testid="voice-engine-openai">Doğal ses (OpenAI)</button>
              <button role="radio" aria-checked={form.engine === "browser"} className={`sc-swatch${form.engine === "browser" ? " is-on" : ""}`} onClick={() => set("engine", "browser")} data-testid="voice-engine-browser">Tarayıcı sesi</button>
              <button role="radio" aria-checked={form.engine === "elevenlabs"} className={`sc-swatch${form.engine === "elevenlabs" ? " is-on" : ""}`} onClick={() => set("engine", "elevenlabs")} data-testid="voice-engine-elevenlabs">ElevenLabs</button>
            </div>
          </Row>
          {openai && <Notice testId="voice-accent-notice">OpenAI sesleri Türkçeyi anlaşılır biçimde okur, ancak tüm sesler İngilizce için ayarlandığından hafif yabancı aksan duyulabilir. En doğal Türkçe aksan için ileride ElevenLabs bağlanabilir.</Notice>}
        </Card>
        {form.engine === "elevenlabs" && <ElevenLabsCard bundle={bundle} form={form} setVoice={(id) => set("eleven_voice_id", id)} />}
        {form.engine === "elevenlabs" ? null : openai ? (
          <Card title="Doğal ses seçimi" wide testId="voice-openai-card">
            <Row label="Kadın sesleri"><VoiceButtons list={FEMALE_VOICES} gender="Kadın sesleri" /></Row>
            <Row label="Erkek sesleri"><VoiceButtons list={MALE_VOICES} gender="Erkek sesleri" /></Row>
            <Row label="Ses kalitesi" hint="HD daha doğal, biraz daha yavaş üretilir">
              <select className="sc-input" value={form.tts_model} onChange={(e) => set("tts_model", e.target.value as VoiceSettings["tts_model"])} data-testid="voice-tts-model-select">
                <option value="tts-1">Standart (hızlı)</option><option value="tts-1-hd">HD (yüksek kalite)</option>
              </select>
            </Row>
          </Card>
        ) : (
          <Card title="Tarayıcı sesi" wide testId="voice-browser-card">
            <Row label="Ses" hint={trVoices.length ? `${trVoices.length} Türkçe ses bulundu` : "Bu cihazda Türkçe ses bulunamadı; varsayılan ses kullanılır"}>
              <select className="sc-input" value={form.voice_name} onChange={(e) => set("voice_name", e.target.value)} data-testid="voice-name-select">
                <option value="">Otomatik (tr-TR)</option>
                {(trVoices.length ? trVoices : voices).map((v) => <option key={v.name} value={v.name}>{v.name} · {v.lang}</option>)}
              </select>
            </Row>
          </Card>
        )}
        <Card title="Hız, ton ve seviye" testId="voice-tuning-card">
          <Row label="Konuşma hızı" hint={`${form.rate.toFixed(1)}×`}>
            <input type="range" className="sc-range" min={0.5} max={2} step={0.1} value={form.rate} onChange={(e) => set("rate", Number(e.target.value))} data-testid="voice-rate-range" />
          </Row>
          <Row label="Ses tonu" hint={openai ? "Doğal seslerde ton ayarı yok; ton yalnızca tarayıcı sesinde uygulanır" : `${form.pitch.toFixed(1)}`}>
            <input type="range" className="sc-range" min={0.5} max={2} step={0.1} value={form.pitch} disabled={openai} onChange={(e) => set("pitch", Number(e.target.value))} data-testid="voice-pitch-range" />
          </Row>
          <Row label="Ses seviyesi" hint={`%${Math.round(form.volume * 100)}`}>
            <input type="range" className="sc-range" min={0} max={1} step={0.05} value={form.volume} onChange={(e) => set("volume", Number(e.target.value))} data-testid="voice-volume-range" />
          </Row>
          <div className="sc-actions">
            {playing && <button className="sc-btn sc-btn-ghost" onClick={() => { stopSpeech(); setPlaying(false); }} data-testid="voice-stop-button">Durdur</button>}
            <button className="sc-btn sc-btn-primary" disabled={playing} onClick={() => void preview()} data-testid="voice-preview-button">{playing ? "Konuşuyor…" : "Sesi dene"}</button>
          </div>
        </Card>
        <Card title="Mikrofon" testId="voice-mic-card">
          <Row label="Seçili mikrofon" hint={form.microphone_label || "seçilmedi"}>
            <button className="sc-btn sc-btn-ghost" onClick={() => void listMics()} data-testid="voice-list-mics-button">Mikrofonları listele</button>
          </Row>
          {micError && <small className="sc-error" data-testid="voice-mic-error">{micError}</small>}
          {mics.length > 0 && (
            <select className="sc-input" value={form.microphone_id} data-testid="voice-mic-select"
              onChange={(e) => { const d = mics.find((m) => m.deviceId === e.target.value); setForm((f) => ({ ...f, microphone_id: d?.deviceId ?? "", microphone_label: d?.label ?? "" })); }}>
              <option value="">— varsayılan —</option>
              {mics.map((m) => <option key={m.deviceId} value={m.deviceId}>{m.label || "Adsız mikrofon"}</option>)}
            </select>
          )}
          <Row label="Sürekli dinleme (uygulama açılınca)" hint="Mikrofon açık kalır; yalnızca 'MERIS' ile başlayan cümleler komut olur. Kapalıyken hiç dinlenmez. Ana ekrandaki mikrofon düğmesi de bunu açıp kapatır.">
            <Toggle checked={form.always_listen} onChange={(v) => set("always_listen", v)} testId="voice-always-listen-switch" label="Sürekli dinleme" />
          </Row>
          <Row label="Sesli komut (konuşarak)" hint={voiceInputSupport() || "Tarayıcının ses tanıması (Chrome/Edge). Konuşma tanıma sırasında ses tarayıcının hizmetine (Google/Microsoft) gider."}>
            <Chip state={voiceInputSupport() ? "off" : "ok"} testId="voice-input-status">{voiceInputSupport() ? "DESTEKLENMİYOR" : "HAZIR · TARAYICI"}</Chip>
          </Row>
        </Card>
      </div>
      <SaveBar dirty={JSON.stringify(form) !== JSON.stringify(saved)} pending={save.isPending} onSave={() => save.mutate(form)} onReset={() => setForm(saved)} testId="settings-voice" />
    </>
  );
}

// ---------------- G. Konuşma Sistemi ----------------
export function ConversationSection({ bundle }: { bundle: SettingsBundle }) {
  const saved = bundle.user.conversation;
  const [form, setForm] = useState<ConversationSettings>(saved);
  useEffect(() => setForm(saved), [saved]);
  const save = useSettingsMutation((b: ConversationSettings) => apiPut<ConversationSettings>("/settings/conversation", b), "Konuşma ayarları kaydedildi");
  const set = <K extends keyof ConversationSettings>(k: K, v: ConversationSettings[K]) => setForm((f) => ({ ...f, [k]: v }));
  return (
    <>
      <SectionHead code="G" title="Konuşma Sistemi" desc="Yapay zekâ sohbeti, yanıt uzunluğu, doğal duraklamalar ve kesintisiz sesli yanıt." />
      <div className="sc-grid">
        <Card title="Sohbet" testId="conversation-chat-card">
          <Row label="Yapay zekâ ile sohbet" hint="Tanınmayan her mesaj varsayılan modele gider; görev ve panel komutları yerelde kalır">
            <Toggle checked={form.ai_chat} onChange={(v) => set("ai_chat", v)} testId="conversation-ai-chat-switch" label="Yapay zekâ ile sohbet" />
          </Row>
          <Row label="Yanıt uzunluğu">
            <select className="sc-input" value={form.reply_length} onChange={(e) => set("reply_length", e.target.value as ConversationSettings["reply_length"])} data-testid="conversation-length-select">
              <option value="short">Kısa (2-3 cümle)</option><option value="normal">Orta</option><option value="detailed">Ayrıntılı</option>
            </select>
          </Row>
          <Row label="Hatırlanan konuşma turu" hint={`Her yanıtta son ${form.history_turns} tur (soru + cevap) modele verilir`}>
            <input type="range" className="sc-range" min={0} max={30} step={1} value={form.history_turns} onChange={(e) => set("history_turns", Number(e.target.value))} data-testid="conversation-history-range" />
          </Row>
        </Card>
        <Card title="Akıcı sesli yanıt" testId="conversation-speech-card">
          <Row label="Doğal duraklamalar" hint={`Cümleler arasında ${form.pause_ms} ms nefes payı`}>
            <Toggle checked={form.natural_pauses} onChange={(v) => set("natural_pauses", v)} testId="conversation-pauses-switch" label="Doğal duraklamalar" />
          </Row>
          <Row label="Duraklama süresi">
            <input type="range" className="sc-range" min={0} max={1500} step={50} value={form.pause_ms} disabled={!form.natural_pauses} onChange={(e) => set("pause_ms", Number(e.target.value))} data-testid="conversation-pause-range" />
          </Row>
          <Row label="Kesintisiz sesli yanıt" hint="Bir cümle okunurken sonraki cümlenin sesi hazırlanır; boşluk oluşmaz">
            <Toggle checked={form.continuous_voice} onChange={(v) => set("continuous_voice", v)} testId="conversation-continuous-switch" label="Kesintisiz sesli yanıt" />
          </Row>
          <Notice>Sesli yanıtın açılıp kapanması ve ses seçimi Ses Ayarları bölümündedir.</Notice>
        </Card>
      </div>
      <SaveBar dirty={JSON.stringify(form) !== JSON.stringify(saved)} pending={save.isPending} onSave={() => save.mutate(form)} onReset={() => setForm(saved)} testId="settings-conversation" />
    </>
  );
}
