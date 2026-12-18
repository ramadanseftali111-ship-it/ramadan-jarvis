import inspect
import os
from datetime import datetime, timezone

import pytest

from lib.audit_postgres import AuditPostgresRepository
from lib.audit_sqlite import AuditSQLiteRepository


def test_public_method_signatures_match():
    s = {n for n, f in inspect.getmembers(AuditSQLiteRepository, predicate=inspect.isfunction) if not n.startswith("_")}
    p = {n for n, f in inspect.getmembers(AuditPostgresRepository, predicate=inspect.isfunction) if not n.startswith("_")}
    assert s == p
    for name in s:
        ss = inspect.signature(getattr(AuditSQLiteRepository, name))
        ps = inspect.signature(getattr(AuditPostgresRepository, name))
        assert list(ss.parameters.keys()) == list(ps.parameters.keys())
        assert [p.default for p in ss.parameters.values()] == [p.default for p in ps.parameters.values()]
        # return annotations may differ in representation due to annotation styles; names/defaults are the contract


class FakeCursor:
    def __init__(self, db, fail_on=None):
        self.db=db; self.fail_on=fail_on; self.rowcount=0; self._rows=[]
    def execute(self, sql, params=None):
        s=sql.strip(); self.db.calls.append((s, params))
        if self.fail_on and self.fail_on in s: raise RuntimeError("forced failure")
        if s.startswith("INSERT INTO audit_events("):
            keys=["id","timestamp","actor","event","entity_type","entity_id","summary","details"]
            self.db.events.append(dict(zip(keys, params))); self.rowcount=1
        elif s.startswith("SELECT id,timestamp,actor,event,entity_type,entity_id,summary,details FROM audit_events"):
            # very small filter evaluator
            where = ""
            rest = s[len("SELECT id,timestamp,actor,event,entity_type,entity_id,summary,details FROM audit_events"):]
            limit = params[-1]
            cond_params = list(params[:-1])
            rows = list(self.db.events)
            if " WHERE " in rest:
                where = rest.split(" ORDER BY ")[0].strip()[len("WHERE "):]
                idx=0
                for part in where.split(" AND "):
                    if part == "entity_type=%s":
                        rows=[r for r in rows if r["entity_type"]==cond_params[idx]]; idx+=1
                    elif part == "entity_id=%s":
                        rows=[r for r in rows if r["entity_id"]==cond_params[idx]]; idx+=1
                    elif part.startswith("event IN ("):
                        n=part.count("%s"); vals=cond_params[idx:idx+n]; idx+=n
                        rows=[r for r in rows if r["event"] in vals]
                    else:
                        raise NotImplementedError(part)
            rows.sort(key=lambda r: r["timestamp"], reverse=True)
            self._rows=[dict(r) for r in rows[:limit]]
        elif s.startswith("SELECT count(*) AS count FROM audit_events"):
            rest = s[len("SELECT count(*) AS count FROM audit_events"):]
            rows=list(self.db.events); idx=0; cond_params=list(params)
            if " WHERE " in rest:
                where = rest.strip()[len("WHERE "):]
                for part in where.split(" AND "):
                    if part.startswith("event IN ("):
                        n=part.count("%s"); vals=cond_params[idx:idx+n]; idx+=n
                        rows=[r for r in rows if r["event"] in vals]
                    elif part == "timestamp>=%s":
                        rows=[r for r in rows if r["timestamp"] >= cond_params[idx]]; idx+=1
                    else:
                        raise NotImplementedError(part)
            self._rows=[{"count": len(rows)}]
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
            def __enter__(self_): self_.snap=list(db.events); return self_
            def __exit__(self_, exc_type, exc, tb):
                if exc_type: db.events=self_.snap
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
    def __init__(self): self.events=[]; self.calls=[]
class FakeRuntime:
    def __init__(self, db=None, fail_on=None): self.db=db or FakeDB(); self.fail_on=fail_on
    def connect(self): return _Ctx(FakeConn(self.db, fail_on=self.fail_on))
    def transaction(self): return _TxCtx(FakeConn(self.db, fail_on=self.fail_on))
    def immediate_transaction(self): return self.transaction()


def test_fake_audit_append_list_filter_order_and_count():
    """FAKE contract test (no real PostgreSQL)."""
    rt = FakeRuntime(); repo = AuditPostgresRepository(rt)
    repo.append({"id":"1","timestamp":"2026-01-01T00:00:00+00:00","actor":"u1","event":"login","entity_type":"user","entity_id":"u1","summary":"s","details":{"a":1}})
    repo.append({"id":"2","timestamp":"2026-01-02T00:00:00+00:00","actor":"u2","event":"task.create","entity_type":"task","entity_id":"t1","summary":"s2","details":{"b":2}})
    repo.append({"id":"3","timestamp":"2026-01-03T00:00:00+00:00","actor":"u1","event":"login","entity_type":"user","entity_id":"u1","summary":"s3","details":{}})

    rows = repo.list_events(10)
    assert [r["id"] for r in rows] == ["3","2","1"]  # desc timestamp
    assert rows[0]["details"] == {}

    only_login = repo.list_events(10, events=["login"])
    assert [r["id"] for r in only_login] == ["3","1"]
    entity = repo.list_events(10, entity_type="task", entity_id="t1")
    assert [r["id"] for r in entity] == ["2"]
    assert repo.list_events(10, events=[]) == []

    assert repo.count_events() == 3
    assert repo.count_events(events=("login",)) == 2
    assert repo.count_events(since=datetime(2026,1,2,tzinfo=timezone.utc)) == 2

    sqls=[s for s,_ in rt.db.calls]
    assert any("%s" in s for s in sqls) and not any("?" in s for s in sqls)


def test_fake_audit_append_only_and_rollback():
    rt = FakeRuntime(); repo = AuditPostgresRepository(rt)
    repo.append({"id":"1","timestamp":"2026-01-01T00:00:00+00:00","actor":"u1","event":"login","entity_type":"user","entity_id":"u1","summary":"s","details":{}})
    rt.fail_on = "INSERT INTO audit_events"
    with pytest.raises(RuntimeError):
        repo.append({"id":"2","timestamp":"2026-01-02T00:00:00+00:00","actor":"u1","event":"login","entity_type":"user","entity_id":"u1","summary":"s","details":{}})
    assert [e["id"] for e in rt.db.events] == ["1"]
    # append-only: no update/delete methods
    assert not any(hasattr(repo, n) for n in ("update", "delete", "remove", "clear"))


@pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="Real PostgreSQL not available (DATABASE_URL not set)")
def test_real_postgres_audit_smoke():
    """REAL DB smoke test. Runs only when DATABASE_URL is explicitly provided."""
    import sys, pathlib
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    from _pg_real_test_guard import require_isolated_pg_test_target
    require_isolated_pg_test_target()
    from lib.postgres_runtime import PostgresRuntime
    from lib.postgres_migrations import apply_migrations
    runtime = PostgresRuntime(); apply_migrations(runtime)
    repo = AuditPostgresRepository(runtime)
    repo.append({"id":f"a-{int(datetime.now(timezone.utc).timestamp())}","timestamp":datetime.now(timezone.utc).isoformat(),"actor":"u","event":"test","entity_type":"t","entity_id":"1","summary":"s","details":{"ok":True}})
    runtime.close()
