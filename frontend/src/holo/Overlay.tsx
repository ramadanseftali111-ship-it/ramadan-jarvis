import { useEffect, useRef, useState } from "react";
import { motion } from "motion/react";
import { CornerDownLeft, LogOut, Mic, MicOff, ShieldAlert, X } from "lucide-react";
import { toast } from "sonner";
import type { AvatarMood } from "@/avatar/controller";
import type { ActiveModel } from "@/lib/settings";
import { useVoiceInput, voiceInputSupport } from "@/lib/voiceInput";
import type { Zone } from "@/holo/commands";

export const MOOD_LABEL: Record<AvatarMood, string> = { idle: "BEKLEMEDE", listening: "DİNLİYOR", thinking: "DÜŞÜNÜYOR", speaking: "KONUŞUYOR", working: "İŞLEM YAPIYOR" };
export const PANEL_IDLE_MS = 30_000; // a panel nobody looks at closes itself: JARVIS keeps the stage clear

/** Opened by JARVIS for a command. Closes itself: `autoCloseMs` after the job is done, otherwise after
 *  PANEL_IDLE_MS without attention. Hover or keyboard focus inside pauses the countdown; leaving restarts it. */
export function HoloPanel({ title, eyebrow, slot, autoCloseMs, idleMs = PANEL_IDLE_MS, onClose, children, testId }: {
  title: string; eyebrow: string; slot: string; autoCloseMs?: number; idleMs?: number; onClose: () => void; children: React.ReactNode; testId: string;
}) {
  const [hover, setHover] = useState(false);
  const [focusIn, setFocusIn] = useState(false);
  const engaged = hover || focusIn;
  const closeRef = useRef(onClose);
  closeRef.current = onClose;
  const ms = autoCloseMs ?? idleMs; // idle timeout comes from Ayarlar > Genel (panel otomatik kapanma)
  useEffect(() => {
    if (engaged) return;
    const id = window.setTimeout(() => closeRef.current(), ms);
    return () => window.clearTimeout(id);
  }, [engaged, ms]);
  return (
    <motion.section
      layout
      className={`holo-panel slot-${slot}`}
      data-testid={testId}
      data-slot={slot}
      data-engaged={engaged}
      initial={{ opacity: 0, scale: 0.9, filter: "blur(10px)", clipPath: "inset(0 0 100% 0 round 14px)" }}
      animate={{ opacity: 1, scale: 1, filter: "blur(0px)", clipPath: "inset(0 0 0% 0 round 14px)" }}
      exit={{ opacity: 0, scale: 0.94, filter: "blur(8px)", clipPath: "inset(45% 0 45% 0 round 14px)" }}
      transition={{ duration: 0.6, ease: [0.22, 1, 0.36, 1] }}
      onPointerEnter={() => setHover(true)}
      onPointerLeave={() => setHover(false)}
      onFocusCapture={() => setFocusIn(true)}
      onBlurCapture={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setFocusIn(false); }}
    >
      <span className="hp-corner hp-corner-tl" /><span className="hp-corner hp-corner-br" />
      <span className="hp-sweep" />
      <header className="hp-head">
        <div><div className="hp-eyebrow">{eyebrow}</div><h3 className="hp-title">{title}</h3></div>
        <button className="hp-close" onClick={onClose} aria-label={`${title} panelini kapat`} data-testid={`${testId}-close-button`}><X size={14} /></button>
      </header>
      <div className="hp-body">{children}</div>
      {!engaged && (
        <div className={`hp-autoclose ${autoCloseMs ? "" : "hp-autoclose-idle"}`} data-testid={`${testId}-autoclose`} key={`${ms}-${engaged}`}>
          <span style={{ animationDuration: `${ms}ms` }} />
          <em>{autoCloseMs ? "Görev tamamlandı · panel kapanıyor" : `Kullanılmazsa ${Math.round(ms / 1000)} sn içinde kapanır`}</em>
        </div>
      )}
    </motion.section>
  );
}

/** Live robot state next to the command bar: each mood has its own motion. */
export function MoodIndicator({ mood }: { mood: AvatarMood }) {
  return (
    <div className={`mood-indicator mood-ind-${mood}`} data-testid="mood-indicator" data-mood={mood}>
      <span className="mood-bars" aria-hidden><i /><i /><i /><i /></span>
      <span className="mood-text">{MOOD_LABEL[mood]}</span>
    </div>
  );
}

