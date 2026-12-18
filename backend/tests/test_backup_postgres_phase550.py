import asyncio
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from lib import backup
from lib.config import validate_db_backend


class FakeResult:
    def __init__(self, returncode=0, stdout="", stderr=""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def _pg_runtime(url="postgresql://u:p@localhost:5432/db?sslmode=require"):
    return SimpleNamespace(database_url=url)


def test_list_postgres_backups_empty(tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_BACKUP_DIR", str(tmp_path))
    assert backup.list_postgres_backups(_pg_runtime()) == []


def test_create_postgres_backup_success_mock(monkeypatch, tmp_path):
    monkeypatch.setenv("JARVIS_BACKUP_DIR", str(tmp_path))
    calls = {}

    def runner(cmd, capture_output=True, text=True, check=False):
        calls["cmd"] = cmd
        # simulate pg_dump writing a valid custom-format file
        out = Path(cmd[cmd.index("--file") + 1])
        out.write_bytes(b"PGDMP" + b"\x00" * 100)
        return FakeResult(returncode=0)

    path = backup.create_postgres_backup(_pg_runtime(), runner=runner)
    assert path.exists()
    assert path.name.startswith("jarvis-pg-")
    assert path.suffix == ".dump"
    assert calls["cmd"][0] == "pg_dump"
    assert "--format=custom" in calls["cmd"]
    assert "<redacted-database-url>" not in " ".join(calls["cmd"])  # real url passed to command, not logged
    listed = backup.list_postgres_backups(_pg_runtime())
    assert listed[0]["name"] == path.name


def test_create_postgres_backup_failure_cleans_temp(monkeypatch, tmp_path):
    monkeypatch.setenv("JARVIS_BACKUP_DIR", str(tmp_path))

    def runner(cmd, capture_output=True, text=True, check=False):
        out = Path(cmd[cmd.index("--file") + 1])
        out.write_bytes(b"partial")
        return FakeResult(returncode=1, stderr="boom")

    with pytest.raises(RuntimeError) as e:
        backup.create_postgres_backup(_pg_runtime("postgresql://u:secret@localhost:5432/db?sslmode=require"), runner=runner)
    assert "secret" not in str(e.value)
    assert list(tmp_path.glob("*.dump")) == []


def test_create_postgres_backup_rejects_missing_url(monkeypatch, tmp_path):
    monkeypatch.setenv("JARVIS_BACKUP_DIR", str(tmp_path))
    with pytest.raises(RuntimeError):
        backup.create_postgres_backup(SimpleNamespace(database_url=""), runner=lambda *a, **k: None)


def test_restore_postgres_backup_requires_confirmation(monkeypatch, tmp_path):
    monkeypatch.setenv("JARVIS_BACKUP_DIR", str(tmp_path))
    # create a fake dump
    p = tmp_path / "jarvis-pg-test.dump"
    p.write_bytes(b"PGDMPxxxx")
    with pytest.raises(RuntimeError):
        backup.restore_postgres_backup(_pg_runtime(), name=p.name, confirm="wrong", runner=lambda *a, **k: FakeResult())


def test_restore_postgres_backup_rejects_traversal_and_missing(monkeypatch, tmp_path):
    monkeypatch.setenv("JARVIS_BACKUP_DIR", str(tmp_path))
    with pytest.raises(FileNotFoundError):
        backup.restore_postgres_backup(_pg_runtime(), name="../x.dump", confirm="../x.dump", runner=lambda *a, **k: FakeResult())
    with pytest.raises(FileNotFoundError):
        backup.restore_postgres_backup(_pg_runtime(), name="jarvis-pg-nope.dump", confirm="jarvis-pg-nope.dump", runner=lambda *a, **k: FakeResult())


def test_restore_postgres_backup_rejects_invalid_format(monkeypatch, tmp_path):
    monkeypatch.setenv("JARVIS_BACKUP_DIR", str(tmp_path))
    p = tmp_path / "jarvis-pg-bad.dump"
    p.write_bytes(b"NOTPG")
    with pytest.raises(RuntimeError):
        backup.restore_postgres_backup(_pg_runtime(), name=p.name, confirm=p.name, runner=lambda *a, **k: FakeResult())


def test_restore_postgres_backup_success_mock(monkeypatch, tmp_path):
    monkeypatch.setenv("JARVIS_BACKUP_DIR", str(tmp_path))
    source = tmp_path / "jarvis-pg-good.dump"
    source.write_bytes(b"PGDMP" + b"\x00" * 100)
    calls = []

    def runner(cmd, capture_output=True, text=True, check=False):
        calls.append(cmd)
        # when pg_dump is called for safety copy, create the target file
        if cmd and cmd[0] == "pg_dump":
            out = Path(cmd[cmd.index("--file") + 1])
            out.write_bytes(b"PGDMP" + b"\x00" * 100)
        return FakeResult(returncode=0)

    result = backup.restore_postgres_backup(_pg_runtime(), name=source.name, confirm=source.name, runner=runner)
    assert result["restored"] == source.name
    assert result["safety_copy"].startswith("jarvis-pg-")
    # safety dump + restore commands happened
    assert any(c[0] == "pg_dump" for c in calls)
    assert any(c[0] == "pg_restore" for c in calls)


def test_dispatcher_selects_by_runtime_type(tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_BACKUP_DIR", str(tmp_path))
    from lib.sqlite_runtime import SQLiteRuntime
    rt = SQLiteRuntime(tmp_path / "db.sqlite3")
    with rt.immediate_transaction() as conn:
        conn.execute("CREATE TABLE t(x TEXT)")
    p = backup.create_backup_for_runtime(rt)
    assert p.suffix == ".sqlite3"
    assert backup.list_backups_for_runtime(rt)[0]["name"] == p.name


def test_postgres_config_valid_is_allowed_but_missing_url_fails(monkeypatch):
    """Controlled enablement: valid postgres config is allowed; unsafe config still fails fast."""
    monkeypatch.setenv("JARVIS_DB_BACKEND", "postgres")
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@localhost:5432/db?sslmode=require")
    assert validate_db_backend() == "postgres"
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(RuntimeError):
        validate_db_backend()

def test_postgres_backup_due_when_no_backups(tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_BACKUP_DIR", str(tmp_path))
    assert backup._due_postgres(_pg_runtime(), 24) is True


def test_postgres_backup_due_false_when_recent(tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_BACKUP_DIR", str(tmp_path))
    p = tmp_path / "jarvis-pg-20260101-000000-000000.dump"
    p.write_bytes(b"PGDMP" + b"\x00" * 10)
    # recent file (mtime now)
    assert backup._due_postgres(_pg_runtime(), 24) is False


@pytest.mark.asyncio
async def test_postgres_backup_loop_runs_when_due(tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_BACKUP_DIR", str(tmp_path))
    from lib.postgres_runtime import PostgresRuntime

    class FakePG(PostgresRuntime):
        def __init__(self):
            self.database_url = "postgresql://u:p@localhost:5432/db?sslmode=require"

    calls = {"n": 0}

    def runner(cmd, capture_output=True, text=True, check=False):
        calls["n"] += 1
        out = Path(cmd[cmd.index("--file") + 1])
        out.write_bytes(b"PGDMP" + b"\x00" * 100)
        return FakeResult(returncode=0)

    monkeypatch.setattr(backup, "create_postgres_backup", lambda runtime, keep=None: runner(["pg_dump", "--format=custom", "--file", str(tmp_path / "jarvis-pg-test.dump"), "--dbname", runtime.database_url]) or tmp_path / "jarvis-pg-test.dump")
    # make it appear due
    monkeypatch.setattr(backup, "_due_postgres", lambda runtime, hours: True)

    async def fake_sleep(_seconds):
        raise asyncio.CancelledError()

    monkeypatch.setattr(backup.asyncio, "sleep", fake_sleep)

    rt = FakePG.__new__(FakePG)
    rt.database_url = "postgresql://u:p@localhost:5432/db?sslmode=require"
    with pytest.raises(asyncio.CancelledError):
        await backup.backup_loop(rt)
    assert calls["n"] == 1


@pytest.mark.asyncio
async def test_postgres_backup_loop_skips_when_no_url(tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_BACKUP_DIR", str(tmp_path))
    from lib.postgres_runtime import PostgresRuntime

    rt = PostgresRuntime.__new__(PostgresRuntime)
    rt.database_url = ""

    slept = {"n": 0}

    async def fake_sleep(_seconds):
        slept["n"] += 1
        raise asyncio.CancelledError()

    monkeypatch.setattr(backup.asyncio, "sleep", fake_sleep)
    with pytest.raises(asyncio.CancelledError):
        await backup.backup_loop(rt)
    assert slept["n"] == 1
    assert backup.list_postgres_backups(rt) == []

def test_create_postgres_backup_uses_temp_then_atomic_rename(monkeypatch, tmp_path):
    monkeypatch.setenv("JARVIS_BACKUP_DIR", str(tmp_path))
    seen = {}

    def runner(cmd, capture_output=True, text=True, check=False):
        out = Path(cmd[cmd.index("--file") + 1])
        seen["out"] = out
        assert out.suffix == ".tmp"
        out.write_bytes(b"PGDMP" + b"\x00" * 100)
        return FakeResult(returncode=0)

    path = backup.create_postgres_backup(_pg_runtime(), runner=runner)
    assert path.suffix == ".dump"
    assert path.exists()
    assert seen["out"].suffix == ".tmp"
    assert not seen["out"].exists()
    assert list(tmp_path.glob("*.tmp")) == []


def test_failed_pg_dump_leaves_no_valid_dump(monkeypatch, tmp_path):
    monkeypatch.setenv("JARVIS_BACKUP_DIR", str(tmp_path))

    def runner(cmd, capture_output=True, text=True, check=False):
        out = Path(cmd[cmd.index("--file") + 1])
        out.write_bytes(b"PARTIAL")
        return FakeResult(returncode=1, stderr="fail")

    with pytest.raises(RuntimeError):
        backup.create_postgres_backup(_pg_runtime(), runner=runner)
    assert list(tmp_path.glob("*.dump")) == []
    assert list(tmp_path.glob("*.tmp")) == []


def test_due_ignores_leftover_tmp_and_invalid_dump(tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_BACKUP_DIR", str(tmp_path))
    # leftover temp file
    (tmp_path / "jarvis-pg-20990101-000000-000000.tmp").write_bytes(b"PGDMPbad")
    # invalid/corrupt dump with new name
    (tmp_path / "jarvis-pg-20990101-000000-000001.dump").write_bytes(b"NOTPG")
    # no verified dump => due
    assert backup._due_postgres(_pg_runtime(), 24) is True


def test_due_uses_only_verified_old_dump(tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_BACKUP_DIR", str(tmp_path))
    old = tmp_path / "jarvis-pg-20000101-000000-000000.dump"
    old.write_bytes(b"PGDMP" + b"\x00" * 10)
    # mtime is now (recent) by default; force old mtime
    os.utime(old, (0, 0))
    assert backup._due_postgres(_pg_runtime(), 24) is True
    # make it recent
    os.utime(old, None)
    assert backup._due_postgres(_pg_runtime(), 24) is False
