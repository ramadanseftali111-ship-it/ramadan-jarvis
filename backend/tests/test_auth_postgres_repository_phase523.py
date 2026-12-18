import os
from datetime import datetime, timedelta, timezone

import pytest

from lib.auth_postgres import AuthPostgresRepository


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
        # users
        if s.startswith("SELECT NOT EXISTS(SELECT 1 FROM users WHERE role='admin')"):
            has_admin = any(u["role"] == "admin" for u in self.db.users.values())
            setup = self.db.instance.get("self", {}).get("setup_done", 0)
            self._rows = [{"needs_setup": (not has_admin) and (not setup)}]
        elif s.startswith("INSERT INTO instance(_id,instance_id,created_at,setup_done)"):
            iid, created = params
            row = self.db.instance.setdefault("self", {"_id": "self", "instance_id": iid, "created_at": created, "setup_done": 0})
            if not row.get("instance_id"):
                row["instance_id"] = iid
            if not row.get("created_at"):
                row["created_at"] = created
            self._rows = [{"instance_id": row["instance_id"]}]
        elif s.startswith("SELECT 1 AS one FROM users WHERE role='admin'"):
            found = [u for u in self.db.users.values() if u["role"] == "admin"]
            self._rows = [{"one": 1}] if found else []
        elif s.startswith("INSERT INTO instance(_id,setup_done,setup_at)"):
            setup_at = params[0]
            row = self.db.instance.setdefault("self", {"_id": "self", "instance_id": None, "created_at": setup_at, "setup_done": 0})
            if row.get("setup_done", 0):
                self._rows = []
            else:
                row["setup_done"] = 1
                row["setup_at"] = setup_at
                self._rows = [{"_id": "self"}]
        elif s.startswith("INSERT INTO users("):
            keys = ["id","username","display_name","password_hash","role","disabled","must_change_password","created_at"]
            rec = dict(zip(keys, params))
            if any(u["username"] == rec["username"] for u in self.db.users.values()):
                raise RuntimeError("unique violation users.username")
            self.db.users[rec["id"]] = rec
            self.rowcount = 1
        elif s.startswith("SELECT id,username,display_name,password_hash,role,disabled,must_change_password,created_at FROM users WHERE id="):
            uid = params[0]
            u = self.db.users.get(uid)
            self._rows = [dict(u)] if u else []
        elif s.startswith("SELECT id,username,display_name,password_hash,role,disabled,must_change_password,created_at FROM users WHERE username="):
            uname = params[0]
            u = next((x for x in self.db.users.values() if x["username"] == uname), None)
            self._rows = [dict(u)] if u else []
        elif s.startswith("SELECT id,username,display_name,password_hash,role,disabled,must_change_password,created_at FROM users ORDER BY"):
            self._rows = [dict(u) for u in sorted(self.db.users.values(), key=lambda x: x["created_at"])]
        elif s.startswith("UPDATE users SET password_hash=") and "must_change_password=" in s and "WHERE id=" in s and "display_name" not in s:
            ph, mcp, uid = params
            if uid in self.db.users:
                self.db.users[uid]["password_hash"] = ph
                self.db.users[uid]["must_change_password"] = mcp
                self.rowcount = 1
            else:
                self.rowcount = 0
        elif s.startswith("UPDATE users SET must_change_password="):
            req, uid = params
            if uid in self.db.users:
                self.db.users[uid]["must_change_password"] = req
                self.rowcount = 1
            else:
                self.rowcount = 0
        elif s.startswith("UPDATE users SET display_name="):
            dn, updated_at, uid = params
            if uid in self.db.users:
                self.db.users[uid]["display_name"] = dn
                self.db.users[uid]["updated_at"] = updated_at
                self.rowcount = 1
            else:
                self.rowcount = 0
        elif s.startswith("DELETE FROM sessions WHERE user_id=%s AND id<>%s"):
            uid, sid = params
            before = len(self.db.sessions)
            self.db.sessions = {k:v for k,v in self.db.sessions.items() if not (v["user_id"]==uid and v["id"]!=sid)}
            self.rowcount = before - len(self.db.sessions)
        elif s.startswith("DELETE FROM sessions WHERE user_id=%s"):
            uid = params[0]
            before = len(self.db.sessions)
            self.db.sessions = {k:v for k,v in self.db.sessions.items() if v["user_id"]!=uid}
            self.rowcount = before - len(self.db.sessions)
        elif s.startswith("UPDATE users SET disabled="):
            disabled, uid = params
            if uid in self.db.users:
                self.db.users[uid]["disabled"] = disabled
                self.rowcount = 1
            else:
                self.rowcount = 0
        elif s.startswith("SELECT role FROM users WHERE id="):
            uid = params[0]
            u = self.db.users.get(uid)
            self._rows = [{"role": u["role"]}] if u else []
        elif s.startswith("SELECT count(*) AS count FROM users WHERE role='admin'"):
            uid = params[0]
            remaining = sum(1 for u in self.db.users.values() if u["role"]=="admin" and not u["disabled"] and u["id"]!=uid)
            self._rows = [{"count": remaining}]
        elif s.startswith("UPDATE users SET role="):
            role, uid = params
            if uid in self.db.users:
                self.db.users[uid]["role"] = role
                self.rowcount = 1
            else:
                self.rowcount = 0
        elif s.startswith("INSERT INTO sessions("):
            keys = ["id","token_hash","csrf","user_id","created_at","last_seen_at","expires_at","ip","user_agent"]
            rec = dict(zip(keys, params))
            self.db.sessions[rec["id"]] = rec
            self.rowcount = 1
        elif s.startswith("SELECT id,token_hash,csrf,user_id,created_at,last_seen_at,expires_at,ip,user_agent FROM sessions WHERE token_hash="):
            th = params[0]
            srow = next((v for v in self.db.sessions.values() if v["token_hash"] == th), None)
            self._rows = [dict(srow)] if srow else []
        elif s.startswith("SELECT id,token_hash,csrf,user_id,created_at,last_seen_at,expires_at,ip,user_agent FROM sessions WHERE id="):
            sid = params[0]
            srow = self.db.sessions.get(sid)
            self._rows = [dict(srow)] if srow else []
        elif s.startswith("UPDATE sessions SET last_seen_at="):
            ls, sid = params
            if sid in self.db.sessions:
                self.db.sessions[sid]["last_seen_at"] = ls
                self.rowcount = 1
            else:
                self.rowcount = 0
        elif s.startswith("DELETE FROM sessions WHERE id="):
            sid = params[0]
            self.rowcount = 1 if self.db.sessions.pop(sid, None) else 0
        elif s.startswith("DELETE FROM sessions WHERE expires_at<=") and "OR last_seen_at<=" in s:
            now_text, cutoff = params
            before = len(self.db.sessions)
            self.db.sessions = {k:v for k,v in self.db.sessions.items() if not (v["expires_at"] <= now_text or v["last_seen_at"] <= cutoff)}
            self.rowcount = before - len(self.db.sessions)
        elif s.startswith("DELETE FROM sessions WHERE expires_at<="):
            now_text = params[0]
            before = len(self.db.sessions)
            self.db.sessions = {k:v for k,v in self.db.sessions.items() if not (v["expires_at"] <= now_text)}
            self.rowcount = before - len(self.db.sessions)
        elif s.startswith("SELECT count(*) AS count FROM sessions WHERE expires_at>%s AND last_seen_at>%s"):
            now_text, cutoff = params
            n = sum(1 for v in self.db.sessions.values() if v["expires_at"] > now_text and v["last_seen_at"] > cutoff)
            self._rows = [{"count": n}]
        elif s.startswith("INSERT INTO login_attempts(username,ip,at) VALUES"):
            username, ip, at = params
            rid = self.db.next_login_id
            self.db.next_login_id += 1
            self.db.login_attempts.append({"id": rid, "username": username, "ip": ip, "at": at})
            self._rows = [{"id": rid}]
            self.rowcount = 1
        elif s.startswith("DELETE FROM login_attempts WHERE username="):
            username = params[0]
            before = len(self.db.login_attempts)
            self.db.login_attempts = [r for r in self.db.login_attempts if r["username"] != username]
            self.rowcount = before - len(self.db.login_attempts)
        elif s.startswith("SELECT count(*) AS count FROM login_attempts WHERE username="):
            username, since = params
            n = sum(1 for r in self.db.login_attempts if r["username"] == username and r["at"] >= since)
            self._rows = [{"count": n}]
        elif s.startswith("SELECT count(*) AS count FROM login_attempts WHERE ip="):
            ip, since = params
            n = sum(1 for r in self.db.login_attempts if r["ip"] == ip and r["at"] >= since)
            self._rows = [{"count": n}]
        elif s.startswith("DELETE FROM login_attempts WHERE at<="):
            cutoff = params[0]
            before = len(self.db.login_attempts)
            self.db.login_attempts = [r for r in self.db.login_attempts if not (r["at"] <= cutoff)]
            self.rowcount = before - len(self.db.login_attempts)
        else:
            raise NotImplementedError(f"Unhandled SQL: {s}")

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return list(self._rows)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class FakeConn:
    def __init__(self, db, fail_on=None):
        self.db = db
        self.fail_on = fail_on
        self.closed = False

    def cursor(self):
        return FakeCursor(self.db, fail_on=self.fail_on)

    def transaction(self):
        db = self.db
        class Tx:
            def __enter__(self_non):
                self_non.snap = (dict(db.users), {k:dict(v) for k,v in db.sessions.items()}, list(db.login_attempts), dict(db.instance), db.next_login_id)
                return self_non
            def __exit__(self_non, exc_type, exc, tb):
                if exc_type:
                    db.users, sessions, db.login_attempts, db.instance, db.next_login_id = self_non.snap
                    db.sessions = sessions
                return False
        return Tx()

    def close(self):
        self.closed = True


