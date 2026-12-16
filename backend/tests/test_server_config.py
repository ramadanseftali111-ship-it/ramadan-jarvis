import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient
from starlette.applications import Starlette
from starlette.responses import PlainTextResponse, StreamingResponse
from starlette.routing import Route

from lib import config
from lib.http_security import HEADERS, SecurityHeadersMiddleware

CONFIG_KEYS = ("JARVIS_MODE", "JARVIS_TRUST_PROXY", "JARVIS_COOKIE_SECURE", "CORS_ORIGINS")


def clean_env(**extra):
    env = {k: v for k, v in os.environ.items() if k not in CONFIG_KEYS}
    env.update(extra)
    return patch.dict(os.environ, env, clear=True)


class ServerConfigTests(unittest.TestCase):
    def test_desktop_defaults(self) -> None:
        with clean_env(JARVIS_MODE="desktop"):
            self.assertEqual(config.mode(), "desktop")
            self.assertFalse(config.trust_proxy())
            self.assertTrue(config.cookie_secure())
            self.assertEqual(config.production_warnings(), [])

    def test_cloud_defaults(self) -> None:
        with clean_env():
            self.assertEqual(config.mode(), "cloud")
            self.assertTrue(config.trust_proxy())
            self.assertTrue(config.cookie_secure())

    def test_cloud_warns_about_risky_config(self) -> None:
        with clean_env(JARVIS_MODE="cloud", JARVIS_COOKIE_SECURE="false", JARVIS_TRUST_PROXY="false"):
            joined = " | ".join(config.production_warnings())
            self.assertIn("JARVIS_COOKIE_SECURE", joined)
            self.assertIn("CORS_ORIGINS", joined)
            self.assertIn("JARVIS_TRUST_PROXY", joined)

    def test_cloud_with_good_config_has_no_warnings(self) -> None:
        with clean_env(JARVIS_MODE="cloud", CORS_ORIGINS="https://ui.example",
                       JARVIS_COOKIE_SECURE="true", JARVIS_TRUST_PROXY="true"):
            self.assertEqual(config.production_warnings(), [])


class SecurityHeadersTests(unittest.TestCase):
    def setUp(self) -> None:
        async def home(request):
            return PlainTextResponse("ok")

        async def stream(request):
            async def chunks():
                yield b"data: 1\n\n"
                yield b"data: 2\n\n"
            return StreamingResponse(chunks(), media_type="text/event-stream")

        app = Starlette(routes=[Route("/", home), Route("/stream", stream)])
        app.add_middleware(SecurityHeadersMiddleware)
        self.client = TestClient(app)

    def tearDown(self) -> None:
        self.client.close()

    def assert_headers(self, response) -> None:
        for name, value in HEADERS:
            self.assertEqual(response.headers.get(name), value, name)

    def test_headers_on_normal_response(self) -> None:
        self.assert_headers(self.client.get("/"))

    def test_headers_on_404(self) -> None:
        response = self.client.get("/does-not-exist")
        self.assertEqual(response.status_code, 404)
        self.assert_headers(response)

    def test_streaming_response_headers_and_body_intact(self) -> None:
        with self.client.stream("GET", "/stream") as response:
            self.assert_headers(response)
            body = b"".join(response.iter_bytes())
        self.assertEqual(body, b"data: 1\n\ndata: 2\n\n")


if __name__ == "__main__":
    unittest.main()
