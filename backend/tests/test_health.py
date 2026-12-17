import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fastapi import FastAPI
from fastapi.testclient import TestClient

from lib.auth_store import get_auth_repository
from routers import meta


class HealthEndpointTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tempdir = tempfile.TemporaryDirectory()
        self.environment = patch.dict(os.environ, {"JARVIS_SQLITE_PATH": str(Path(self.tempdir.name) / "db.sqlite3")})
        self.environment.start()
        get_auth_repository.cache_clear()
        app = FastAPI()
        app.include_router(meta.router, prefix="/api")
        self.client = TestClient(app)

    def tearDown(self) -> None:
        self.client.close()
        get_auth_repository.cache_clear()
        self.environment.stop()
        self.tempdir.cleanup()

    def test_health_ok_without_auth(self) -> None:
        response = self.client.get("/api/health")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["status"], "ok")
        self.assertEqual(body["database"], "ok")
        for key in ("app", "version", "api_version", "server_time"):
            self.assertIn(key, body)

    def test_health_degraded_when_database_fails(self) -> None:
        runtime = get_auth_repository().runtime  # initialise first
        with patch.object(runtime, "connect", side_effect=RuntimeError("boom")):
            response = self.client.get("/api/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "degraded")
        self.assertEqual(response.json()["database"], "error")


if __name__ == "__main__":
    unittest.main()
