import inspect
import os
from datetime import datetime, timezone

import pytest

from lib.tasks_postgres import TasksPostgresRepository
from lib.tasks_sqlite import TasksSQLiteRepository


def test_public_method_signatures_match():
    sqlite_methods = {n for n, f in inspect.getmembers(TasksSQLiteRepository, predicate=inspect.isfunction) if not n.startswith("_")}
    pg_methods = {n for n, f in inspect.getmembers(TasksPostgresRepository, predicate=inspect.isfunction) if not n.startswith("_")}
    assert sqlite_methods == pg_methods
    for name in sqlite_methods:
        assert inspect.signature(getattr(TasksSQLiteRepository, name)) == inspect.signature(getattr(TasksPostgresRepository, name))


class FakeCursor:
    def __init__(self, db, fail_on=None):
        self.db = db
        self.fail_on = fail_on
        self.rowcount = 0
        self._rows = []

    def execute(self, sql, params=None):
        self.db.calls.append((sql.strip(), params))
        if self.fail_on and self.fail_on in sql:
            raise RuntimeError("forced failure")
        s = sql.strip()
        if s.startswith("INSERT INTO tasks("):
            keys = ["id","user_id","title","description","priority","due_date","status","created_at","updated_at"]
            rec = dict(zip(keys, params))
            self.db.tasks[rec["id"]] = rec
            self.rowcount = 1
        elif s.startswith("SELECT * FROM tasks WHERE id=%s AND user_id=%s"):
            tid, uid = params
            t = self.db.tasks.get(tid)
            self._rows = [dict(t)] if t and t["user_id"] == uid else []
        elif s.startswith("SELECT * FROM tasks WHERE user_id=%s AND status=%s ORDER BY created_at DESC LIMIT %s"):
            uid, status, limit = params
            rows = [dict(t) for t in self.db.tasks.values() if t["user_id"] == uid and t["status"] == status]
            rows.sort(key=lambda r: r["created_at"], reverse=True)
            self._rows = rows[:limit]
        elif s.startswith("SELECT * FROM tasks WHERE user_id=%s ORDER BY created_at DESC LIMIT %s"):
            uid, limit = params
            rows = [dict(t) for t in self.db.tasks.values() if t["user_id"] == uid]
            rows.sort(key=lambda r: r["created_at"], reverse=True)
            self._rows = rows[:limit]
        elif s.startswith("SELECT * FROM tasks WHERE user_id IS NULL ORDER BY created_at DESC LIMIT %s"):
            (limit,) = params
            rows = [dict(t) for t in self.db.tasks.values() if t["user_id"] is None]
            rows.sort(key=lambda r: r["created_at"], reverse=True)
            self._rows = rows[:limit]
        elif s.startswith("SELECT * FROM tasks WHERE user_id=%s ORDER BY created_at DESC"):
            (uid,) = params
            rows = [dict(t) for t in self.db.tasks.values() if t["user_id"] == uid]
            rows.sort(key=lambda r: r["created_at"], reverse=True)
            self._rows = rows
        elif s.startswith("UPDATE tasks SET "):
            # parse simplified: only supports known fields
            set_part = s.split(" SET ",1)[1].split(" WHERE ")[0]
            fields = [p.split("=")[0] for p in set_part.split(",")]
            n = len(fields)
            values = list(params[:n])
            tid, uid = params[n], params[n+1]
            t = self.db.tasks.get(tid)
            if t and t["user_id"] == uid:
                for f,v in zip(fields, values):
                    t[f] = v
                self.rowcount = 1
            else:
                self.rowcount = 0
        elif s.startswith("DELETE FROM tasks WHERE id=%s AND user_id=%s"):
            tid, uid = params
            t = self.db.tasks.get(tid)
            if t and t["user_id"] == uid:
                del self.db.tasks[tid]
                self.rowcount = 1
            else:
                self.rowcount = 0
        elif s.startswith("SELECT count(*) AS count FROM tasks"):
            # evaluate simple conditions
            where = s[len("SELECT count(*) AS count FROM tasks"):].strip()
            rows = list(self.db.tasks.values())
            # very small evaluator for our expected patterns
            def match(r):
                idx = 0
                ok = True
                if where.startswith("WHERE "):
                    cond = where[len("WHERE "):]
                    parts = cond.split(" AND ")
                    for p in parts:
                        if p == "user_id=%s":
                            ok = ok and r["user_id"] == params[idx]; idx += 1
                        elif p == "status=%s":
                            ok = ok and r["status"] == params[idx]; idx += 1
                        elif p.startswith("status IN ("):
                            n = p.count("%s")
                            vals = params[idx:idx+n]; idx += n
                            ok = ok and r["status"] in vals
                        elif p.startswith("(status IS NULL OR status NOT IN ("):
                            n = p.count("%s")
                            vals = params[idx:idx+n]; idx += n
                            ok = ok and (r["status"] is None or r["status"] not in vals)
                        elif p == "due_date<%s":
                            ok = ok and r["due_date"] is not None and r["due_date"] < params[idx]; idx += 1
                        else:
                            raise NotImplementedError(p)
                return ok
            self._rows = [{"count": sum(1 for r in rows if match(r))}]
        else:
            raise NotImplementedError(f"Unhandled SQL: {s}")

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return list(self._rows)

    def __enter__(self): return self
    def __exit__(self, exc_type, exc, tb): return False


