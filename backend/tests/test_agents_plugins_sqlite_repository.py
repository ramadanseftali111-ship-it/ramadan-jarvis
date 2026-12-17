import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from lib.agents_sqlite import AgentsSQLiteRepository, PluginsSQLiteRepository
from lib.sqlite_runtime import SQLiteRuntime
from lib.sqlite_schema import apply_schema


class AgentsPluginsSQLiteRepositoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tempdir = tempfile.TemporaryDirectory()
        self.runtime = SQLiteRuntime(Path(self.tempdir.name) / "jarvis.sqlite3")
        apply_schema(self.runtime)
        self.agents = AgentsSQLiteRepository(self.runtime)
        self.plugins = PluginsSQLiteRepository(self.runtime)

    def tearDown(self) -> None:
        self.tempdir.cleanup()

    def test_enrollment_claim_is_single_use_and_binding_is_atomic(self) -> None:
        now = datetime.now(timezone.utc)
        enrollment = {"id": "enroll-1", "label": "Laptop", "code_hash": "hash", "used": False,
                      "created_by": "admin", "created_at": now, "expires_at": now + timedelta(hours=24)}
        self.agents.create_enrollment(enrollment)
        claimed = self.agents.claim_enrollment("hash", now.isoformat(timespec="seconds"))
        self.assertIsNotNone(claimed)
        self.assertIsNone(self.agents.claim_enrollment("hash", now.isoformat(timespec="seconds")))
        self.agents.create_agent({"id": "agent-1", "name": "PC", "hostname": "pc", "os_version": "",
                                 "agent_version": "1.0", "registered_at": now, "last_heartbeat_at": None,
                                 "heartbeat_count": 0, "control_enabled": False, "revoked": False,
                                 "revoked_at": None, "token_hash": "token-hash", "enrollment_id": "enroll-1"})
        self.agents.bind_agent("enroll-1", "agent-1")
        self.assertEqual(self.agents.get_agent("agent-1")["enrollment_id"], "enroll-1")

    def test_heartbeat_revoke_rotate_and_count(self) -> None:
        now = datetime.now(timezone.utc)
        self.agents.create_agent({"id": "agent-1", "name": "PC", "hostname": "pc", "os_version": "",
                                 "agent_version": "1.0", "registered_at": now, "last_heartbeat_at": None,
                                 "heartbeat_count": 0, "control_enabled": False, "revoked": False,
                                 "revoked_at": None, "token_hash": "old", "enrollment_id": None})
        self.assertTrue(self.agents.heartbeat("agent-1", now.isoformat(timespec="seconds"), "2.0"))
        agent = self.agents.get_agent("agent-1")
        self.assertEqual(agent["heartbeat_count"], 1)
        self.assertEqual(agent["agent_version"], "2.0")
        self.assertTrue(self.agents.rotate_token("agent-1", "new"))
        self.assertEqual(self.agents.get_agent("agent-1")["token_hash"], "new")
        self.assertTrue(self.agents.revoke("agent-1", now.isoformat(timespec="seconds")))
        self.assertTrue(self.agents.get_agent("agent-1")["revoked"])
        self.assertEqual(self.agents.count(), 1)

    def test_plugin_crud_capabilities_and_slug_unique_data(self) -> None:
        now = datetime.now(timezone.utc)
        plugin = {"id": "plugin-1", "slug": "demo", "name": "Demo", "version": "1.0.0", "description": "",
                  "category": "general", "capabilities": [{"key": "read", "name": "Read", "description": "", "risk": "low", "requires_approval": False}],
                  "enabled": True, "connection_status": "", "created_at": now, "updated_at": now}
        self.plugins.create(plugin)
        self.assertEqual(self.plugins.get_by_slug("demo")["id"], "plugin-1")
        self.assertTrue(self.plugins.set_enabled("plugin-1", False, now.isoformat(timespec="seconds")))
        self.assertFalse(self.plugins.get_by_id("plugin-1")["enabled"])
        remaining = [{"key": "write", "name": "Write", "description": "", "risk": "high", "requires_approval": True}]
        self.assertTrue(self.plugins.set_capabilities("plugin-1", remaining, now.isoformat(timespec="seconds")))
        self.assertEqual(self.plugins.get_by_id("plugin-1")["capabilities"], remaining)
        reopened = PluginsSQLiteRepository(self.runtime)
        self.assertEqual(reopened.list()[0]["slug"], "demo")
        self.assertTrue(reopened.delete("plugin-1"))
        self.assertIsNone(reopened.get_by_id("plugin-1"))


