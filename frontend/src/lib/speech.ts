// JARVIS speech pipeline (Ayarlar > Ses + Konuşma Sistemi).
// openai engine: natural voices from POST /api/tts (Emergent key), sentence by sentence; with "kesintisiz" on, the next
// sentence is fetched while the current one plays, so audio never gaps. browser engine: device voices with pitch.
import { apiBlob } from "@/lib/api";
import type { ConversationSettings, TtsRequest, VoiceSettings } from "@/lib/settings";

let token = 0;
let audio: HTMLAudioElement | null = null;
let streamWake: (() => void) | null = null;
// real audio state (not the lip-sync timer): the always-on microphone pauses exactly while sound is playing
let audible = false;
const audibleListeners = new Set<() => void>();
function setAudible(v: boolean) { if (audible !== v) { audible = v; audibleListeners.forEach((l) => l()); } }
export const subscribeAudible = (l: () => void) => { audibleListeners.add(l); return () => { audibleListeners.delete(l); }; };
export const isAudible = () => audible; // a waiting speakStream loop; stopSpeech() wakes it so it can exit
const sleep = (ms: number) => new Promise((r) => window.setTimeout(r, ms));

export function stopSpeech() {
  const w = streamWake; streamWake = null; w?.();
  setAudible(false);
  token++;
  if (audio) { audio.onerror = null; audio.onended = null; audio.pause(); audio.removeAttribute("src"); audio.load(); audio = null; }
  if ("speechSynthesis" in window) window.speechSynthesis.cancel();
}

/**
 * Screen spelling → spoken text. "J.A.R.V.I.S." would otherwise be split at every dot and read letter by letter;
 * all-caps names ("RAMADAN") are read as words. Acronyms of ≤3 letters (API, GPU) are left alone.
 */
