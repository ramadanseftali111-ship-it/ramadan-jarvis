import inspect
import os
from pathlib import Path

import pytest

from lib.apk_postgres import APKPostgresRepository
from lib.apk_sqlite import APKSQLiteRepository


def test_public_method_signatures_match():
    s = {n for n, f in inspect.getmembers(APKSQLiteRepository, predicate=inspect.isfunction) if not n.startswith("_")}
    p = {n for n, f in inspect.getmembers(APKPostgresRepository, predicate=inspect.isfunction) if not n.startswith("_")}
    assert s == p
    for name in s:
        ss = inspect.signature(getattr(APKSQLiteRepository, name))
        ps = inspect.signature(getattr(APKPostgresRepository, name))
        assert list(ss.parameters.keys()) == list(ps.parameters.keys())
        assert [x.default for x in ss.parameters.values()] == [x.default for x in ps.parameters.values()]


class FakeCursor:
    def __init__(self, db, fail_on=None):
        self.db=db; self.fail_on=fail_on; self.rowcount=0; self._rows=[]
    def execute(self, sql, params=None):
        s=sql.strip(); p=params or (); self.db.calls.append(s)
        if self.fail_on and self.fail_on in s: raise RuntimeError("forced failure")
        if s.startswith("INSERT INTO apks("):
            keys=["id","filename","size","sha256","valid_apk","package_name","version_name","version_code","min_sdk","label","notes","device_status","uploaded_by","uploaded_at"]
            self.db.apks[p[0]]=dict(zip(keys,p)); self.rowcount=1
        elif s.startswith("SELECT * FROM apks WHERE id=%s"):
            r=self.db.apks.get(p[0]); self._rows=[dict(r)] if r else []
        elif s.startswith("SELECT * FROM apks WHERE sha256=%s"):
            r=next((v for v in self.db.apks.values() if v["sha256"]==p[0]), None); self._rows=[dict(r)] if r else []
        elif s.startswith("SELECT * FROM apks ORDER BY uploaded_at DESC LIMIT %s"):
            rows=sorted(self.db.apks.values(), key=lambda x:x["uploaded_at"], reverse=True)[:p[0]]; self._rows=[dict(r) for r in rows]
        elif s.startswith("UPDATE apks SET "):
            set_part=s.split(" SET ",1)[1].split(" WHERE ")[0]
            fields=[x.split("=")[0] for x in set_part.split(",")]
            values=list(p[:len(fields)]); apk_id=p[-1]; row=self.db.apks.get(apk_id)
            if row:
                for f,v in zip(fields,values): row[f]=v
                self.rowcount=1
            else: self.rowcount=0
        elif s.startswith("DELETE FROM apks WHERE id=%s"):
            self.rowcount = 1 if self.db.apks.pop(p[0], None) else 0
        elif s.startswith("SELECT count(*) AS count FROM apks"):
            self._rows=[{"count":len(self.db.apks)}]
        elif s.startswith("SELECT count(*) AS count FROM information_schema.tables"):
            self._rows=[{"count":37}]
        elif s.startswith("SELECT pg_database_size("):
            raise RuntimeError("no pg_database_size in fake")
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
            def __enter__(self_): self_.snap={k:dict(v) for k,v in db.apks.items()}; return self_
            def __exit__(self_, exc_type, exc, tb):
                if exc_type: db.apks=self_.snap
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
    def __init__(self): self.apks={}; self.calls=[]
class FakeRuntime:
    def __init__(self, db=None, fail_on=None): self.db=db or FakeDB(); self.fail_on=fail_on
    def connect(self): return _Ctx(FakeConn(self.db, fail_on=self.fail_on))
    def transaction(self): return _TxCtx(FakeConn(self.db, fail_on=self.fail_on))
    def immediate_transaction(self): return self.transaction()


def test_fake_apk_crud_stats_and_file_path(tmp_path, monkeypatch):
    """FAKE contract test (no real PostgreSQL)."""
    monkeypatch.setenv("JARVIS_APK_FILES_DIR", str(tmp_path / "apks"))
    rt=FakeRuntime(); repo=APKPostgresRepository(rt)
    apk={"id":"a1","filename":"app.apk","size":10,"sha256":"abc","valid_apk":True,"package_name":"p","version_name":"1","version_code":"1","min_sdk":"24","label":"L","notes":"n","device_status":"not_connected","uploaded_by":"u1","uploaded_at":"2026-01-01T00:00:00+00:00"}
    repo.create(apk)
    assert repo.get("a1")["filename"] == "app.apk"
    assert repo.get_by_sha256("abc")["id"] == "a1"
    assert [r["id"] for r in repo.list()] == ["a1"]
    assert repo.update("a1", {"label":"L2","valid_apk":False}) is True
    assert repo.get("a1")["label"] == "L2"
    stats = repo.storage_stats()
    assert stats["apk_count"] == 1 and stats["collections"] == 37
    assert stats["dataSize"] == 0  # fallback when pg_database_size unavailable
    # file delete path
    fp = repo.file_path("a1")
    fp.write_bytes(b"x")
    assert repo.delete("a1") is True
    assert not fp.exists()
    assert repo.delete("a1") is False
    assert not any("?" in s for s in rt.db.calls)


def test_fake_apk_rollback(tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_APK_FILES_DIR", str(tmp_path / "apks"))
    db=FakeDB(); rt=FakeRuntime(db=db)
    repo=APKPostgresRepository(rt)
    apk={"id":"a1","filename":"app.apk","size":10,"sha256":"abc","valid_apk":True,"package_name":"p","version_name":"1","version_code":"1","min_sdk":"24","label":"L","notes":"n","device_status":"not_connected","uploaded_by":"u1","uploaded_at":"2026-01-01T00:00:00+00:00"}
    repo.create(apk)
    rt.fail_on = "UPDATE apks SET"
    with pytest.raises(RuntimeError):
        repo.update("a1", {"label":"boom"})
    assert repo.get("a1")["label"] == "L"


@pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="Real PostgreSQL not available (DATABASE_URL not set)")
def test_real_postgres_apk_smoke():
    """REAL DB smoke test. Runs only when DATABASE_URL is explicitly provided."""
    import sys, pathlib
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    from _pg_real_test_guard import require_isolated_pg_test_target
    require_isolated_pg_test_target()
    from lib.postgres_runtime import PostgresRuntime
    from lib.postgres_migrations import apply_migrations
    runtime = PostgresRuntime(); apply_migrations(runtime)
    APKPostgresRepository(runtime).list(1)
    runtime.close()
