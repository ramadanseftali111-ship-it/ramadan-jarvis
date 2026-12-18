import inspect
import os
from datetime import datetime, timezone

import pytest

from lib.agents_postgres import AgentsPostgresRepository, PluginsPostgresRepository
from lib.agents_sqlite import AgentsSQLiteRepository, PluginsSQLiteRepository


def test_public_method_signatures_match():
    for s_cls, p_cls in [(AgentsSQLiteRepository, AgentsPostgresRepository), (PluginsSQLiteRepository, PluginsPostgresRepository)]:
        s = {n for n, f in inspect.getmembers(s_cls, predicate=inspect.isfunction) if not n.startswith("_")}
        p = {n for n, f in inspect.getmembers(p_cls, predicate=inspect.isfunction) if not n.startswith("_")}
        assert s == p
        for name in s:
            assert inspect.signature(getattr(s_cls, name)) == inspect.signature(getattr(p_cls, name))


class FakeCursor:
    def __init__(self, db, fail_on=None):
        self.db=db; self.fail_on=fail_on; self.rowcount=0; self._rows=[]
    def execute(self, sql, params=None):
        s=sql.strip(); self.db.calls.append((s, params))
        if self.fail_on and self.fail_on in s: raise RuntimeError("forced failure")
        if s.startswith("INSERT INTO agent_enrollments("):
            keys=["id","label","code_hash","used","used_at","agent_id","created_by","created_at","expires_at"]
            self.db.enrollments[params[0]] = dict(zip(keys, params)); self.rowcount=1
        elif s.startswith("SELECT id,label,code_hash,used,used_at,agent_id,created_by,created_at,expires_at FROM agent_enrollments WHERE code_hash=%s AND used=0 AND expires_at>%s"):
            code_hash, now = params
            row = next((v for v in self.db.enrollments.values() if v["code_hash"]==code_hash and v["used"]==0 and v["expires_at"]>now), None)
            self._rows=[dict(row)] if row else []
        elif s.startswith("UPDATE agent_enrollments SET used=1,used_at=%s WHERE id=%s"):
            now,eid=params; self.db.enrollments[eid]["used"]=1; self.db.enrollments[eid]["used_at"]=now; self.rowcount=1
        elif s.startswith("UPDATE agent_enrollments SET agent_id=%s WHERE id=%s"):
            aid,eid=params; self.db.enrollments[eid]["agent_id"]=aid; self.rowcount=1
        elif s.startswith("INSERT INTO agents("):
            keys=["id","name","hostname","os_version","agent_version","registered_at","last_heartbeat_at","heartbeat_count","control_enabled","revoked","revoked_at","token_hash","enrollment_id","hub_last_poll_at","expires_at"]
            self.db.agents[params[0]] = dict(zip(keys, params)); self.rowcount=1
        elif s.startswith("SELECT * FROM agents WHERE id=%s"):
            a=self.db.agents.get(params[0]); self._rows=[dict(a)] if a else []
        elif s.startswith("SELECT * FROM agents ORDER BY registered_at DESC LIMIT %s"):
            rows=sorted(self.db.agents.values(), key=lambda x:x["registered_at"], reverse=True)[:params[0]]; self._rows=[dict(r) for r in rows]
        elif s.startswith("UPDATE agents SET last_heartbeat_at=%s,heartbeat_count=heartbeat_count+1,agent_version=%s WHERE id=%s"):
            at, ver, aid = params; a=self.db.agents.get(aid)
            if not a: self.rowcount=0
            else: a["last_heartbeat_at"]=at; a["heartbeat_count"]=int(a["heartbeat_count"])+1; a["agent_version"]=ver; self.rowcount=1
        elif s.startswith("UPDATE agents SET last_heartbeat_at=%s,heartbeat_count=heartbeat_count+1 WHERE id=%s"):
            at, aid = params; a=self.db.agents.get(aid)
            if not a: self.rowcount=0
            else: a["last_heartbeat_at"]=at; a["heartbeat_count"]=int(a["heartbeat_count"])+1; self.rowcount=1
        elif s.startswith("UPDATE agents SET revoked=1,revoked_at=%s,token_hash='' WHERE id=%s"):
            at, aid = params; a=self.db.agents.get(aid)
            if not a: self.rowcount=0
            else: a["revoked"]=1; a["revoked_at"]=at; a["token_hash"]=""; self.rowcount=1
        elif s.startswith("UPDATE agents SET token_hash=%s, expires_at=%s WHERE id=%s AND token_hash=%s"):
            new_hash, exp, aid, old_hash = params; a=self.db.agents.get(aid)
            if a and a["token_hash"]==old_hash: a["token_hash"]=new_hash; a["expires_at"]=exp; self.rowcount=1
            else: self.rowcount=0
        elif s.startswith("UPDATE agents SET token_hash=%s, expires_at=%s WHERE id=%s"):
            th, exp, aid = params; a=self.db.agents.get(aid)
            if not a: self.rowcount=0
            else: a["token_hash"]=th; a["expires_at"]=exp; self.rowcount=1
        elif s.startswith("SELECT count(*) AS count FROM agents WHERE last_heartbeat_at>=%s"):
            cutoff=params[0]; self._rows=[{"count": sum(1 for a in self.db.agents.values() if (a.get("last_heartbeat_at") or "") >= cutoff)}]
        elif s.startswith("SELECT * FROM agents WHERE last_heartbeat_at>=%s AND COALESCE(revoked,0)<>1 LIMIT %s"):
            cutoff, limit=params; rows=[dict(a) for a in self.db.agents.values() if (a.get("last_heartbeat_at") or "")>=cutoff and int(a.get("revoked") or 0)!=1][:limit]; self._rows=rows
        elif s.startswith("SELECT count(*) AS count FROM agents"):
            self._rows=[{"count": len(self.db.agents)}]
        # plugins
        elif s.startswith("INSERT INTO plugins("):
            keys=["id","slug","name","version","description","category","capabilities","enabled","connection_status","created_at","updated_at"]
            self.db.plugins[params[0]]=dict(zip(keys,params)); self.rowcount=1
        elif s.startswith("SELECT * FROM plugins WHERE id=%s"):
            p=self.db.plugins.get(params[0]); self._rows=[dict(p)] if p else []
        elif s.startswith("SELECT * FROM plugins WHERE slug=%s"):
            p=next((v for v in self.db.plugins.values() if v["slug"]==params[0]), None); self._rows=[dict(p)] if p else []
        elif s.startswith("SELECT * FROM plugins ORDER BY created_at DESC LIMIT %s"):
            rows=sorted(self.db.plugins.values(), key=lambda x:x["created_at"], reverse=True)[:params[0]]; self._rows=[dict(r) for r in rows]
        elif s.startswith("UPDATE plugins SET enabled=%s,updated_at=%s WHERE id=%s"):
            enabled, updated_at, pid=params; p=self.db.plugins.get(pid)
            if not p: self.rowcount=0
            else: p["enabled"]=enabled; p["updated_at"]=updated_at; self.rowcount=1
        elif s.startswith("UPDATE plugins SET capabilities=%s,updated_at=%s WHERE id=%s"):
            caps, updated_at, pid=params; p=self.db.plugins.get(pid)
            if not p: self.rowcount=0
            else: p["capabilities"]=caps; p["updated_at"]=updated_at; self.rowcount=1
        elif s.startswith("DELETE FROM plugins WHERE id=%s"):
            self.rowcount = 1 if self.db.plugins.pop(params[0], None) else 0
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
            def __enter__(self_):
                self_.snap = ({k:dict(v) for k,v in db.agents.items()}, {k:dict(v) for k,v in db.enrollments.items()}, {k:dict(v) for k,v in db.plugins.items()})
                return self_
            def __exit__(self_, exc_type, exc, tb):
                if exc_type:
                    a,e,p = self_.snap; db.agents,db.enrollments,db.plugins = a,e,p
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
    def __init__(self): self.agents={}; self.enrollments={}; self.plugins={}; self.calls=[]