/** One-time power-up sequence on load (skipped with reduced motion). */
export function BootSequence() {
  return (
    <div className="holo-boot" data-testid="boot-sequence" aria-hidden>
      <div className="boot-ring" />
      <div className="boot-lines">
        <span>ÇEKİRDEK SİSTEMLER</span><span>HOLOGRAFİK KATMAN</span><span>GÜVENLİK KALKANI</span>
      </div>
    </div>
  );
}

/** Command bar: type, or turn the microphone on (always-on listening with the wake word "Jarvis"). */
export function CommandBar({ onSubmit, onFocusChange, onMicToggle, onListenChange, micOn, micPaused, micDeviceId, mood, armRef }: {
  onSubmit: (text: string) => void; onFocusChange: (focused: boolean) => void; onMicToggle: (on: boolean) => void;
  onListenChange: (listening: boolean) => void; micOn: boolean; micPaused: boolean; micDeviceId?: string; mood: AvatarMood;
  armRef?: { current: ((ms: number) => void) | null };
}) {
  const [value, setValue] = useState("");
  const inputRef = useRef<HTMLInputElement>(null);
  const submit = (text: string) => { if (!text.trim()) return; onSubmit(text.trim()); setValue(""); };
  const voice = useVoiceInput({
    enabled: micOn, paused: micPaused, deviceId: micDeviceId,
    onInterim: setValue, // only speech addressed to JARVIS appears here
    onCommand: (text) => submit(text),
    onWake: () => toast.message("Dinliyorum…", { id: "mic-wake", duration: 2500 }),
    onFatal: (message) => { toast.error(message, { id: "mic-error", duration: 9000 }); onMicToggle(false); },
    onListening: onListenChange,
  });
  if (armRef) armRef.current = voice.arm;
  const unsupported = voiceInputSupport();
  const micLabel = micOn ? "Mikrofonu kapat (sürekli dinleme açık)" : unsupported || "Mikrofonu aç: 'Jarvis' deyip konuş";
  return (
    <div className="holo-command" data-testid="command-bar">
      <MoodIndicator mood={mood} />
      <form className={`cmd-shell mood-${mood}`} onSubmit={(e) => { e.preventDefault(); submit(value); }}>
        <span className="cmd-orb" aria-hidden />
        <input
          ref={inputRef}
          value={value}
          onChange={(e) => setValue(e.target.value)}
          onFocus={() => onFocusChange(true)}
          onBlur={() => onFocusChange(false)}
          placeholder={micOn ? (voice.listening ? "Dinliyorum… 'Jarvis' deyip konuş" : "Mikrofon hazırlanıyor…") : "Jarvis'e bir görev ver ya da mikrofona bas…"}
          aria-label="Jarvis komutu"
          data-testid="command-input"
        />
        <button type="button" className={`cmd-mic${micOn && voice.listening ? " is-listening" : ""}${voice.state === "error" ? " is-error" : ""}`}
          onClick={() => { const next = !micOn; if (next) voice.arm(8000); onMicToggle(next); }} title={voice.state === "error" ? voice.error : micLabel} aria-label={micLabel}
          aria-pressed={micOn} data-state={micOn ? (micPaused ? "paused" : voice.state) : "off"} data-testid="command-mic-button">
          {micOn && voice.state !== "error" && !unsupported ? <Mic size={15} /> : <MicOff size={15} />}
        </button>
        <button type="submit" className="cmd-send" disabled={!value.trim()} aria-label="Komutu gönder" data-testid="command-submit-button"><CornerDownLeft size={15} /></button>
      </form>
    </div>
  );
}

const ZONES: { id: Zone; label: string }[] = [
  { id: "core", label: "ÇEKİRDEK" },
  { id: "ops", label: "OPERASYON" },
  { id: "archive", label: "ARŞİV" },
];

export function DepthRail({ active, onSelect }: { active: Zone; onSelect: (zone: Zone) => void }) {
  return (
    <nav className="depth-rail" aria-label="Derinlik" data-testid="depth-rail">
      {ZONES.map((z, i) => (
        <button key={z.id} className={active === z.id ? "rail-active" : ""} onClick={() => onSelect(z.id)} data-testid={`depth-rail-${z.id}-button`}>
          <span className="rail-label">{z.label}</span><span className="rail-index">0{i}</span><i />
        </button>
      ))}
    </nav>
  );
}