if __name__ == "__main__":
    unittest.main()


class HubOnlineListTests(unittest.TestCase):
    """Regression: the online list must use the maintained heartbeat column (not the dead poll column)."""

    def setUp(self) -> None:
        import tempfile

        from lib.agents_sqlite import AgentsSQLiteRepository
        from lib.sqlite_runtime import SQLiteRuntime
        from lib.sqlite_schema import apply_schema

        self.tempdir = tempfile.TemporaryDirectory()
        self.runtime = SQLiteRuntime(Path(self.tempdir.name) / "online.sqlite3")
        apply_schema(self.runtime)
        self.repo = AgentsSQLiteRepository(self.runtime)
        from datetime import datetime, timedelta, timezone

        self.now = datetime.now(timezone.utc)
        self.cutoff = self.now - timedelta(seconds=90)

    def tearDown(self) -> None:
        self.tempdir.cleanup()

    def _insert(self, agent_id: str, heartbeat, revoked: int = 0) -> None:
        import sqlite3

        connection = sqlite3.connect(self.runtime.database_path)
        try:
            info = connection.execute("PRAGMA table_info(agents)").fetchall()
            values = {}
            for _, name, ctype, *_ in info:
                values[name] = 0 if "INT" in (ctype or "").upper() else "x"
            values.update({"id": agent_id, "token_hash": "h" * 64, "revoked": revoked,
                           "last_heartbeat_at": heartbeat.isoformat(timespec="seconds"),
                           "hub_last_poll_at": None})
            connection.execute(f"INSERT INTO agents({','.join(values)}) VALUES({','.join('?' for _ in values)})",
                               list(values.values()))
            connection.commit()
        finally:
            connection.close()

    def test_fresh_heartbeat_is_online(self) -> None:
        self._insert("fresh", self.now)
        self.assertIn("fresh", {a["id"] for a in self.repo.list_hub_online(self.cutoff)})

    def test_stale_heartbeat_is_offline_until_refreshed(self) -> None:
        from datetime import timedelta

        self._insert("stale", self.now - timedelta(minutes=10))
        self.assertNotIn("stale", {a["id"] for a in self.repo.list_hub_online(self.cutoff)})
        self.repo.heartbeat("stale", self.now.isoformat(timespec="seconds"), None)
        self.assertIn("stale", {a["id"] for a in self.repo.list_hub_online(self.cutoff)})

    def test_revoked_agent_is_hidden(self) -> None:
        self._insert("revoked", self.now, revoked=1)
        self.assertNotIn("revoked", {a["id"] for a in self.repo.list_hub_online(self.cutoff)})


class ConnStateTests(unittest.IsolatedAsyncioTestCase):
    async def test_windows_pc_connected_after_heartbeat(self) -> None:
        import os
        import sqlite3
        import tempfile
        from datetime import datetime, timezone
        from unittest.mock import patch

        from lib.auth_store import get_auth_repository
        from lib.hub import engine

        with tempfile.TemporaryDirectory() as directory, \
                patch.dict(os.environ, {"JARVIS_SQLITE_PATH": str(Path(directory) / "conn.sqlite3")}):
            get_auth_repository.cache_clear()
            runtime = get_auth_repository().runtime
            now = datetime.now(timezone.utc)
            connection = sqlite3.connect(runtime.database_path)
            try:
                info = connection.execute("PRAGMA table_info(agents)").fetchall()
                values = {}
                for _, name, ctype, *_ in info:
                    values[name] = 0 if "INT" in (ctype or "").upper() else "x"
                values.update({"id": "online-agent", "token_hash": "h" * 64, "revoked": 0,
                               "last_heartbeat_at": now.isoformat(timespec="seconds"), "hub_last_poll_at": None})
                connection.execute(f"INSERT INTO agents({','.join(values)}) VALUES({','.join('?' for _ in values)})",
                                   list(values.values()))
                connection.commit()
            finally:
                connection.close()
            status, note = await engine.conn_state("windows_pc")
            get_auth_repository.cache_clear()
        self.assertEqual(status, "connected", note)