class FakeRuntime:
    def __init__(self, db=None, fail_on=None): self.db=db or FakeDB(); self.fail_on=fail_on
    def connect(self): return _Ctx(FakeConn(self.db, fail_on=self.fail_on))
    def transaction(self): return _TxCtx(FakeConn(self.db, fail_on=self.fail_on))
    def immediate_transaction(self): return self.transaction()


def test_fake_agent_crud_heartbeat_revoke_rotate_and_isolation():
    """FAKE contract test (no real PostgreSQL)."""
    rt = FakeRuntime(); repo = AgentsPostgresRepository(rt)
    now="2026-01-01T00:00:00+00:00"
    repo.create_enrollment({"id":"e1","label":"l","code_hash":"h1","created_by":"admin","created_at":now,"expires_at":"2099-01-01T00:00:00+00:00"})
    claimed = repo.claim_enrollment("h1", now)
    assert claimed and claimed["id"] == "e1"
    assert repo.claim_enrollment("h1", now) is None  # cannot reuse
    repo.create_agent({"id":"a1","name":"A","hostname":"h","os_version":"w","agent_version":"1","registered_at":now,"last_heartbeat_at":now,"heartbeat_count":0,"control_enabled":True,"revoked":False,"revoked_at":None,"token_hash":"tok1","enrollment_id":"e1","expires_at":"2099-01-01T00:00:00+00:00"})
    repo.bind_agent("e1", "a1")
    assert rt.db.enrollments["e1"]["agent_id"] == "a1"
    assert repo.get_agent("a1")["control_enabled"] is True
    assert repo.heartbeat("a1", "2026-01-01T00:01:00+00:00", "2") is True
    assert repo.get_agent("a1")["heartbeat_count"] == 1
    # isolation: wrong token cannot renew
    assert repo.renew_token("a1", "wrong", "new", "2099-01-01T00:00:00+00:00") is False
    assert repo.renew_token("a1", "tok1", "tok2", "2099-01-01T00:00:00+00:00") is True
    assert repo.get_agent("a1")["token_hash"] == "tok2"
    assert repo.revoke("a1", "2026-01-01T00:02:00+00:00") is True
    assert repo.get_agent("a1")["revoked"] is True
    assert repo.count() == 1


