// Browser-side mirror of backend/lib/redact.py: a typed password or API key is masked before it leaves the browser
// (the server masks again — this copy only keeps the secret off the wire and off the screen).
export const MASK = "[GİZLENDİ]";
const WORD = "(?:şifre|sifre|parola|password|passwd|pin)[\\p{L}\\d]*";
const KEY_FORMATS = /\b(?:sk-[A-Za-z0-9_-]{12,}|sk_(?:live|test)_[A-Za-z0-9]{10,}|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{30,}|gh[pousr]_[A-Za-z0-9]{20,}|eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{5,})/g;
const QUOTED = new RegExp(`(${WORD}\\s*[:=]?\\s*)(["'])(.+?)\\2`, "giu");
const ASSIGNED = new RegExp(`(${WORD}|api[ _-]?key|apikey|token|secret|anahtar[\\p{L}]*)(\\s*[:=]\\s*)(["']?)([^\\s"'\\[]{3,})\\3`, "giu");
const AS = new RegExp(`(${WORD}\\s+)(["']?)([^\\s"']{3,})\\2(\\s+(?:olarak|olsun)(?![\\p{L}]))`, "giu");
const HAS_WORD = new RegExp(WORD, "iu");
const WORD_ONLY = new RegExp(`^${WORD}$`, "iu");

function looksSecret(raw: string): boolean {
  const tok = raw.replace(/^[.,!?:;="'()]+|[.,!?:;="'()]+$/g, "");
  if (tok.length < 6 || tok.includes(MASK) || WORD_ONLY.test(tok)) return false;
  const letters = /\p{L}/u.test(tok);
  const digits = /\d/.test(tok);
  const symbols = /[^\p{L}\d'’.-]/u.test(tok);
  return letters && (digits || symbols);
}

export function maskSecrets(text: string): { text: string; count: number } {
  let count = 0;
  const sub = (re: RegExp, fn: (...m: string[]) => string) => { text = text.replace(re, (...m: string[]) => { count++; return fn(...m); }); };
  sub(KEY_FORMATS, () => MASK);
  sub(QUOTED, (_m, a) => `${a}${MASK}`);
  sub(ASSIGNED, (_m, a, b) => `${a}${b}${MASK}`);
  sub(AS, (_m, a, _q, _v, d) => `${a}${MASK}${d}`);
  if (HAS_WORD.test(text)) text = text.replace(/[^\s,;]{6,}/g, (t) => (looksSecret(t) ? (count++, MASK) : t));
  return { text, count };
}
