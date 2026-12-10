"""Detects passwords / API keys typed into the command bar and masks them BEFORE any external model call or storage.

Rules (conservative — a masked harmless word is better than a leaked secret):
- well-known key formats anywhere (sk-…, sk_live_…, AKIA…, AIza…, ghp_…, JWT);
- "şifre/parola/password/pin … : X", "… = X", "şifremi X olarak değiştir";
- inside a sentence that mentions a password word, every token that looks like a password
  (≥6 chars and mixes letters with digits or symbols, e.g. "hayat123R@").
"""

import re

MASK = "[GİZLENDİ]"
_WORD = r"(?:şifre|sifre|parola|password|passwd|pin)\w*"
_KEY_FORMATS = re.compile(
    r"\b(?:sk-[A-Za-z0-9_\-]{12,}|sk_(?:live|test)_[A-Za-z0-9]{10,}|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_\-]{30,}"
    r"|gh[pousr]_[A-Za-z0-9]{20,}|eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{5,})")
_ASSIGNED = re.compile(rf"({_WORD}|api[ _-]?key|apikey|token|secret|anahtar\w*)(\s*[:=]\s*)([\"']?)([^\s\"'\[]{{3,}})\3", re.I)
_AS = re.compile(rf"({_WORD}\s+)([\"']?)([^\s\"']{{3,}})\2(\s+(?:olarak|olsun)\b)", re.I)
_QUOTED = re.compile(rf"({_WORD}\s*[:=]?\s*)([\"'])(.+?)\2", re.I)
_HAS_WORD = re.compile(_WORD, re.I)
_TOKEN = re.compile(r"[^\s,;]{6,}")


def _looks_secret(tok: str) -> bool:
    tok = tok.strip(".,!?:;=\"'()")
    if len(tok) < 6 or MASK in tok or _HAS_WORD.fullmatch(tok):
        return False
    letters = any(c.isalpha() for c in tok)
    digits = any(c.isdigit() for c in tok)
    symbols = any(not c.isalnum() and c not in "'’-." for c in tok)  # "JARVIS'in", "e-posta" are words, not secrets
    return letters and (digits or symbols)


def redact(text: str) -> tuple[str, int]:
    """Returns (masked text, number of masked secrets)."""
    count = 0

    def sub(pattern: re.Pattern, repl, s: str) -> str:
        nonlocal count
        out, n = pattern.subn(repl, s)
        count += n
        return out

    text = sub(_KEY_FORMATS, MASK, text)
    text = sub(_QUOTED, lambda m: f"{m.group(1)}{MASK}", text)
    text = sub(_ASSIGNED, lambda m: f"{m.group(1)}{m.group(2)}{MASK}", text)
    text = sub(_AS, lambda m: f"{m.group(1)}{MASK}{m.group(4)}", text)
    if _HAS_WORD.search(text):
        def tok(m: re.Match) -> str:
            nonlocal count
            if _looks_secret(m.group(0)):
                count += 1
                return MASK
            return m.group(0)
        text = _TOKEN.sub(tok, text)
    return text, count


PASSWORD_INTENT = re.compile(rf"{_WORD}.*(değiştir|degistir|güncelle|yenile|sıfırla|ayarla|yap|belirle|olsun)", re.I)
