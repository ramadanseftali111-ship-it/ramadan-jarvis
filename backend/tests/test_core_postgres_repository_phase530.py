import inspect
import os
from datetime import datetime, timezone

import pytest

from lib.core_postgres import (
    ActionsPostgresRepository, AIAgentsPostgresRepository, AssistantPendingPostgresRepository,
    ChatPostgresRepository, DiagnosticRunsPostgresRepository, ModelUsagePostgresRepository,
    StatusChecksPostgresRepository, VoiceProvidersPostgresRepository,
)
from lib.core_sqlite import (
    ActionsSQLiteRepository, AIAgentsSQLiteRepository, AssistantPendingSQLiteRepository,
    ChatSQLiteRepository, DiagnosticRunsSQLiteRepository, ModelUsageSQLiteRepository,
    StatusChecksSQLiteRepository, VoiceProvidersSQLiteRepository,
)


PAIRS = [
    (ActionsSQLiteRepository, ActionsPostgresRepository),
    (ChatSQLiteRepository, ChatPostgresRepository),
    (AIAgentsSQLiteRepository, AIAgentsPostgresRepository),
    (StatusChecksSQLiteRepository, StatusChecksPostgresRepository),
    (DiagnosticRunsSQLiteRepository, DiagnosticRunsPostgresRepository),
    (ModelUsageSQLiteRepository, ModelUsagePostgresRepository),
    (AssistantPendingSQLiteRepository, AssistantPendingPostgresRepository),
    (VoiceProvidersSQLiteRepository, VoiceProvidersPostgresRepository),
]


def test_public_method_signatures_match_all_core_repos():
    for s_cls, p_cls in PAIRS:
        s = {n for n, f in inspect.getmembers(s_cls, predicate=inspect.isfunction) if not n.startswith("_")}
        p = {n for n, f in inspect.getmembers(p_cls, predicate=inspect.isfunction) if not n.startswith("_")}
        assert s == p, (s_cls.__name__, s ^ p)
        for name in s:
            ss = inspect.signature(getattr(s_cls, name))
            ps = inspect.signature(getattr(p_cls, name))
            assert list(ss.parameters.keys()) == list(ps.parameters.keys()), name
            assert [x.default for x in ss.parameters.values()] == [x.default for x in ps.parameters.values()], name


