import inspect
import os
from datetime import datetime, timezone

import pytest

from lib.data_postgres import AIProvidersPostgresRepository, AutomationPostgresRepository, MemoryPostgresRepository
from lib.data_sqlite import AIProvidersSQLiteRepository, AutomationSQLiteRepository, MemorySQLiteRepository


PAIRS = [
    (AutomationSQLiteRepository, AutomationPostgresRepository),
    (MemorySQLiteRepository, MemoryPostgresRepository),
    (AIProvidersSQLiteRepository, AIProvidersPostgresRepository),
]


def test_public_method_signatures_match_all_data_repos():
    for s_cls, p_cls in PAIRS:
        s = {n for n, f in inspect.getmembers(s_cls, predicate=inspect.isfunction) if not n.startswith("_")}
        p = {n for n, f in inspect.getmembers(p_cls, predicate=inspect.isfunction) if not n.startswith("_")}
        assert s == p
        for name in s:
            ss = inspect.signature(getattr(s_cls, name))
            ps = inspect.signature(getattr(p_cls, name))
            assert list(ss.parameters.keys()) == list(ps.parameters.keys())
            assert [x.default for x in ss.parameters.values()] == [x.default for x in ps.parameters.values()]


class FakeCursor:
    def __init__(self, db, fail_on=None):
        self.db=db; self.fail_on=fail_on; self.rowcount=0; self._rows=[]
    def execute(self, sql, params=None):
        s=sql.strip(); p=params or (); self.db.calls.append(s)
        if self.fail_on and self.fail_on in s: raise RuntimeError("forced failure")
        if s.startswith("INSERT INTO memory_entries("):
            keys=["id","user_id","kind","content","tags","source","created_at","updated_at"]
            self.db.mem[p[0]]=dict(zip(keys,p)); self.rowcount=1
        elif s.startswith("SELECT * FROM memory_entries WHERE user_id=%s AND kind=%s ORDER BY created_at DESC LIMIT %s"):
            rows=[dict(v) for v in self.db.mem.values() if v["user_id"]==p[0] and v["kind"]==p[1]]
            rows.sort(key=lambda x:x["created_at"], reverse=True); self._rows=rows[:p[2]]
        elif s.startswith("SELECT * FROM memory_entries WHERE user_id=%s ORDER BY created_at DESC LIMIT %s"):
            rows=[dict(v) for v in self.db.mem.values() if v["user_id"]==p[0]]
            rows.sort(key=lambda x:x["created_at"], reverse=True); self._rows=rows[:p[1]]
        elif s.startswith("SELECT * FROM memory_entries WHERE id=%s AND user_id=%s"):
            r=self.db.mem.get(p[0]); self._rows=[dict(r)] if r and r["user_id"]==p[1] else []
        elif s.startswith("UPDATE memory_entries SET "):
            set_part=s.split(" SET ",1)[1].split(" WHERE ")[0]
            fields=[x.split("=")[0] for x in set_part.split(",")]
            values=list(p[:len(fields)]); entry_id,user_id=p[len(fields):len(fields)+2]
            r=self.db.mem.get(entry_id)
            if r and r["user_id"]==user_id:
                for f,v in zip(fields,values): r[f]=v
                self.rowcount=1
            else: self.rowcount=0
        elif s.startswith("DELETE FROM memory_entries WHERE id=%s AND user_id=%s"):
            r=self.db.mem.get(p[0]); self.rowcount=1 if (r and r["user_id"]==p[1] and self.db.mem.pop(p[0], None) is not None) else 0
        elif s.startswith("SELECT * FROM memory_entries WHERE user_id=%s ORDER BY created_at DESC"):
            rows=[dict(v) for v in self.db.mem.values() if v["user_id"]==p[0]]
            rows.sort(key=lambda x:x["created_at"], reverse=True); self._rows=rows
        elif s.startswith("INSERT INTO ai_providers("):
            keys=["id","slug","name","kind","endpoint_url","model","models","has_key","key_mask","api_key_enc","enabled","builtin","status","last_tested_at","last_latency_ms","last_error","created_at","updated_at"]
            self.db.providers[p[0]]=dict(zip(keys,p)); self.rowcount=1
        elif s.startswith("SELECT id FROM ai_providers WHERE slug=%s"):
            row=next((v for v in self.db.providers.values() if v["slug"]==p[0]), None)
            self._rows=[{"id":row["id"]}] if row else []
        elif s.startswith("SELECT * FROM ai_providers WHERE slug=%s"):
            row=next((v for v in self.db.providers.values() if v["slug"]==p[0]), None)
            self._rows=[dict(row)] if row else []
        elif s.startswith("SELECT * FROM ai_providers WHERE id=%s"):
            row=self.db.providers.get(p[0]); self._rows=[dict(row)] if row else []
        elif s.startswith("UPDATE ai_providers SET "):
            set_part=s.split(" SET ",1)[1].split(" WHERE ")[0]
            fields=[x.split("=")[0] for x in set_part.split(",")]
            values=list(p[:len(fields)]); pid=p[-1]; row=self.db.providers.get(pid)
            if row:
                for f,v in zip(fields,values): row[f]=v
                self.rowcount=1
            else: self.rowcount=0
        elif s.startswith("SELECT * FROM ai_providers ORDER BY created_at DESC"):
            rows=sorted(self.db.providers.values(), key=lambda x:x["created_at"], reverse=True); self._rows=[dict(r) for r in rows]
        else:
            raise NotImplementedError(s)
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
            def __enter__(self_): self_.snap=({k:dict(v) for k,v in db.mem.items()}, {k:dict(v) for k,v in db.providers.items()}); return self_
            def __exit__(self_, exc_type, exc, tb):
                if exc_type:
                    db.mem, db.providers = ({k:dict(v) for k,v in self_.snap[0].items()}, {k:dict(v) for k,v in self_.snap[1].items()})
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
    def __init__(self): self.mem={}; self.providers={}; self.calls=[]
