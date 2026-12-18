import inspect
import os
from datetime import datetime, timedelta, timezone

import pytest

from lib.hub_postgres import HubPostgresRepository
from lib.hub_sqlite import HubSQLiteRepository


def test_public_method_signatures_match():
    s = {n for n, f in inspect.getmembers(HubSQLiteRepository, predicate=inspect.isfunction) if not n.startswith("_")}
    p = {n for n, f in inspect.getmembers(HubPostgresRepository, predicate=inspect.isfunction) if not n.startswith("_")}
    assert s == p
    for name in s:
        ss = inspect.signature(getattr(HubSQLiteRepository, name))
        ps = inspect.signature(getattr(HubPostgresRepository, name))
        assert list(ss.parameters.keys()) == list(ps.parameters.keys())
        assert [param.default for param in ss.parameters.values()] == [param.default for param in ps.parameters.values()]


def test_generated_pg_repo_has_no_question_placeholders_and_uses_count_alias():
    from pathlib import Path
    src = Path(__file__).resolve().parents[1] / "lib" / "hub_postgres.py"
    t = src.read_text(encoding="utf-8")
    assert "?" not in t
    assert "count(*) AS count" in t
    assert "HubPostgresRepository" in t
    assert "class HubPostgresRepository" in t


class FakeCursor:
    def __init__(self, db): self.db=db; self.rowcount=0; self._rows=[]; self._one=None
    def execute(self, sql, params=None):
        s=sql.strip(); p=params or ()
        self.db.calls.append(s)
        if s.startswith("SELECT * FROM hub_connections WHERE platform_slug=%s"):
            row=self.db.connections.get(p[0]); self._rows=[dict(row)] if row else []
        elif s.startswith("INSERT INTO hub_connections(") and "ON CONFLICT(platform_slug) DO UPDATE" in s:
            slug=p[0]
            old=self.db.connections.get(slug, {})
            self.db.connections[slug]={"platform_slug":slug, "config":p[1], "secret_masks":p[2], "creds_enc":p[3], "status":p[4], "last_error":p[5], "status_note":p[6], "updated_at":p[7], "created_at":old.get("created_at", p[8]), "webhook_token_enc":p[9], "browser_allowed":p[10], "oauth_connected":p[11], "granted_scopes":p[12], "method":p[13], "last_tested_at":p[14]}
            self.rowcount=1
        elif s.startswith("INSERT INTO hub_oauth_states("):
            self.db.oauth[p[0]]={"state_hash":p[0],"slug":p[1],"redirect_uri":p[2],"actor":p[3],"created_at":p[4],"expires_at":p[5]}
            self.rowcount=1
        elif s.startswith("SELECT * FROM hub_oauth_states WHERE state_hash=%s AND expires_at>%s"):
            row=self.db.oauth.get(p[0]); self._rows=[dict(row)] if row and row["expires_at"]>p[1] else []
        elif s.startswith("DELETE FROM hub_oauth_states WHERE state_hash=%s"):
            self.rowcount=1 if self.db.oauth.pop(p[0], None) else 0
        elif s.startswith("DELETE FROM hub_connections WHERE platform_slug=%s"):
            self.rowcount=1 if self.db.connections.pop(p[0], None) else 0
        elif s.startswith("SELECT * FROM hub_tasks WHERE active_key=%s"):
            row=next((t for t in self.db.tasks.values() if t.get("active_key")==p[0]), None)
            self._rows=[dict(row)] if row else []
        elif s.startswith("SELECT id FROM hub_tasks WHERE active_key=%s"):
            row=next((t for t in self.db.tasks.values() if t.get("active_key")==p[0]), None)
            self._rows=[{"id":row["id"]}] if row else []
        elif s.startswith("INSERT INTO hub_tasks("):
            # map by position from known insert
            keys=("id","agent_slug","op","op_name","input","status","progress","progress_note","method","environment","data_mode","result","error","requires_approval","approved","approval_id","parent_id","run_id","origin","created_by","attempts","active_key","desktop_agent_id","created_at","started_at","finished_at","duration_ms")
            self.db.tasks[p[0]]=dict(zip(keys,p)); self.rowcount=1
        elif s.startswith("INSERT INTO hub_approvals("):
            keys=("id","task_id","agent_slug","op","title","summary","risk","payload","data_mode","status","created_at","expires_at","decided_by","decided_at","note")
            self.db.approvals[p[0]]=dict(zip(keys,p)); self.rowcount=1
        elif s.startswith("SELECT * FROM hub_tasks WHERE id=%s"):
            row=self.db.tasks.get(p[0]); self._rows=[dict(row)] if row else []
        else:
            raise NotImplementedError(s)
        self._one = self._rows[0] if self._rows else None
    def fetchone(self): return self._one
    def fetchall(self): return list(self._rows)
    def __enter__(self): return self
    def __exit__(self, *a): return False
