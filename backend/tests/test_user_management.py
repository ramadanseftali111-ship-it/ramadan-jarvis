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

from lib import security
from lib.auth_store import get_auth_repository
from routers import auth

ADMIN_PASSWORD = "Admin-Password-123"
OPERATOR_PASSWORD = "Operator-Password-123"
NEW_PASSWORD = "New-Password-456-xyz"


class UserManagementApiTests(unittest.TestCase):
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
        self.admin_client = TestClient(app)
        self.operator_client = TestClient(app)
        response = self.admin_client.post("/api/auth/setup", json={"username": "owner", "password": ADMIN_PASSWORD})
        self.assertEqual(response.status_code, 201, response.text)
        self.admin = response.json()["user"]

    def tearDown(self) -> None:
        self.admin_client.close()
        self.operator_client.close()
        for item in self.patches:
            item.stop()
        get_auth_repository.cache_clear()
        self.environment.stop()
        self.tempdir.cleanup()

    # ---------- helpers ----------
    def _csrf(self, client: TestClient) -> str:
        return client.cookies.get("jarvis_csrf") or ""

    def _headers(self, client: TestClient) -> dict:
        return {"X-CSRF-Token": self._csrf(client)}

    def _create_user(self, username: str, role: str = "operator") -> dict:
        response = self.admin_client.post("/api/users", headers=self._headers(self.admin_client),
                                          json={"username": username, "display_name": username,
                                                "password": OPERATOR_PASSWORD, "role": role})
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def _login(self, client: TestClient, username: str, password: str):
        return client.post("/api/auth/login", headers=self._headers(client),
                           json={"username": username, "password": password})

    # ---------- tests ----------
    def test_role_change(self) -> None:
        operator = self._create_user("operator")
        response = self.admin_client.patch(f"/api/users/{operator['id']}", headers=self._headers(self.admin_client),
                                          json={"role": "admin"})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["role"], "admin")
        response = self.admin_client.patch(f"/api/users/{operator['id']}", headers=self._headers(self.admin_client),
                                          json={"role": "operator"})
        self.assertEqual(response.json()["role"], "operator")

    def test_admin_guards(self) -> None:
        # self-demote and self-disable are refused
        self.assertEqual(self.admin_client.patch(f"/api/users/{self.admin['id']}", headers=self._headers(self.admin_client),
                                                 json={"role": "operator"}).status_code, 400)
        self.assertEqual(self.admin_client.patch(f"/api/users/{self.admin['id']}", headers=self._headers(self.admin_client),
                                                 json={"disabled": True}).status_code, 400)
        # repository refuses to demote the last enabled admin
        with self.assertRaises(ValueError):
            get_auth_repository().set_role(self.admin["id"], "operator")
        self.assertEqual(get_auth_repository().find_user_by_id(self.admin["id"])["role"], "admin")

    def test_password_reset_revokes_sessions(self) -> None:
        operator = self._create_user("operator")
        self.assertEqual(self._login(self.operator_client, "operator", OPERATOR_PASSWORD).status_code, 200)
        self.assertEqual(self.operator_client.get("/api/auth/me").status_code, 200)

        response = self.admin_client.post(f"/api/users/{operator['id']}/password-reset",
                                          headers=self._headers(self.admin_client), json={"password": NEW_PASSWORD})
        self.assertEqual(response.status_code, 204, response.text)

        self.assertEqual(self.operator_client.get("/api/auth/me").status_code, 401)  # old session revoked
        relogin = self._login(self.operator_client, "operator", NEW_PASSWORD)
        self.assertEqual(relogin.status_code, 200)
        self.assertTrue(relogin.json()["user"]["must_change_password"])  # forced change

    def test_operator_cannot_manage_users(self) -> None:
        operator = self._create_user("operator")
        self.assertEqual(self._login(self.operator_client, "operator", OPERATOR_PASSWORD).status_code, 200)
        self.assertEqual(self.operator_client.get("/api/users").status_code, 403)
        self.assertEqual(self.operator_client.patch(f"/api/users/{operator['id']}",
                                                   headers=self._headers(self.operator_client),
                                                   json={"role": "admin"}).status_code, 403)
        self.assertEqual(self.operator_client.post(f"/api/users/{operator['id']}/password-reset",
                                                   headers=self._headers(self.operator_client),
                                                   json={"password": NEW_PASSWORD}).status_code, 403)

    def test_self_profile_update_cannot_touch_role(self) -> None:
        operator = self._create_user("operator")
        self._login(self.operator_client, "operator", OPERATOR_PASSWORD)
        response = self.operator_client.patch("/api/auth/me", headers=self._headers(self.operator_client),
                                              json={"display_name": "Operatör", "role": "admin"})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["display_name"], "Operatör")
        self.assertEqual(response.json()["role"], "operator")  # extra field ignored
        self.assertEqual(get_auth_repository().find_user_by_id(operator["id"])["role"], "operator")

    def test_register_is_closed_by_default_and_gated(self) -> None:
        response = self.operator_client.post("/api/auth/register",
                                             json={"username": "newbie", "password": OPERATOR_PASSWORD})
        self.assertEqual(response.status_code, 403)
        with patch.dict(os.environ, {"JARVIS_ALLOW_REGISTRATION": "true"}):
            response = self.operator_client.post("/api/auth/register",
                                                 json={"username": "newbie", "password": OPERATOR_PASSWORD})
            self.assertEqual(response.status_code, 201, response.text)
            self.assertEqual(response.json()["role"], "operator")  # never admin
            duplicate = self.operator_client.post("/api/auth/register",
                                                  json={"username": "newbie", "password": OPERATOR_PASSWORD})
            self.assertEqual(duplicate.status_code, 409)
            self.assertEqual(self._login(self.operator_client, "newbie", OPERATOR_PASSWORD).status_code, 200)

    def test_unknown_user_is_404(self) -> None:
        self.assertEqual(self.admin_client.patch("/api/users/missing", headers=self._headers(self.admin_client),
                                                 json={"role": "admin"}).status_code, 404)
        self.assertEqual(self.admin_client.post("/api/users/missing/password-reset",
                                                headers=self._headers(self.admin_client),
                                                json={"password": NEW_PASSWORD}).status_code, 404)


if __name__ == "__main__":
    unittest.main()
