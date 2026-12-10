// Turkish grapheme → viseme timeline. Turkish spelling is phonetic, so letters map to mouth shapes directly.
// A real TTS engine can later replace buildTurkishVisemeTrack with its own timed phonemes (same VisemeKey shape).

export type Viseme = "sil" | "PP" | "FF" | "DD" | "kk" | "CH" | "SS" | "nn" | "RR" | "aa" | "E" | "I" | "O" | "U";

export interface VisemeShape { open: number; wide: number; round: number }
export interface VisemeKey extends VisemeShape { t: number; viseme: Viseme; charIndex: number; stress: number }
export interface VisemeTrack { keys: VisemeKey[]; duration: number; text: string }

export const VISEME_SHAPES: Record<Viseme, VisemeShape> = {
  sil: { open: 0, wide: 0, round: 0 },
  PP: { open: 0, wide: -0.1, round: 0 },
  FF: { open: 0.12, wide: 0.2, round: 0 },
  DD: { open: 0.3, wide: 0.25, round: 0 },
  kk: { open: 0.38, wide: 0.1, round: 0 },
  CH: { open: 0.28, wide: -0.1, round: 0.45 },
  SS: { open: 0.18, wide: 0.55, round: 0 },
  nn: { open: 0.24, wide: 0.2, round: 0 },
  RR: { open: 0.3, wide: 0.05, round: 0.2 },
  aa: { open: 0.95, wide: 0.25, round: 0 },
  E: { open: 0.6, wide: 0.65, round: 0 },
  I: { open: 0.38, wide: 0.8, round: 0 },
  O: { open: 0.72, wide: -0.35, round: 0.75 },
  U: { open: 0.42, wide: -0.55, round: 1 },
};

const LETTER_VISEME: Record<string, Viseme> = {
  a: "aa", â: "aa", e: "E", ı: "I", i: "I", î: "I", o: "O", ö: "O", u: "U", ü: "U", û: "U",
  b: "PP", p: "PP", m: "PP", f: "FF", v: "FF",
  t: "DD", d: "DD", n: "nn", l: "nn", r: "RR",
  k: "kk", g: "kk", ğ: "kk", h: "kk", q: "kk", x: "kk",
  c: "CH", ç: "CH", j: "CH", ş: "CH", s: "SS", z: "SS", y: "I", w: "U",
};

const VOWELS = new Set(["aa", "E", "I", "O", "U"]);

/** Builds a timed mouth-shape track. `rate` 1 ≈ 12–13 characters per second (calm, cinematic delivery). */
export function buildTurkishVisemeTrack(text: string, rate = 1): VisemeTrack {
  const keys: VisemeKey[] = [];
  let t = 0.08;
  let wordStart = true;
  const lower = text.toLocaleLowerCase("tr-TR");
  for (let i = 0; i < lower.length; i++) {
    const ch = lower[i];
    const viseme = LETTER_VISEME[ch];
    if (viseme) {
      const vowel = VOWELS.has(viseme);
      keys.push({ t, viseme, charIndex: i, stress: wordStart && vowel ? 1 : vowel ? 0.45 : 0, ...VISEME_SHAPES[viseme] });
      if (vowel) wordStart = false;
      t += (vowel ? 0.095 : 0.062) / rate;
    } else if (/\d/.test(ch)) {
      keys.push({ t, viseme: "E", charIndex: i, stress: 0.3, ...VISEME_SHAPES.E });
      t += 0.16 / rate;
    } else {
      const pause = /[.!?]/.test(ch) ? 0.34 : /[,;:]/.test(ch) ? 0.2 : /\s/.test(ch) ? 0.06 : 0.03;
      keys.push({ t, viseme: "sil", charIndex: i, stress: 0, ...VISEME_SHAPES.sil });
      t += pause / rate;
      if (/\s|[.!?,;:]/.test(ch)) wordStart = true;
    }
  }
  keys.push({ t, viseme: "sil", charIndex: lower.length, stress: 0, ...VISEME_SHAPES.sil });
  return { keys, duration: t + 0.25, text };
}

/** Index of the key active at time t (binary search; keys are sorted by t). */
export function keyIndexAt(track: VisemeTrack, t: number): number {
  let lo = 0;
  let hi = track.keys.length - 1;
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if (track.keys[mid].t <= t) lo = mid;
    else hi = mid - 1;
  }
  return lo;
}
