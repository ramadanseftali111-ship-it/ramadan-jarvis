import inspect
import os

import pytest

from lib.settings_postgres import SettingsPostgresRepository
from lib.settings_sqlite import SettingsSQLiteRepository


def test_public_method_signatures_match():
    s = {n for n, f in inspect.getmembers(SettingsSQLiteRepository, predicate=inspect.isfunction) if not n.startswith("_")}
    p = {n for n, f in inspect.getmembers(SettingsPostgresRepository, predicate=inspect.isfunction) if not n.startswith("_")}
    assert s == p
    for name in s:
        ss = inspect.signature(getattr(SettingsSQLiteRepository, name))
        ps = inspect.signature(getattr(SettingsPostgresRepository, name))
        assert list(ss.parameters.keys()) == list(ps.parameters.keys())
        assert [param.default for param in ss.parameters.values()] == [param.default for param in ps.parameters.values()]


class FakeCursor:
    def __init__(self, db, fail_on=None):
        self.db=db; self.fail_on=fail_on; self.rowcount=0; self._rows=[]
    def execute(self, sql, params=None):
        s=sql.strip(); p=params or ()
        self.db.calls.append(s)
        if self.fail_on and self.fail_on in s: raise RuntimeError("forced failure")
        if s.startswith("SELECT * FROM user_settings WHERE user_id=%s"):
            row=self.db.user_settings.get(p[0]); self._rows=[dict(row)] if row else []
        elif s.startswith("SELECT * FROM system_settings WHERE _id=%s"):
            row=self.db.system_settings.get(p[0]); self._rows=[dict(row)] if row else []
        elif s.startswith("INSERT INTO user_settings("):
            # (user_id, section_json, updated_at)
            user_id, section_json, updated_at = p
            # detect section name from SQL
            section = s.split("(",1)[1].split(",",2)[1]
            row=self.db.user_settings.setdefault(user_id, {"user_id":user_id})
            row[section]=section_json
            row["updated_at"]=updated_at
            self.rowcount=1
        elif s.startswith("INSERT INTO system_settings("):
            _id, section_json, updated_at = p
            section = s.split("(",1)[1].split(",",2)[1]
            row=self.db.system_settings.setdefault(_id, {"_id":_id})
            row[section]=section_json
            row["updated_at"]=updated_at
            self.rowcount=1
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
            def __enter__(self_): self_.snap=( {k:dict(v) for k,v in db.user_settings.items()}, {k:dict(v) for k,v in db.system_settings.items()} ); return self_
            def __exit__(self_, exc_type, exc, tb):
                if exc_type: db.user_settings, db.system_settings = ({k:dict(v) for k,v in self_.snap[0].items()}, {k:dict(v) for k,v in self_.snap[1].items()})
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
    def __init__(self): self.user_settings={}; self.system_settings={}; self.calls=[]
class FakeRuntime:
    def __init__(self, db=None, fail_on=None): self.db=db or FakeDB(); self.fail_on=fail_on
    def connect(self): return _Ctx(FakeConn(self.db, fail_on=self.fail_on))
    def transaction(self): return _TxCtx(FakeConn(self.db, fail_on=self.fail_on))
    def immediate_transaction(self): return self.transaction()


def test_fake_user_settings_isolation_and_json_roundtrip():
    """FAKE contract test (no real PostgreSQL)."""
    rt = FakeRuntime(); repo = SettingsPostgresRepository(rt)
    repo.set_user("u1", "general", {"lang":"tr","x":1})
    repo.set_user("u2", "general", {"lang":"en"})
    assert repo.get_user("u1")["general"]["lang"] == "tr"
    assert repo.get_user("u2")["general"]["lang"] == "en"
    # update
    repo.set_user("u1", "general", {"lang":"tr-TR"})
    assert repo.get_user("u1")["general"]["lang"] == "tr-TR"
    # missing
    assert repo.get_user("missing") == {}


def test_fake_system_settings_and_unsupported_section_and_rollback():
    rt = FakeRuntime(); repo = SettingsPostgresRepository(rt)
    repo.set_system("security", {"mfa": False})
    assert repo.get_system()["security"] == {"mfa": False}
    with pytest.raises(ValueError):
        repo.set_user("u1", "nope", {})
    # rollback
    rt.fail_on = "INSERT INTO system_settings"
    before = dict(rt.db.system_settings)
    with pytest.raises(RuntimeError):
        repo.set_system("security", {"mfa": True})
    assert rt.db.system_settings == before
    sqls = " ".join(rt.db.calls)
    assert "%s" in sqls and "?" not in sqls


@pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="Real PostgreSQL not available (DATABASE_URL not set)")
def test_real_postgres_settings_smoke():
    """REAL DB smoke test. Runs only when DATABASE_URL is explicitly provided."""
    import sys, pathlib
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    from _pg_real_test_guard import require_isolated_pg_test_target
    require_isolated_pg_test_target()
    from lib.postgres_runtime import PostgresRuntime
    from lib.postgres_migrations import apply_migrations
    runtime = PostgresRuntime(); apply_migrations(runtime)
    repo = SettingsPostgresRepository(runtime)
    repo.set_system("security", {"ok": True})
    assert repo.get_system()["security"]["ok"] is True
    runtime.close()
