import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock, patch

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient

from lib.hub_sqlite import HubSQLiteRepository
from lib.sqlite_runtime import SQLiteRuntime
from lib.sqlite_schema import apply_schema
from models.core import utcnow


def _reset_singletons():
    try:
        from lib.auth_store import get_auth_repository
        get_auth_repository.cache_clear()
    except Exception:
        pass


class DesktopResultFlowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tempdir = tempfile.TemporaryDirectory()
        self.tmp = Path(self.tempdir.name)
        (self.tmp / "db").mkdir(parents=True, exist_ok=True)
        self.env_patch = patch.dict("os.environ", {
            "JARVIS_MODE": "desktop",
            "JARVIS_DATA_DIR": str(self.tmp),
            "JARVIS_SQLITE_PATH": str(self.tmp / "db" / "jarvis.sqlite3"),
            "JARVIS_COOKIE_SECURE": "false",
            "JARVIS_TRUST_PROXY": "false",
            "JARVIS_TOKEN_SECRET": "test-secret",
            "JARVIS_SETTINGS_KEY": "test-settings-key-1234567890123456",
        }, clear=False)
        self.env_patch.start()
        _reset_singletons()
        import server
        # ensure auth repo is bound to this temp DB
        from lib.auth_store import get_auth_repository
        get_auth_repository.cache_clear()
        self.auth = get_auth_repository()
        self.client = TestClient(server.app)
        self.repo = HubSQLiteRepository(self.auth.runtime)
        self._seed_admin()
        self.agent_id, self.agent_token = self._register_agent()

    def tearDown(self) -> None:
        try:
            self.client.close()
        finally:
            _reset_singletons()
            self.env_patch.stop()
            self.tempdir.cleanup()

    def _seed_admin(self):
        response = self.client.post("/api/auth/setup", json={"username": "testadmin", "password": "Test-Admin-123456"})
        assert response.status_code in (200, 201), response.text
        r = self.client.post("/api/auth/login", json={"username": "testadmin", "password": "Test-Admin-123456"})
        assert r.status_code == 200, r.text
        self.csrf = self.client.cookies.get("jarvis_csrf")
        self.headers = {"X-CSRF-Token": self.csrf}

    def _register_agent(self):
        from lib.agents_sqlite import AgentsSQLiteRepository
        import hashlib
        now = utcnow()
        raw = "test-agent-token-123"
        token_hash = hashlib.sha256(raw.encode()).hexdigest()
        agent_id = "agent-1"
        AgentsSQLiteRepository(self.auth.runtime).create_agent({
            "id": agent_id,
            "name": "Test PC",
            "kind": "desktop",
            "token_hash": token_hash,
            "revoked": False,
            "expires_at": (now + timedelta(days=30)).isoformat(timespec="seconds"),
            "created_at": now.isoformat(timespec="seconds"),
            "last_heartbeat_at": now.isoformat(timespec="seconds"),
            "agent_version": "test",
            "registered_at": now.isoformat(timespec="seconds"),
            "enrollment_id": None,
            "revoked_at": None,
            "hostname": "test-host",
            "os": "windows",
            "os_version": "windows-11",
            "heartbeat_count": 0,
            "control_enabled": True,
        })
        return agent_id, raw

    def _enqueue_running_desktop_task(self):
        now = datetime.now(timezone.utc)
        task = {
            "id": "task-1",
            "agent_slug": "windows_pc",
            "op": "files.list",
            "op_name": "Klasorleri listele",
            "status": "queued",
            "environment": "desktop",
            "input": {"path": "C:/tmp"},
            "created_at": now,
            "active_key": "ak1",
        }
        self.repo.upsert_task(task)
        claimed = self.repo.claim_desktop_task(self.agent_id, [], now)
        self.assertIsNotNone(claimed)
        return claimed

    def test_rt1_claim_desktop_task_returns_datetime_started_at(self):
        claimed = self._enqueue_running_desktop_task()
        self.assertIsInstance(claimed["started_at"], datetime)
        self.assertIsNotNone(claimed["started_at"].tzinfo)

    def test_rt2_get_desktop_task_returns_datetime_started_at(self):
        self._enqueue_running_desktop_task()
        task = self.repo.get_desktop_task("task-1", self.agent_id)
        self.assertIsNotNone(task)
        self.assertIsInstance(task["started_at"], datetime)
        self.assertIsNotNone(task["started_at"].tzinfo)

    def test_rt4_successful_desktop_result_completes_task(self):
        self._enqueue_running_desktop_task()
        r = self.client.post(
            f"/api/hub/desktop/{self.agent_id}/tasks/task-1/result",
            headers={"X-Agent-Token": self.agent_token},
            json={"ok": True, "payload": {"files": [{"name": "a.txt", "kind": "file"}], "path": "C:/tmp"}},
        )
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json().get("ok"), True)
        task = self.repo.get_task("task-1")
        self.assertEqual(task["status"], "succeeded")
        self.assertIsNotNone(task["finished_at"])
        self.assertEqual(task["progress"], 100)
        self.assertIsNotNone(task["result"])
        self.assertEqual(task["result"]["metrics"]["oge"], 1)
        self.assertFalse(task.get("error"))
        self.assertIsNone(task.get("active_key"))
        agent = self.repo.get_hub_agent("windows_pc")
        self.assertEqual(agent["state"], "idle")

    def test_rt5_result_error_path_marks_failed_without_crash(self):
        self._enqueue_running_desktop_task()
        with patch("lib.hub.handlers.finalize_desktop", new=AsyncMock(side_effect=RuntimeError("boom"))):
            r = self.client.post(
                f"/api/hub/desktop/{self.agent_id}/tasks/task-1/result",
                headers={"X-Agent-Token": self.agent_token},
                json={"ok": True, "payload": {"files": []}},
            )
        self.assertEqual(r.status_code, 200, r.text)
        task = self.repo.get_task("task-1")
        self.assertEqual(task["status"], "failed")
        self.assertIn("Sonu", task.get("error") or "")  # "Sonuç işlenemedi" (encoding-safe)
        self.assertIsNotNone(task["finished_at"])
        meta = self.client.get("/api/meta")
        self.assertEqual(meta.status_code, 200)

    def test_rt5b_finish_failure_after_result_error_does_not_crash(self):
        self._enqueue_running_desktop_task()
        with patch("lib.hub.handlers.finalize_desktop", new=AsyncMock(side_effect=RuntimeError("boom"))), \
             patch("lib.hub.engine.finish", new=AsyncMock(side_effect=RuntimeError("finish-boom"))):
            r = self.client.post(
                f"/api/hub/desktop/{self.agent_id}/tasks/task-1/result",
                headers={"X-Agent-Token": self.agent_token},
                json={"ok": True, "payload": {"files": []}},
            )
        self.assertEqual(r.status_code, 200, r.text)
        meta = self.client.get("/api/meta")
        self.assertEqual(meta.status_code, 200)


class EngineFinishNormalizationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.tempdir = tempfile.TemporaryDirectory()
        self.runtime = SQLiteRuntime(Path(self.tempdir.name) / "jarvis.sqlite3")
        apply_schema(self.runtime)
        self.repo = HubSQLiteRepository(self.runtime)
        self.now = datetime.now(timezone.utc)
        self.repo.upsert_task({
            "id": "t1", "agent_slug": "windows_pc", "op": "files.list", "op_name": "Listele",
            "status": "running", "environment": "desktop", "input": {"path": "C:/tmp"},
            "created_at": self.now, "started_at": self.now.isoformat(timespec="seconds"),
            "progress": 10, "active_key": "k1",
        })

    async def asyncTearDown(self) -> None:
        self.tempdir.cleanup()

    async def _finish_with(self, started_at):
        from lib.hub import engine as en
        task = self.repo.get_task("t1")
        task["started_at"] = started_at
        with patch("lib.hub.engine.get_auth_repository") as gar, \
             patch("lib.hub.engine.remember", new=AsyncMock()), \
             patch("lib.hub.engine.log", new=AsyncMock()):
            gar.return_value = type("R", (), {"runtime": self.runtime})()
            await en.finish(task, result={"summary": "ok"}, method="desktop")
        return self.repo.get_task("t1")

    async def test_rt3_finish_accepts_iso_string_started_at(self):
        out = await self._finish_with(self.now.isoformat(timespec="seconds"))
        self.assertEqual(out["status"], "succeeded")
        self.assertEqual(out["progress"], 100)
        self.assertIsNotNone(out["finished_at"])

    async def test_rt6_finish_accepts_naive_iso_string(self):
        naive = self.now.replace(tzinfo=None).isoformat(timespec="seconds")
        out = await self._finish_with(naive)
        self.assertEqual(out["status"], "succeeded")
        self.assertIsNotNone(out["finished_at"])

    async def test_rt6_finish_accepts_datetime_object(self):
        out = await self._finish_with(self.now)
        self.assertEqual(out["status"], "succeeded")

    async def test_rt6_finish_invalid_started_at_does_not_raise(self):
        out = await self._finish_with("not-a-date")
        self.assertEqual(out["status"], "succeeded")
        self.assertEqual(out["duration_ms"], 0)

    async def test_rt6_finish_none_started_at_keeps_existing_behavior(self):
        out = await self._finish_with(None)
        self.assertEqual(out["status"], "succeeded")
        self.assertIsNotNone(out["finished_at"])


if __name__ == "__main__":
    unittest.main()