class FakeConn:
    def __init__(self, db, fail_on=None): self.db = db; self.fail_on = fail_on
    def cursor(self): return FakeCursor(self.db, fail_on=self.fail_on)
    def transaction(self):
        db = self.db
        class Tx:
            def __enter__(self_):
                self_.snap = {k:dict(v) for k,v in db.tasks.items()}
                return self_
            def __exit__(self_, exc_type, exc, tb):
                if exc_type:
                    db.tasks = self_.snap
                return False
        return Tx()
    def close(self): return None

class _Ctx:
    def __init__(self, conn): self.conn = conn
    def __enter__(self): return self.conn
    def __exit__(self, *a): return False

class _TxCtx:
    def __init__(self, conn): self.conn = conn; self.tx = conn.transaction()
    def __enter__(self): self.tx.__enter__(); return self.conn
    def __exit__(self, exc_type, exc, tb): return self.tx.__exit__(exc_type, exc, tb)

class FakeDB:
    def __init__(self): self.tasks = {}; self.calls = []

class FakeRuntime:
    def __init__(self, db=None, fail_on=None): self.db = db or FakeDB(); self.fail_on = fail_on
    def connect(self): return _Ctx(FakeConn(self.db, fail_on=self.fail_on))
    def transaction(self): return _TxCtx(FakeConn(self.db, fail_on=self.fail_on))
    def immediate_transaction(self): return self.transaction()


def _task(i, uid, **kw):
    base = {"id": i, "user_id": uid, "title": f"Task {i}", "description": "desc", "priority": "normal", "due_date": None, "status": "open", "created_at": "2026-01-01T00:00:00+00:00", "updated_at": "2026-01-01T00:00:00+00:00"}
    base.update(kw)
    return base


def test_fake_contract_crud_isolation_and_filters():
    """FAKE contract test (no real PostgreSQL)."""
    runtime = FakeRuntime()
    repo = TasksPostgresRepository(runtime)
    repo.create(_task("t1", "u1", title="Alpha", status="open", created_at="2026-01-01T00:00:00+00:00"))
    repo.create(_task("t2", "u1", title="Beta", status="done", created_at="2026-01-02T00:00:00+00:00"))
    repo.create(_task("t3", "u2", title="Other", status="open", created_at="2026-01-03T00:00:00+00:00"))

    assert repo.get("t1", "u1")["title"] == "Alpha"
    assert repo.get("t3", "u1") is None  # isolation

    listed = repo.list("u1")
    assert [t["id"] for t in listed] == ["t2", "t1"]  # desc created_at
    assert [t["id"] for t in repo.list("u1", status="open")] == ["t1"]

    assert repo.update("t1", "u1", {"status": "done", "updated_at": "2026-01-04T00:00:00+00:00"}) is True
    assert repo.get("t1", "u1")["status"] == "done"
    assert repo.update("t3", "u1", {"status": "done"}) is False  # wrong user

    assert repo.delete("t2", "u1") is True
    assert repo.get("t2", "u1") is None
    assert repo.delete("t3", "u1") is False


def test_fake_contract_system_count_search_and_placeholders():
    runtime = FakeRuntime()
    repo = TasksPostgresRepository(runtime)
    repo.create(_task("s1", None, title="System job", status="open"))
    repo.create(_task("u1t1", "u1", title="Find me", description="hello", status="open", due_date="2026-01-10"))
    repo.create(_task("u1t2", "u1", title="Nope", description="zzz", status="done", due_date="2026-01-01"))

    assert [t["id"] for t in repo.list_system()] == ["s1"]
    assert repo.count("u1") == 2
    assert repo.count("u1", statuses=("open",)) == 1
    assert repo.count("u1", exclude=("done",)) == 1
    assert repo.count("u1", due_before="2026-01-05") == 1
    assert [t["id"] for t in repo.search("find", "u1")] == ["u1t1"]

    sqls = [s for s, _ in runtime.db.calls]
    assert any("%s" in s for s in sqls)
    assert not any("?" in s for s in sqls)


def test_fake_contract_update_validation_and_rollback():
    runtime = FakeRuntime()
    repo = TasksPostgresRepository(runtime)
    repo.create(_task("t1", "u1", status="open"))
    with pytest.raises(ValueError):
        repo.update("t1", "u1", {"user_id": "u2"})
    runtime.fail_on = "UPDATE tasks SET"
    with pytest.raises(RuntimeError):
        repo.update("t1", "u1", {"status": "done"})
    # rollback restored
    assert repo.get("t1", "u1")["status"] == "open"


@pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="Real PostgreSQL not available (DATABASE_URL not set)")
def test_real_postgres_tasks_contract_smoke():
    """REAL DB smoke test. Runs only when DATABASE_URL is explicitly provided."""
    import sys, pathlib
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    from _pg_real_test_guard import require_isolated_pg_test_target
    require_isolated_pg_test_target()
    from lib.postgres_runtime import PostgresRuntime
    from lib.postgres_migrations import apply_migrations

    runtime = PostgresRuntime()
    apply_migrations(runtime)
    repo = TasksPostgresRepository(runtime)
    uid = "pg-user"
    tid = f"task-{int(datetime.now(timezone.utc).timestamp())}"
    repo.create({"id": tid, "user_id": uid, "title": "t", "description": "d", "priority": "normal", "due_date": None, "status": "open", "created_at": "2026-01-01T00:00:00+00:00", "updated_at": "2026-01-01T00:00:00+00:00"})
    assert repo.get(tid, uid)["id"] == tid
    assert repo.get(tid, "other") is None
    repo.delete(tid, uid)
    runtime.close()