def test_fake_plugin_manifest_and_rollback():
    rt = FakeRuntime(); repo = PluginsPostgresRepository(rt)
    now="2026-01-01T00:00:00+00:00"
    repo.create({"id":"p1","slug":"s1","name":"P","version":"1","description":"d","category":"c","capabilities":[{"k":"v"}],"enabled":True,"connection_status":"ok","created_at":now,"updated_at":now})
    assert repo.get_by_slug("s1")["id"] == "p1"
    assert repo.get_by_id("p1")["capabilities"] == [{"k":"v"}]
    assert repo.set_enabled("p1", False, now) is True
    assert repo.get_by_id("p1")["enabled"] is False
    assert repo.set_capabilities("p1", [{"a":1}], now) is True
    assert repo.delete("p1") is True
    assert repo.get_by_id("p1") is None
    sqls=[s for s,_ in rt.db.calls]
    assert any("%s" in s for s in sqls) and not any("?" in s for s in sqls)


def test_fake_enrollment_claim_rollback():
    rt = FakeRuntime(); repo = AgentsPostgresRepository(rt)
    now="2026-01-01T00:00:00+00:00"
    repo.create_enrollment({"id":"e1","label":"l","code_hash":"h1","created_by":"admin","created_at":now,"expires_at":"2099-01-01T00:00:00+00:00"})
    rt.fail_on = "UPDATE agent_enrollments SET used=1"
    with pytest.raises(RuntimeError):
        repo.claim_enrollment("h1", now)
    assert rt.db.enrollments["e1"]["used"] == 0


@pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="Real PostgreSQL not available (DATABASE_URL not set)")
def test_real_postgres_agents_smoke():
    """REAL DB smoke test. Runs only when DATABASE_URL is explicitly provided."""
    import sys, pathlib
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    from _pg_real_test_guard import require_isolated_pg_test_target
    require_isolated_pg_test_target()
    from lib.postgres_runtime import PostgresRuntime
    from lib.postgres_migrations import apply_migrations
    runtime = PostgresRuntime(); apply_migrations(runtime)
    repo = AgentsPostgresRepository(runtime)
    # minimal smoke only
    runtime.close()
