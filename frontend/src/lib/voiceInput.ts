// Microphone → text with the browser's own speech recognition (Web Speech API: Chrome / Edge on desktop).
// Flow on click: support + secure-context check → getUserMedia (real permission prompt, chosen device, real error)
// → SpeechRecognition (tr-TR, interim results) → final text is handed to the command pipeline.
import { useCallback, useEffect, useRef, useState } from "react";

interface RecognitionAlternative { transcript: string }
interface RecognitionResult { isFinal: boolean; 0: RecognitionAlternative; length: number }
interface RecognitionEvent { resultIndex: number; results: ArrayLike<RecognitionResult> }
interface RecognitionErrorEvent { error: string; message?: string }
interface Recognition {
  lang: string; interimResults: boolean; continuous: boolean; maxAlternatives: number;
  onresult: ((e: RecognitionEvent) => void) | null;
  onerror: ((e: RecognitionErrorEvent) => void) | null;
  onend: (() => void) | null;
  onstart: (() => void) | null;
  start(): void; stop(): void; abort(): void;
}
type RecognitionCtor = new () => Recognition;

export type VoiceInputState = "idle" | "requesting" | "listening" | "error";

const recognitionCtor = (): RecognitionCtor | undefined => {
  const w = window as unknown as { SpeechRecognition?: RecognitionCtor; webkitSpeechRecognition?: RecognitionCtor };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition;
};
const inFrame = () => { try { return window.self !== window.top; } catch { return true; } };

/** Real reason for a getUserMedia failure, in Turkish. */
export function microphoneError(e: unknown): string {
  const name = e instanceof DOMException ? e.name : "";
  switch (name) {
    case "NotAllowedError":
    case "SecurityError":
      return inFrame()
        ? "Mikrofon izni verilmedi: uygulama bir önizleme çerçevesinin içinde açılmış ve çerçeve mikrofona izin vermiyor. Uygulamayı yeni bir sekmede açıp tekrar deneyin."
        : "Mikrofon izni reddedildi. Adres çubuğundaki kilit/mikrofon simgesinden bu siteye mikrofon izni verin ve tekrar deneyin.";
    case "NotFoundError":
      return "Bilgisayarda bağlı bir mikrofon bulunamadı. Mikrofonu takıp Windows ses ayarlarından etkinleştirin.";
    case "NotReadableError":
      return "Mikrofon şu anda başka bir uygulama tarafından kullanılıyor veya Windows erişimi engelliyor (Ayarlar › Gizlilik › Mikrofon).";
    case "AbortError":
      return "Mikrofon başlatılamadı (donanım yanıt vermedi). Tekrar deneyin.";
    default:
      return `Mikrofon açılamadı: ${e instanceof Error ? e.message : String(e)}`;
  }
}

/** Real reason for a SpeechRecognition error code, in Turkish ("" = not an error worth showing). */
export function recognitionError(code: string): string {
  switch (code) {
    case "not-allowed": return microphoneError(new DOMException("", "NotAllowedError"));
    case "service-not-allowed": return "Tarayıcı ses tanıma hizmetine izin vermiyor. Chrome veya Edge kullanın ve site ayarlarından mikrofona izin verin.";
    case "no-speech": return "Ses algılanmadı. Mikrofona biraz daha yakından konuşup tekrar deneyin.";
    case "audio-capture": return "Mikrofondan ses alınamadı. Seçili mikrofonun bağlı ve sessize alınmamış olduğunu kontrol edin.";
    case "network": return "Ses tanıma hizmetine bağlanılamadı. Tarayıcının ses tanıması internet bağlantısı gerektirir.";
    case "language-not-supported": return "Bu tarayıcı Türkçe ses tanımayı desteklemiyor.";
    case "aborted": return "";
    default: return `Ses tanıma hatası: ${code}`;
  }
}

export function voiceInputSupport(): string {
  if (!window.isSecureContext) return "Mikrofon yalnızca güvenli (https) bağlantıda çalışır.";
  if (!navigator.mediaDevices?.getUserMedia) return "Bu tarayıcı mikrofon erişimini desteklemiyor.";
  if (!recognitionCtor()) return "Bu tarayıcıda ses tanıma yok. Masaüstünde Chrome veya Microsoft Edge kullanın.";
  return "";
}

const WAKE = /\b(jarvis|jarvıs|carvis|cervis|çarvis|şarvis|jarviz|javis|ceyvis|jervis)\b[\s,.:!-]*/iu;

/**
 * Always-on microphone with the wake word "Jarvis". While `enabled` and not `paused` (JARVIS speaking) the browser
 * recognizer runs continuously and is restarted when the browser ends it. Only sentences that contain the wake word —
 * or the first sentence inside an "armed" window (right after turning the mic on, or right after JARVIS finished
 * speaking) — are handed to `onCommand`; everything else is dropped on the spot (never sent, stored or shown).
 * `enabled=false` aborts recognition immediately: nothing is listened to while the mic is off.
 */