class FakeDB:
    def __init__(self):
        self.users = {}
        self.sessions = {}
        self.login_attempts = []
        self.instance = {}
        self.next_login_id = 1
        self.calls = []


class FakeRuntime:
    def __init__(self, db=None, fail_on=None):
        self.db = db or FakeDB()
        self.fail_on = fail_on

    def connect(self):
        return _Ctx(FakeConn(self.db, fail_on=self.fail_on))

    def transaction(self):
        conn = FakeConn(self.db, fail_on=self.fail_on)
        return _TxCtx(conn)

    def immediate_transaction(self):
        return self.transaction()

    def health_check(self):
        return {"ok": True}

    def close(self):
        return None


class _Ctx:
    def __init__(self, conn): self.conn = conn
    def __enter__(self): return self.conn
    def __exit__(self, *a): self.conn.close(); return False

class _TxCtx:
    def __init__(self, conn): self.conn = conn; self.tx = conn.transaction()
    def __enter__(self):
        self.tx.__enter__()
        return self.conn
    def __exit__(self, exc_type, exc, tb):
        self.tx.__exit__(exc_type, exc, tb)
        self.conn.close()
        return False


def test_fake_contract_user_session_login_attempt_flow():
    """FAKE contract test (no real PostgreSQL). Validates repository logic/SQL shape."""
    runtime = FakeRuntime()
    repo = AuthPostgresRepository(runtime)
    user = repo.create_user(username="Alice", display_name="Alice", password_hash="hash")
    assert user["username"] == "alice"
    assert repo.find_user_by_username("alice")["id"] == user["id"]
    now = datetime.now(timezone.utc)
    sess = repo.create_session(token_hash="tok", csrf="csrf", user_id=user["id"], expires_at=now + timedelta(hours=1))
    assert repo.find_session_by_token_hash("tok")["id"] == sess["id"]
    assert repo.touch_session(sess["id"], now + timedelta(minutes=5)) is True
    repo.note_login_failure("alice", "127.0.0.1", now)
    counts = repo.count_login_failures("alice", "127.0.0.1", now - timedelta(minutes=1))
    assert counts["by_username"] == 1
    assert repo.delete_session(sess["id"]) is True