const SOURCE_TR: Record<string, string> = { chat: "sohbet", greeting: "karşılama", hub: "uzman ajan", "model-check": "model doğrulama" };
const fmtTime = (iso: string) => new Date(iso).toLocaleTimeString("tr-TR", { hour: "2-digit", minute: "2-digit", second: "2-digit" });

/** Provider-verified model of the latest answer. Never shows a guessed name: unverified → "MODEL DOĞRULANAMADI". */
function ActiveModelFlag({ data }: { data?: ActiveModel }) {
  const cur = data?.current;
  if (!data || data.state === "none" || !cur) return <span className="flag-model" data-testid="hud-active-model" data-state="none" title="Henüz yapay zekâ yanıtı yok">MODEL · HENÜZ YANIT YOK</span>;
  const lines = [
    cur.verified ? `Yanıtı üreten model (sağlayıcı doğruladı): ${cur.served_model}` : "Model bilgisi doğrulanamadı: sağlayıcı model adını bildirmedi",
    `Sağlayıcı: ${cur.provider_name} · istenen: ${cur.requested_model}`,
    `Kaynak: ${SOURCE_TR[cur.source] ?? cur.source}${cur.task ? ` · görev: ${cur.task}` : ""} · ${fmtTime(cur.at)}`,
    "", "Son istekler:",
    ...data.recent.slice(0, 6).map((r) => `${fmtTime(r.at)}  ${r.served_model ?? "doğrulanamadı"}  (${SOURCE_TR[r.source] ?? r.source})`),
  ];
  return cur.verified && cur.served_model
    ? <span className="flag-model is-verified" key={`${cur.served_model}-${cur.at}`} data-testid="hud-active-model" data-state="verified" title={lines.join("\n")}>MODEL · <b data-testid="hud-active-model-name">{cur.served_model}</b></span>
    : <span className="flag-warn" data-testid="hud-active-model" data-state="unverified" title={lines.join("\n")}>MODEL BİLGİSİ DOĞRULANAMADI</span>;
}

export function TopHud({ mood, apiOnline, user, onLogout, alerts = 0, onAlerts, aiLabel, activeModel }: { mood: AvatarMood; apiOnline: boolean; user?: { name: string; role: string }; onLogout?: () => void; alerts?: number; onAlerts?: () => void; aiLabel?: string; activeModel?: ActiveModel }) {
  return (
    <header className="holo-hud" data-testid="holo-hud">
      <div className="hud-brand"><span className="hud-glyph">J</span><div><strong>RAMADAN <em>J.A.R.V.I.S.</em></strong><span data-testid="avatar-mood">{MOOD_LABEL[mood]}</span></div></div>
      <div className="hud-flags">
        <span className={apiOnline ? "flag-on" : "flag-warn"} data-testid="hud-api-status">{apiOnline ? "API BAĞLI" : "API YOK"}</span>
        {user && <ActiveModelFlag data={activeModel} />}
        {aiLabel ? <span className="flag-ai" data-testid="hud-ai-status">YAPAY ZEKÂ · {aiLabel}</span> : <span className="flag-warn" data-testid="hud-ai-status">YAPAY ZEKÂ BAĞLI DEĞİL</span>}
        <span>2.5D PROTOTİP</span>
        {alerts > 0 && <button className="hud-alert" onClick={onAlerts} data-testid="hud-security-alert"><ShieldAlert size={12} /> {alerts} GÜVENLİK OLAYI</button>}
        {user ? (
          <span className="hud-user" data-testid="hud-user"><span className="hud-user-label"><span className="hud-user-name">{user.name}</span><span className="hud-user-role"> · {user.role === "admin" ? "YÖNETİCİ" : "OPERATÖR"}</span></span>
            <button onClick={onLogout} aria-label="Oturumu kapat" data-testid="logout-button"><LogOut size={12} /> ÇIKIŞ</button>
          </span>
        ) : <span className="flag-warn" data-testid="hud-signed-out">GİRİŞ GEREKLİ</span>}
      </div>
    </header>
  );
}