class FakeRuntime:
    def __init__(self, db=None, fail_on=None): self.db=db or FakeDB(); self.fail_on=fail_on
    def connect(self): return _Ctx(FakeConn(self.db, fail_on=self.fail_on))
    def transaction(self): return _TxCtx(FakeConn(self.db, fail_on=self.fail_on))
    def immediate_transaction(self): return self.transaction()


def test_fake_memory_isolation_crud_and_rollback():
    """FAKE contract test (no real PostgreSQL)."""
    rt=FakeRuntime(); repo=MemoryPostgresRepository(rt)
    now=datetime.now(timezone.utc)
    repo.create({"id":"m1","user_id":"u1","kind":"note","content":"hello","tags":["a"],"source":"manual","created_at":now,"updated_at":now})
    repo.create({"id":"m2","user_id":"u2","kind":"note","content":"secret","tags":[],"source":"manual","created_at":now,"updated_at":now})
    assert repo.get("m1","u1")["content"] == "hello"
    assert repo.get("m2","u1") is None
    assert [r["id"] for r in repo.list("u1")] == ["m1"]
    assert repo.update("m1","u1",{"content":"updated","tags":["b"]}, now) is True
    assert repo.get("m1","u1")["tags"] == ["b"]
    assert repo.delete("m2","u1") is False
    rt.fail_on = "UPDATE memory_entries SET"
    with pytest.raises(RuntimeError):
        repo.update("m1","u1",{"content":"boom"}, now)
    assert repo.get("m1","u1")["content"] == "updated"
    assert not any("?" in s for s in rt.db.calls)


def test_fake_provider_upsert_and_update_contract():
    rt=FakeRuntime(); repo=AIProvidersPostgresRepository(rt)
    now=datetime.now(timezone.utc)
    p={"id":"p1","slug":"openai","name":"OpenAI","kind":"cloud","endpoint_url":"https://x","model":"gpt","models":["gpt"],"api_key_enc":None,"key_mask":"","enabled":True,"builtin":True,"status":"untested","last_tested_at":None,"last_latency_ms":None,"last_error":"","created_at":now,"updated_at":now}
    assert repo.upsert_seed(p) is True
    assert repo.upsert_seed(p) is False
    got = repo.get_slug("openai")
    assert got["models"] == ["gpt"]
    assert repo.add_models("openai", ["gpt","gpt-4"]) is True
    assert repo.get_slug("openai")["models"] == ["gpt","gpt-4"]


@pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="Real PostgreSQL not available (DATABASE_URL not set)")
def test_real_postgres_data_smoke():
    """REAL DB smoke test. Runs only when DATABASE_URL is explicitly provided."""
    import sys, pathlib
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    from _pg_real_test_guard import require_isolated_pg_test_target
    require_isolated_pg_test_target()
    from lib.postgres_runtime import PostgresRuntime
    from lib.postgres_migrations import apply_migrations
    runtime = PostgresRuntime(); apply_migrations(runtime)
    MemoryPostgresRepository(runtime).count_all()
    runtime.close()