def test_fake_contract_uses_pg_placeholders_and_returning():
    runtime = FakeRuntime()
    repo = AuthPostgresRepository(runtime)
    repo.create_user(username="pg", display_name="PG", password_hash="hash")
    sqls = [c[0] for c in runtime.db.calls]
    assert any("%s" in s for s in sqls)
    assert not any("?" in s for s in sqls)
    # login attempt should use RETURNING id
    repo.note_login_failure("pg", "ip", datetime.now(timezone.utc))
    assert any("RETURNING id" in s for s, _ in runtime.db.calls)


def test_fake_contract_transaction_rollback_on_failure():
    db = FakeDB()
    runtime = FakeRuntime(db=db)
    repo = AuthPostgresRepository(runtime)
    user = repo.create_user(username="rollback", display_name="R", password_hash="h")
    # force failure on session insert
    runtime.fail_on = "INSERT INTO sessions("
    with pytest.raises(RuntimeError, match="forced failure"):
        repo.create_session(token_hash="x", csrf="c", user_id=user["id"], expires_at=datetime.now(timezone.utc)+timedelta(hours=1))
    assert len(db.sessions) == 0


def test_fake_contract_user_isolation_sessions():
    runtime = FakeRuntime()
    repo = AuthPostgresRepository(runtime)
    a = repo.create_user(username="a", display_name="A", password_hash="h")
    b = repo.create_user(username="b", display_name="B", password_hash="h")
    now = datetime.now(timezone.utc)
    repo.create_session(token_hash="ta", csrf="c", user_id=a["id"], expires_at=now+timedelta(hours=1))
    repo.create_session(token_hash="tb", csrf="c", user_id=b["id"], expires_at=now+timedelta(hours=1))
    deleted = repo.delete_sessions_for_user(a["id"])
    assert deleted == 1
    assert repo.find_session_by_token_hash("ta") is None
    assert repo.find_session_by_token_hash("tb") is not None


@pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="Real PostgreSQL not available (DATABASE_URL not set)")
def test_real_postgres_auth_contract_smoke():
    """REAL DB smoke test. Runs only when DATABASE_URL is explicitly provided."""
    import sys, pathlib
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    from _pg_real_test_guard import require_isolated_pg_test_target
    require_isolated_pg_test_target()
    from lib.postgres_runtime import PostgresRuntime
    from lib.postgres_migrations import apply_migrations

    runtime = PostgresRuntime()  # uses DATABASE_URL env
    apply_migrations(runtime)
    repo = AuthPostgresRepository(runtime)
    now = datetime.now(timezone.utc)
    uname = f"t_{int(now.timestamp())}"
    user = repo.create_user(username=uname, display_name="T", password_hash="hash")
    assert repo.find_user_by_id(user["id"])["username"] == uname
    sess = repo.create_session(token_hash=f"th_{uname}", csrf="c", user_id=user["id"], expires_at=now+timedelta(hours=1))
    got = repo.find_session_by_token_hash(f"th_{uname}")
    assert got and got["user_id"] == user["id"]
    repo.delete_session(sess["id"])
    runtime.close()