class FakeConn:
    def __init__(self, db): self.db=db
    def cursor(self): return FakeCursor(self.db)
    def execute(self, sql, params=None):
        cur=self.cursor(); cur.execute(sql, params); return cur
    def transaction(self):
        class Tx:
            def __enter__(self_): return self_
            def __exit__(self_, *a): return False
        return Tx()
    def close(self): return None
class _Ctx:
    def __init__(self, conn): self.conn=conn
    def __enter__(self): return self.conn
    def __exit__(self, *a): return False
class _TxCtx:
    def __init__(self, conn): self.conn=conn
    def __enter__(self): return self.conn
    def __exit__(self, *a): return False
class FakeDB:
    def __init__(self): self.connections={}; self.oauth={}; self.tasks={}; self.approvals={}; self.calls=[]
class FakeRuntime:
    def __init__(self, db=None): self.db=db or FakeDB()
    def connect(self): return _Ctx(FakeConn(self.db))
    def transaction(self): return _TxCtx(FakeConn(self.db))
    def immediate_transaction(self): return self.transaction()


def test_fake_connection_oauth_and_task_dedupe_minimal():
    """FAKE contract smoke (limited). No real PostgreSQL."""
    rt = FakeRuntime(); repo = HubPostgresRepository(rt)
    now = datetime.now(timezone.utc)
    repo.upsert_connection("telegram", {"config": {"a": 1}, "secret_masks": {}, "creds_enc": "enc", "status": "ok"})
    got = repo.get_connection("telegram")
    assert got["config"] == {"a": 1}
    repo.create_oauth_state("s1", "slack", "http://x", "u1", now, now+timedelta(minutes=5))
    claimed = repo.claim_oauth_state("s1", now)
    assert claimed["slug"] == "slack"
    assert repo.claim_oauth_state("s1", now) is None

    task = {"id":"t1","agent_slug":"a","op":"op","op_name":"op","input":{},"status":"queued","progress":0,"progress_note":"","method":"manual","environment":"cloud","data_mode":"live","result":None,"error":None,"requires_approval":False,"approved":False,"approval_id":None,"parent_id":None,"run_id":None,"origin":"hub","created_by":"u","attempts":0,"active_key":"k1","desktop_agent_id":None,"created_at":now,"started_at":None,"finished_at":None,"duration_ms":0}
    assert repo.upsert_task(dict(task)) is True
    assert repo.upsert_task(dict(task)) is False  # active_key dedupe
    # enqueue with approval returns existing on active_key
    got_existing = repo.enqueue_task(dict(task), None)
    assert got_existing["id"] == "t1"


@pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="Real PostgreSQL not available (DATABASE_URL not set)")
def test_real_postgres_hub_smoke():
    """REAL DB smoke test. Runs only when DATABASE_URL is explicitly provided."""
    import sys, pathlib
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    from _pg_real_test_guard import require_isolated_pg_test_target
    require_isolated_pg_test_target()
    from lib.postgres_runtime import PostgresRuntime
    from lib.postgres_migrations import apply_migrations
    runtime = PostgresRuntime(); apply_migrations(runtime)
    repo = HubPostgresRepository(runtime)
    repo.list_hub_agents()
    runtime.close()