export function toSpeech(text: string): string {
  return text
    // keep a real sentence end ("Ben J.A.R.V.I.S. Bana…" → "Ben Jarvis. Bana…"), drop it before a suffix ("J.A.R.V.I.S.'in")
    .replace(/J\s*\.\s*A\s*\.\s*R\s*\.\s*V\s*\.\s*I\s*\.\s*S(\s*\.)?(['’]?)/giu, (_m, dot?: string, apos?: string) => (apos ? `Jarvis${apos}` : dot ? "Jarvis." : "Jarvis"))
    .replace(/\p{Lu}{4,}/gu, (w) => w.charAt(0) + w.slice(1).toLocaleLowerCase("tr-TR"))
    .replace(/\s{2,}/g, " ")
    .trim();
}

/** Sentences (≤ 400 chars each) — the unit for natural pauses and seamless prefetch. */
export function splitSentences(text: string): string[] {
  const parts = text.replace(/\s+/g, " ").match(/[^.!?…]+[.!?…]*["')\]]*\s*/g) ?? [text];
  const out: string[] = [];
  for (const p of parts.map((x) => x.trim()).filter(Boolean)) {
    if (p.length <= 400) out.push(p);
    else for (let i = 0; i < p.length; i += 400) out.push(p.slice(i, i + 400));
  }
  return out;
}

function playBlob(blob: Blob, volume: number, my: number): Promise<void> {
  return new Promise((resolve, reject) => {
    if (my !== token) return resolve();
    const url = URL.createObjectURL(blob);
    const el = new Audio(url);
    el.volume = volume;
    audio = el;
    const done = () => { URL.revokeObjectURL(url); resolve(); };
    el.onended = done;
    // an interruption by a newer speak()/stopSpeech() is not a failure — only a real playback error rejects
    const fail = (e: unknown) => { URL.revokeObjectURL(url); if (my !== token) resolve(); else reject(e instanceof Error ? e : new Error("Ses çalınamadı")); };
    el.onerror = () => fail(new Error("Ses çalınamadı"));
    el.play().catch(fail);
  });
}

function browserSay(text: string, voice: VoiceSettings): Promise<void> {
  return new Promise((resolve) => {
    if (!("speechSynthesis" in window)) return resolve();
    const u = new SpeechSynthesisUtterance(text);
    u.lang = "tr-TR";
    u.rate = voice.rate;
    u.pitch = voice.pitch;
    u.volume = voice.volume;
    const match = window.speechSynthesis.getVoices().find((v) => v.name === voice.voice_name);
    if (match) u.voice = match;
    u.onend = () => resolve();
    u.onerror = () => resolve();
    window.speechSynthesis.speak(u);
  });
}

export const ttsBlob = (text: string, voice: VoiceSettings) =>
  apiBlob("/tts", (voice.engine === "elevenlabs"
    ? { text, engine: "elevenlabs", eleven_voice_id: voice.eleven_voice_id || null, speed: voice.rate } // server falls back to OpenAI voice on failure
    : { text, engine: "openai", voice: voice.openai_voice, model: voice.tts_model, speed: voice.rate }) satisfies TtsRequest);

export interface SpeechStream { push(text: string): void; end(): void; done: Promise<void> }

/**
 * Incremental speech: text can arrive token by token (streamed model reply). Each finished sentence is sent to TTS
 * immediately (in parallel with playback of the previous one), so the first sound starts after ONE short sentence
 * instead of after the whole answer. The first chunk is cut early at a comma when it grows long.
 * `onChunk` fires when each chunk starts sounding (lip-sync per chunk).
 */
export function speakStream(voice: VoiceSettings, conv: ConversationSettings, onChunk?: (text: string, index: number) => void): SpeechStream {
  stopSpeech();
  const my = ++token;
  const gap = conv.natural_pauses ? conv.pause_ms : 0;
  const queue: { text: string; blob?: Promise<Blob> }[] = [];
  let buf = "";
  let ended = false;
  const notify = () => { const w = streamWake; streamWake = null; w?.(); };
  const enqueue = (raw: string) => {
    const text = toSpeech(raw).trim();
    if (!text || !/[\p{L}\d]/u.test(text)) return;
    for (let i = 0; i < text.length; i += 400) {
      const part = text.slice(i, i + 400);
      queue.push({ text: part, blob: voice.engine === "browser" ? undefined : ttsBlob(part, voice) }); // TTS starts now, not when played
      queue[queue.length - 1].blob?.catch(() => undefined);
    }
    notify();
  };
  const drain = (final: boolean) => {
    for (;;) {
      const m = /[.!?…]+["')\]]?\s+/u.exec(buf);
      if (m) { enqueue(buf.slice(0, m.index + m[0].length)); buf = buf.slice(m.index + m[0].length); continue; }
      if (queue.length === 0 && buf.length > 90) { // first chunk: don't wait for a long sentence to finish
        const c = buf.lastIndexOf(", ", 90);
        if (c > 30) { enqueue(buf.slice(0, c + 1)); buf = buf.slice(c + 2); continue; }
      }
      break;
    }
    if (final && buf.trim()) { enqueue(buf); buf = ""; }
  };
  const done = (async () => {
    let i = 0;
    try { for (;;) {
      if (my !== token) return;
      if (i >= queue.length) {
        if (ended) return;
        await new Promise<void>((r) => { streamWake = r; });
        continue;
      }
      const item = queue[i];
      setAudible(true);
      if (voice.engine === "browser") {
        onChunk?.(item.text, i);
        await browserSay(item.text, voice);
      } else {
        const blob = await item.blob!;
        if (my !== token) return;
        onChunk?.(item.text, i);
        await playBlob(blob, voice.volume, my);
      }
      i++;
      if (gap && my === token && (i < queue.length || !ended)) await sleep(gap);
    } } finally { if (my === token) setAudible(false); }
  })();
  return {
    push: (t) => { if (my !== token) return; buf += t; drain(false); },
    end: () => { drain(true); ended = true; notify(); },
    done,
  };
}

/**
 * Speaks `text`. Resolves when playback finishes (or is interrupted by a newer speak/stop).
 * `onStart` fires when the first sound begins — the robot's lip-sync hooks in there.
 */
export async function speak(text: string, voice: VoiceSettings, conv: ConversationSettings, onStart?: () => void): Promise<void> {
  const s = speakStream(voice, conv, (_t, i) => { if (i === 0) onStart?.(); });
  s.push(text);
  s.end();
  return s.done;
}
