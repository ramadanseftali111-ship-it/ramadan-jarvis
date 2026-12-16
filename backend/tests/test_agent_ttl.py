import hashlib
import os
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from lib import agent_tokens
from lib.agents_sqlite import AgentsSQLiteRepository
from lib.sqlite_runtime import SQLiteRuntime
from lib.sqlite_schema import apply_schema

NOW = datetime(2026, 12, 16, 12, 0, 0, tzinfo=timezone.utc)


class TokenLifetimeHelperTests(unittest.TestCase):
    def test_legacy_token_without_expiry_stays_valid(self) -> None:
        self.assertFalse(agent_tokens.is_expired(None, NOW))
        self.assertFalse(agent_tokens.needs_renewal(None, NOW))

    def test_expired_and_valid(self) -> None:
        self.assertTrue(agent_tokens.is_expired((NOW - timedelta(seconds=1)).isoformat(), NOW))
        self.assertFalse(agent_tokens.is_expired((NOW + timedelta(hours=2)).isoformat(), NOW))

    def test_unreadable_expiry_fails_closed(self) -> None:
        self.assertTrue(agent_tokens.is_expired("not-a-date", NOW))

    def test_naive_expiry_is_treated_as_utc(self) -> None:
        self.assertFalse(agent_tokens.is_expired("2026-12-16T13:00:00", NOW))

    def test_renewal_window(self) -> None:
        with patch.dict(os.environ, {"JARVIS_AGENT_TOKEN_DAYS": "30"}):
            self.assertTrue(agent_tokens.needs_renewal((NOW + timedelta(hours=5)).isoformat(), NOW))
            self.assertFalse(agent_tokens.needs_renewal((NOW + timedelta(days=20)).isoformat(), NOW))
            with patch.dict(os.environ, {"JARVIS_AGENT_TOKEN_DAYS": "360"}):
                # window is capped at one day
                self.assertFalse(agent_tokens.needs_renewal((NOW + timedelta(days=2)).isoformat(), NOW))
                self.assertTrue(agent_tokens.needs_renewal((NOW + timedelta(hours=20)).isoformat(), NOW))

    def test_ttl_from_env(self) -> None:
        with patch.dict(os.environ, {"JARVIS_AGENT_TOKEN_DAYS": "7"}):
            self.assertEqual(agent_tokens.ttl_days(), 7)
            self.assertEqual(datetime.fromisoformat(agent_tokens.new_token_expiry(NOW)), NOW + timedelta(days=7))
        with patch.dict(os.environ, {"JARVIS_AGENT_TOKEN_DAYS": "bozuk"}):
            self.assertEqual(agent_tokens.ttl_days(), 30)

    def test_mint_hash_matches(self) -> None:
        token, token_hash = agent_tokens.mint()
        self.assertEqual(token_hash, hashlib.sha256(token.encode()).hexdigest())


class AgentTokenRepositoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tempdir = tempfile.TemporaryDirectory()
        self.runtime = SQLiteRuntime(Path(self.tempdir.name) / "db.sqlite3")
        apply_schema(self.runtime)
        self.repo = AgentsSQLiteRepository(self.runtime)
        connection = sqlite3.connect(self.runtime.database_path)
        try:
            info = connection.execute("PRAGMA table_info(agents)").fetchall()
        finally:
            connection.close()
        values = {}
        for _, name, coltype, *_ in info:
            values[name] = 0 if "INT" in (coltype or "").upper() else "x"
        values.update({"id": "agent-1", "token_hash": "old-hash",
                       "expires_at": (NOW + timedelta(hours=2)).isoformat()})
        columns = list(values)
        with self.runtime.immediate_transaction() as connection:
            connection.execute(
                f"INSERT INTO agents({','.join(columns)}) VALUES({','.join('?' for _ in columns)})",
                [values[c] for c in columns],
            )

    def tearDown(self) -> None:
        self.tempdir.cleanup()

    def test_renew_token_is_compare_and_swap(self) -> None:
        expiry = (NOW + timedelta(days=30)).isoformat()
        self.assertFalse(self.repo.renew_token("agent-1", "wrong-hash", "new-hash", expiry))
        self.assertTrue(self.repo.renew_token("agent-1", "old-hash", "new-hash", expiry))
        doc = self.repo.get_agent("agent-1")
        self.assertEqual(doc["token_hash"], "new-hash")
        self.assertEqual(doc["expires_at"], expiry)
        # the old token can never renew again
        self.assertFalse(self.repo.renew_token("agent-1", "old-hash", "x", expiry))

    def test_rotate_sets_expiry(self) -> None:
        expiry = (NOW + timedelta(days=30)).isoformat()
        self.assertTrue(self.repo.rotate_token("agent-1", "rotated", expiry))
        doc = self.repo.get_agent("agent-1")
        self.assertEqual((doc["token_hash"], doc["expires_at"]), ("rotated", expiry))

    def test_expiry_states_of_stored_values(self) -> None:
        self.assertTrue(agent_tokens.is_expired("2000-01-01T00:00:00+00:00", NOW))
        self.assertFalse(agent_tokens.is_expired((NOW + timedelta(days=1)).isoformat(), NOW))


if __name__ == "__main__":
    unittest.main()
