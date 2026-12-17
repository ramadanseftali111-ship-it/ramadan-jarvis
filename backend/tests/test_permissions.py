import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fastapi import FastAPI
from fastapi.testclient import TestClient

from lib import permissions, security
from lib.auth_store import get_auth_repository
from routers import auth

ADMIN_PASSWORD = "Admin-Password-123"
OPERATOR_PASSWORD = "Operator-Password-123"


class PermissionMatrixTests(unittest.TestCase):
    def test_operator_is_subset_of_admin(self) -> None:
        self.assertTrue(permissions.features_for("operator") <= permissions.features_for("admin"))

    def test_unknown_role_has_no_features(self) -> None:
        self.assertEqual(permissions.features_for("guest"), frozenset())
        self.assertFalse(permissions.can("guest", "tasks"))

    def test_admin_only_features(self) -> None:
        for feature in ("users", "security", "audit", "backups", "permissions"):
            self.assertTrue(permissions.can("admin", feature), feature)
            self.assertFalse(permissions.can("operator", feature), feature)


class PermissionApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tempdir = tempfile.TemporaryDirectory()
        self.environment = patch.dict(os.environ, {
            "JARVIS_MODE": "desktop", "JARVIS_COOKIE_SECURE": "false",
            "JARVIS_SQLITE_PATH": str(Path(self.tempdir.name) / "db.sqlite3"),
        })
        self.environment.start()
        get_auth_repository.cache_clear()
        self.patches = [
            patch.object(auth, "record", new_callable=AsyncMock),
            patch.object(security, "record", new_callable=AsyncMock),
        ]
        for item in self.patches:
            item.start()
        app = FastAPI()
        app.include_router(auth.router, prefix="/api")
        self.client = TestClient(app)
        response = self.client.post("/api/auth/setup", json={"username": "owner", "password": ADMIN_PASSWORD})
        self.assertEqual(response.status_code, 201, response.text)

    def tearDown(self) -> None:
        self.client.close()
        for item in self.patches:
            item.stop()
        get_auth_repository.cache_clear()
        self.environment.stop()
        self.tempdir.cleanup()

    def _csrf(self) -> str:
        return self.client.cookies.get("jarvis_csrf") or ""

    def _login(self, username: str, password: str) -> None:
        response = self.client.post("/api/auth/login", json={"username": username, "password": password},
                                    headers={"X-CSRF-Token": self._csrf()})
        self.assertEqual(response.status_code, 200, response.text)

    def test_self_permissions_and_matrix(self) -> None:
        admin_view = self.client.get("/api/permissions").json()
        self.assertEqual(admin_view["role"], "admin")
        self.assertIn("users", admin_view["features"])

        matrix = self.client.get("/api/permissions/matrix")
        self.assertEqual(matrix.status_code, 200, matrix.text)
        roles = matrix.json()["roles"]
        self.assertEqual(set(roles), {"admin", "operator"})
        self.assertTrue(set(roles["operator"]) <= set(roles["admin"]))

        created = self.client.post("/api/users", headers={"X-CSRF-Token": self._csrf()},
                                   json={"username": "operator", "display_name": "Op",
                                         "password": OPERATOR_PASSWORD, "role": "operator"})
        self.assertEqual(created.status_code, 201, created.text)
        self._login("operator", OPERATOR_PASSWORD)
        operator_view = self.client.get("/api/permissions").json()
        self.assertEqual(operator_view["role"], "operator")
        self.assertNotIn("users", operator_view["features"])
        self.assertIn("tasks", operator_view["features"])
        self.assertEqual(self.client.get("/api/permissions/matrix").status_code, 403)


if __name__ == "__main__":
    unittest.main()
