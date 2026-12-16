"""In-memory sliding-window rate limiter for the Windows agent protocol.

It runs AFTER token validation, so a rejected token never learns anything from
it. The server runs as one process, so a plain in-memory window is enough
(restart clears it - documented in PROGRESS.md).
"""

from __future__ import annotations

import os
import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException


class SlidingWindowLimiter:
    def __init__(self, limit: int, window_seconds: float, clock=time.monotonic) -> None:
        if limit < 1 or window_seconds <= 0:
            raise ValueError("limit and window must be positive")
        self.limit = limit
        self.window = float(window_seconds)
        self.clock = clock
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str) -> tuple[bool, float]:
        """Returns (allowed, retry_after_seconds)."""
        now = self.clock()
        with self._lock:
            hits = self._hits[key]
            while hits and hits[0] <= now - self.window:
                hits.popleft()
            if len(hits) >= self.limit:
                return False, max(0.0, hits[0] + self.window - now)
            hits.append(now)
            return True, 0.0


def _positive_env(name: str, default: int) -> int:
    try:
        return max(1, int(os.environ.get(name, str(default))))
    except ValueError:
        return default


agent_limiter = SlidingWindowLimiter(_positive_env("JARVIS_AGENT_RATE_LIMIT", 120),
                                     _positive_env("JARVIS_AGENT_RATE_WINDOW", 60))


def enforce_agent_limit(request, agent_id: str) -> None:
    """Raises 429 (with Retry-After) when one agent floods an endpoint from one IP."""
    from lib.security import client_ip

    allowed, retry_after = agent_limiter.allow(f"{agent_id}|{client_ip(request)}")
    if not allowed:
        raise HTTPException(status_code=429, detail="Çok fazla istek; kısa süre sonra tekrar deneyin",
                            headers={"Retry-After": str(int(retry_after) + 1)})