class FakeCursor:
    def __init__(self, db, fail_on=None):
        self.db=db; self.fail_on=fail_on; self.rowcount=0; self._rows=[]
    def execute(self, sql, params=None):
        s=sql.strip(); p=params or ()
        self.db.calls.append(s)
        if self.fail_on and self.fail_on in s: raise RuntimeError("forced failure")
        # actions
        if s.startswith("INSERT INTO actions("):
            keys=["id","agent_id","agent_name","kind","risk","target","reason","requested_by","status","requires_target_confirmation","created_at","expires_at","decided_at","decided_by","decision_note","execution_status"]
            self.db.actions[p[0]]=dict(zip(keys,p)); self.rowcount=1
        elif s.startswith("SELECT * FROM actions WHERE id=%s"):
            r=self.db.actions.get(p[0]); self._rows=[dict(r)] if r else []
        elif s.startswith("SELECT * FROM actions WHERE status=%s ORDER BY created_at DESC LIMIT %s"):
            rows=[dict(v) for v in self.db.actions.values() if v["status"]==p[0]]
            rows.sort(key=lambda x:x["created_at"], reverse=True); self._rows=rows[:p[1]]
        elif s.startswith("SELECT count(*) AS count FROM actions WHERE status='pending_approval' AND expires_at>=%s"):
            n=sum(1 for v in self.db.actions.values() if v["status"]=="pending_approval" and v["expires_at"]>=p[0])
            self._rows=[{"count":n}]
        elif s.startswith("UPDATE actions SET status=%s,decided_at=%s,decided_by=%s,decision_note=%s WHERE id=%s AND status='pending_approval'"):
            a=self.db.actions.get(p[4])
            if a and a["status"]=="pending_approval": a.update({"status":p[0],"decided_at":p[1],"decided_by":p[2],"decision_note":p[3]}); self.rowcount=1
            else: self.rowcount=0
        # chat
        elif s.startswith("INSERT INTO chat_messages("):
            keys=["id","user_id","role","text","provider_name","model","served_model","created_at"]
            self.db.chat.append(dict(zip(keys,p))); self.rowcount=1
        elif s.startswith("SELECT * FROM chat_messages WHERE user_id=%s ORDER BY created_at DESC LIMIT %s"):
            rows=[dict(v) for v in self.db.chat if v["user_id"]==p[0]]
            rows.sort(key=lambda x:x["created_at"], reverse=True); self._rows=rows[:p[1]]
        elif s.startswith("SELECT * FROM chat_messages WHERE user_id=%s ORDER BY created_at DESC"):
            rows=[dict(v) for v in self.db.chat if v["user_id"]==p[0]]
            rows.sort(key=lambda x:x["created_at"], reverse=True); self._rows=rows
        elif s.startswith("SELECT count(*) AS count FROM chat_messages WHERE user_id=%s"):
            self._rows=[{"count":sum(1 for v in self.db.chat if v["user_id"]==p[0])}]
        elif s.startswith("DELETE FROM chat_messages WHERE id=%s AND user_id=%s"):
            before=len(self.db.chat); self.db.chat=[m for m in self.db.chat if not (m["id"]==p[0] and m["user_id"]==p[1])]; self.rowcount=before-len(self.db.chat)
        elif s.startswith("DELETE FROM chat_messages WHERE user_id=%s"):
            before=len(self.db.chat); self.db.chat=[m for m in self.db.chat if m["user_id"]!=p[0]]; self.rowcount=before-len(self.db.chat)
        # assistant pending
        elif s.startswith("INSERT INTO assistant_pending("):
            keys=["id","user_id","summary","level","ops","status","source","result","created_at","expires_at"]
            self.db.pending.append(dict(zip(keys,p))); self.rowcount=1
        elif s.startswith("SELECT * FROM assistant_pending WHERE id=%s AND user_id=%s"):
            row=next((v for v in self.db.pending if v["id"]==p[0] and v["user_id"]==p[1]), None); self._rows=[dict(row)] if row else []
        elif s.startswith("SELECT * FROM assistant_pending WHERE user_id=%s AND status='pending' AND expires_at>%s ORDER BY created_at DESC LIMIT 20"):
            rows=[dict(v) for v in self.db.pending if v["user_id"]==p[0] and v["status"]=="pending" and v["expires_at"]>p[1]]
            rows.sort(key=lambda x:x["created_at"], reverse=True); self._rows=rows[:20]
        # voice providers
        elif s.startswith("SELECT * FROM voice_providers WHERE slug=%s"):
            row=self.db.voice.get(p[0]); self._rows=[dict(row)] if row else []
        elif s.startswith("INSERT INTO voice_providers("):
            keys=["slug","name","api_key_enc","key_mask","status","last_error","last_tested_at","model_id","default_voice_id","voices"]
            self.db.voice[p[0]]=dict(zip(keys,p)); self.rowcount=1
        elif s.startswith("UPDATE voice_providers SET "):
            # simple single-field/known updates
            row=self.db.voice.get(p[-1])
            if row:
                # parse assignment names
                set_part=s.split(" SET ",1)[1].split(" WHERE ")[0]
                fields=[x.split("=")[0] for x in set_part.split(",")]
                for f,val in zip(fields,p[:-1]): row[f]=val
                self.rowcount=1
            else: self.rowcount=0
        else:
            raise NotImplementedError(s)
    def executemany(self, sql, seq):
        for params in seq:
            self.execute(sql, params)
    def fetchone(self): return self._rows[0] if self._rows else None
    def fetchall(self): return list(self._rows)
    def __enter__(self): return self
    def __exit__(self, *a): return False
class FakeConn:
    def __init__(self, db, fail_on=None): self.db=db; self.fail_on=fail_on
    def cursor(self): return FakeCursor(self.db, fail_on=self.fail_on)
    def transaction(self):
        db=self.db
        class Tx:
            def __enter__(self_): self_.snap=( {k:dict(v) for k,v in db.actions.items()}, list(db.chat), list(db.pending), {k:dict(v) for k,v in db.voice.items()} ); return self_
            def __exit__(self_, exc_type, exc, tb):
                if exc_type:
                    db.actions={k:dict(v) for k,v in self_.snap[0].items()}; db.chat=list(self_.snap[1]); db.pending=list(self_.snap[2]); db.voice={k:dict(v) for k,v in self_.snap[3].items()}
                return False
        return Tx()
    def close(self): return None
