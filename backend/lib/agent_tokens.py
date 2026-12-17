"""Agent token lifetime helpers (design recorded in PROGRESS.md).

Backward compatible by construction: a NULL ``agents.expires_at`` means "never
expires", which is exactly how every token issued before this feature looks.
New tokens get a TTL; when a token comes close to expiry the next successful
claim renews it seamlessly via the ``X-Agent-Token-Renewed`` response header.
"""

from __future__ import annotations

import hashlib
import os
import secrets
from datetime import datetime, timedelta, timezone


def ttl_days() -> int:
    try:
        return max(1, int(os.environ.get("JARVIS_AGENT_TOKEN_DAYS", "30")))
    except ValueError:
        return 30


def _parse(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def new_token_expiry(now: datetime | None = None) -> str:
    now = now or datetime.now(timezone.utc)
    return (now + timedelta(days=ttl_days())).isoformat(timespec="seconds")


def is_expired(expires_at: str | None, now: datetime | None = None) -> bool:
    """Legacy tokens (no expiry) stay valid; an unreadable expiry fails closed."""
    if not expires_at:
        return False
    parsed = _parse(expires_at)
    if parsed is None:
        return True
    return parsed <= (now or datetime.now(timezone.utc))


def needs_renewal(expires_at: str | None, now: datetime | None = None) -> bool:
    """True once less than a quarter of the TTL (at most one day) is left."""
    parsed = _parse(expires_at)
    if parsed is None:
        return False
    remaining = parsed - (now or datetime.now(timezone.utc))
    window = min(timedelta(days=ttl_days() / 4), timedelta(days=1))
    return remaining <= window


def mint() -> tuple[str, str]:
    """A fresh agent token and the sha256 hash that is stored in the database."""
    token = secrets.token_urlsafe(32)
    return token, hashlib.sha256(token.encode()).hexdigest()