export function useVoiceInput(opts: {
  enabled: boolean; paused: boolean; deviceId?: string;
  onCommand: (text: string) => void; onInterim?: (text: string) => void; onWake?: () => void;
  onFatal: (message: string) => void; onListening?: (on: boolean) => void;
}) {
  const [state, setState] = useState<VoiceInputState>("idle");
  const [error, setError] = useState("");
  const rec = useRef<Recognition | null>(null);
  const armedUntil = useRef(0);
  const permitted = useRef(false);
  const optsRef = useRef(opts);
  optsRef.current = opts;
  const live = () => optsRef.current.enabled && !optsRef.current.paused;

  const arm = useCallback((ms: number) => { armedUntil.current = Date.now() + ms; }, []);

  const fatal = useCallback((message: string) => {
    rec.current?.abort(); rec.current = null; permitted.current = false;
    setError(message); setState("error");
    optsRef.current.onListening?.(false);
    optsRef.current.onFatal(message);
  }, []);

  const handleFinal = useCallback((raw: string) => {
    const text = raw.trim();
    if (!text) return;
    const m = WAKE.exec(text);
    if (m) {
      const rest = text.slice(m.index + m[0].length).trim();
      if (rest.length > 1) { armedUntil.current = 0; optsRef.current.onCommand(rest); }
      else { arm(8000); optsRef.current.onWake?.(); } // just "Jarvis" → listen for the command
      return;
    }
    if (Date.now() < armedUntil.current) { armedUntil.current = 0; optsRef.current.onCommand(text); }
    // otherwise: ambient speech, ignored
  }, [arm]);

  const startRec = useCallback(async () => {
    if (rec.current || !live()) return;
    const unsupported = voiceInputSupport();
    if (unsupported) return fatal(unsupported);
    if (!permitted.current) { // real permission prompt (browser + Windows privacy), on the chosen device
      setState("requesting");
      try {
        const id = optsRef.current.deviceId;
        let stream: MediaStream;
        try { stream = await navigator.mediaDevices.getUserMedia({ audio: id ? { deviceId: { exact: id } } : true }); }
        catch (e) {
          if (!(e instanceof DOMException && (e.name === "OverconstrainedError" || e.name === "NotFoundError")) || !id) throw e;
          stream = await navigator.mediaDevices.getUserMedia({ audio: true }); // saved device unplugged → default mic
        }
        stream.getTracks().forEach((t) => t.stop());
        permitted.current = true;
      } catch (e) { return fatal(microphoneError(e)); }
      if (!live()) { setState("idle"); return; }
    }
    const Ctor = recognitionCtor()!;
    const r = new Ctor();
    r.lang = "tr-TR"; r.interimResults = true; r.continuous = true; r.maxAlternatives = 1;
    let netErrors = 0;
    r.onstart = () => { setState("listening"); setError(""); optsRef.current.onListening?.(true); };
    r.onresult = (e) => {
      let interim = "";
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const res = e.results[i];
        if (res.isFinal) handleFinal(res[0].transcript);
        else interim += res[0].transcript;
      }
      // only show what is addressed to JARVIS (wake word or armed window), never ambient talk
      if (interim && (WAKE.test(interim) || Date.now() < armedUntil.current)) optsRef.current.onInterim?.(interim.replace(WAKE, "").trim());
      else if (!interim) optsRef.current.onInterim?.("");
    };
    r.onerror = (e) => {
      if (e.error === "no-speech" || e.error === "aborted") return; // silence: onend restarts
      if (e.error === "network" && ++netErrors < 3) return;
      const m = recognitionError(e.error);
      if (m) fatal(m);
    };
    r.onend = () => {
      rec.current = null;
      optsRef.current.onInterim?.("");
      if (live() && permitted.current) window.setTimeout(() => void startRec(), 250); // browsers stop after silence → resume
      else { setState((s) => (s === "error" ? s : "idle")); optsRef.current.onListening?.(false); }
    };
    rec.current = r;
    try { r.start(); } catch (e) { rec.current = null; fatal(`Ses tanıma başlatılamadı: ${e instanceof Error ? e.message : String(e)}`); }
  }, [fatal, handleFinal]);

  useEffect(() => {
    if (opts.enabled && !opts.paused) void startRec();
    else if (rec.current) { const r = rec.current; rec.current = null; r.onend = null; r.abort(); setState((s) => (s === "error" ? s : "idle")); optsRef.current.onListening?.(false); }
    if (!opts.enabled) { armedUntil.current = 0; setError(""); setState("idle"); }
  }, [opts.enabled, opts.paused, startRec]);

  useEffect(() => () => { const r = rec.current; rec.current = null; if (r) { r.onend = null; r.abort(); } }, []);
  return { state, error, arm, listening: state === "listening" };
}