class _Ctx:
    def __init__(self, conn): self.conn=conn
    def __enter__(self): return self.conn
    def __exit__(self, *a): return False
class _TxCtx:
    def __init__(self, conn): self.conn=conn; self.tx=conn.transaction()
    def __enter__(self): self.tx.__enter__(); return self.conn
    def __exit__(self, exc_type, exc, tb): return self.tx.__exit__(exc_type, exc, tb)
class FakeDB:
    def __init__(self): self.actions={}; self.chat=[]; self.pending=[]; self.voice={}; self.calls=[]
class FakeRuntime:
    def __init__(self, db=None, fail_on=None): self.db=db or FakeDB(); self.fail_on=fail_on
    def connect(self): return _Ctx(FakeConn(self.db, fail_on=self.fail_on))
    def transaction(self): return _TxCtx(FakeConn(self.db, fail_on=self.fail_on))
    def immediate_transaction(self): return self.transaction()


def test_fake_core_actions_and_chat_isolation():
    """FAKE contract test (no real PostgreSQL)."""
    rt=FakeRuntime(); actions=ActionsPostgresRepository(rt); chat=ChatPostgresRepository(rt)
    actions.create({"id":"a1","agent_id":"ag1","agent_name":"Agent","kind":"k","risk":"low","target":"t","reason":"r","requested_by":"u1","status":"pending_approval","requires_target_confirmation":False,"created_at":"2026-01-01T00:00:00+00:00","expires_at":"2099-01-01T00:00:00+00:00"})
    assert actions.get("a1")["agent_id"] == "ag1"
    assert actions.decide("a1","approved","2026-01-01T00:01:00+00:00","admin","ok") is True
    assert actions.get("a1")["status"] == "approved"

    chat.append_many([
        {"id":"m1","user_id":"u1","role":"user","text":"hello","created_at":"2026-01-01T00:00:00+00:00"},
        {"id":"m2","user_id":"u2","role":"user","text":"secret","created_at":"2026-01-01T00:00:01+00:00"},
    ])
    assert [m["id"] for m in chat.recent("u1", 10)] == ["m1"]
    assert chat.count("u1") == 1
    assert chat.delete("m2", "u1") is False
    assert chat.clear("u1") == 1
    assert chat.count("u2") == 1
    assert not any("?" in s for s in rt.db.calls)


def test_fake_voice_provider_load_update_and_rollback():
    rt=FakeRuntime(); voice=VoiceProvidersPostgresRepository(rt)
    v = voice.load("elevenlabs")
    assert v["slug"] == "elevenlabs"
    assert voice.update("elevenlabs", {"status":"ok","voices":["a"]}) is True
    assert voice.load("elevenlabs")["status"] == "ok"
    rt.fail_on = "UPDATE voice_providers SET"
    before = dict(rt.db.voice["elevenlabs"])
    with pytest.raises(RuntimeError):
        voice.update("elevenlabs", {"status":"bad"})
    assert rt.db.voice["elevenlabs"] == before


def test_fake_assistant_pending_user_isolation():
    rt=FakeRuntime(); repo=AssistantPendingPostgresRepository(rt)
    now = datetime.now(timezone.utc)
    repo.create_many([
        {"id":"p1","user_id":"u1","summary":"s","level":"low","ops":[],"status":"pending","source":"t","result":"","created_at":"2026-01-01T00:00:00+00:00","expires_at":"2099-01-01T00:00:00+00:00"},
        {"id":"p2","user_id":"u2","summary":"s2","level":"low","ops":[],"status":"pending","source":"t","result":"","created_at":"2026-01-01T00:00:00+00:00","expires_at":"2099-01-01T00:00:00+00:00"},
    ])
    assert repo.get("p2", "u1") is None
    assert [r["id"] for r in repo.list("u1", now)] == ["p1"]


@pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="Real PostgreSQL not available (DATABASE_URL not set)")
def test_real_postgres_core_smoke():
    """REAL DB smoke test. Runs only when DATABASE_URL is explicitly provided."""
    import sys, pathlib
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    from _pg_real_test_guard import require_isolated_pg_test_target
    require_isolated_pg_test_target()
    from lib.postgres_runtime import PostgresRuntime
    from lib.postgres_migrations import apply_migrations
    runtime = PostgresRuntime(); apply_migrations(runtime)
    StatusChecksPostgresRepository(runtime).list(1)
    runtime.close()
