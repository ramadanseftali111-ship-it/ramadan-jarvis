import sys
import unittest
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fastapi import HTTPException
from starlette.requests import Request

from lib.agent_limiter import SlidingWindowLimiter, enforce_agent_limit


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class SlidingWindowLimiterTests(unittest.TestCase):
    def test_allows_up_to_limit_then_blocks_with_retry(self) -> None:
        clock = FakeClock()
        limiter = SlidingWindowLimiter(limit=3, window_seconds=60, clock=clock)
        for _ in range(3):
            self.assertEqual(limiter.allow("a"), (True, 0.0))
        allowed, retry = limiter.allow("a")
        self.assertFalse(allowed)
        self.assertGreater(retry, 0)
        # another key is unaffected
        self.assertEqual(limiter.allow("b"), (True, 0.0))

    def test_window_slides(self) -> None:
        clock = FakeClock()
        limiter = SlidingWindowLimiter(limit=2, window_seconds=10, clock=clock)
        limiter.allow("k"); limiter.allow("k")
        self.assertFalse(limiter.allow("k")[0])
        clock.advance(10.5)
        self.assertTrue(limiter.allow("k")[0])

    def test_invalid_configuration(self) -> None:
        with self.assertRaises(ValueError):
            SlidingWindowLimiter(limit=0, window_seconds=10)
        with self.assertRaises(ValueError):
            SlidingWindowLimiter(limit=1, window_seconds=0)


def request_from(ip: str = "127.0.0.1") -> Request:
    return Request({"type": "http", "method": "POST", "path": "/api/hub/desktop/x/claim",
                    "headers": [], "client": (ip, 1234), "server": ("localhost", 80),
                    "scheme": "http", "query_string": b""})


class EnforceAgentLimitTests(unittest.TestCase):
    def test_raises_429_with_retry_after_once_exhausted(self) -> None:
        import lib.agent_limiter as module
        from lib.agent_limiter import SlidingWindowLimiter as Limiter

        original = module.agent_limiter
        module.agent_limiter = Limiter(limit=2, window_seconds=60)
        try:
            enforce_agent_limit(request_from(), "agent-1")
            enforce_agent_limit(request_from(), "agent-1")
            with self.assertRaises(HTTPException) as error:
                enforce_agent_limit(request_from(), "agent-1")
            self.assertEqual(error.exception.status_code, 429)
            self.assertIn("Retry-After", error.exception.headers)
            # a different agent or IP is still allowed
            enforce_agent_limit(request_from(), "agent-2")
            enforce_agent_limit(request_from("10.0.0.9"), "agent-1")
        finally:
            module.agent_limiter = original


if __name__ == "__main__":
    unittest.main()
