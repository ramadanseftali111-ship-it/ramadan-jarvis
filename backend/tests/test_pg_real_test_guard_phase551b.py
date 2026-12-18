import importlib.util
from pathlib import Path

import pytest


def _load_guard():
    p = Path(__file__).resolve().parent / "_pg_real_test_guard.py"
    spec = importlib.util.spec_from_file_location("_pg_real_test_guard", p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_blocks_when_database_url_missing(monkeypatch):
    g = _load_guard()
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("MERIS_PG_TEST_CONFIRM", raising=False)
    with pytest.raises(RuntimeError) as e:
        g.require_isolated_pg_test_target()
    assert "DATABASE_URL is not set" in str(e.value)


def test_blocks_when_confirmation_missing(monkeypatch):
    g = _load_guard()
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:SECRET@localhost:5432/meris_test?sslmode=require")
    monkeypatch.delenv("MERIS_PG_TEST_CONFIRM", raising=False)
    with pytest.raises(RuntimeError) as e:
        g.require_isolated_pg_test_target()
    assert "MERIS_PG_TEST_CONFIRM" in str(e.value)
    assert "SECRET" not in str(e.value)


def test_blocks_when_target_looks_production(monkeypatch):
    g = _load_guard()
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:SECRET@prod-db.example.com:5432/app?sslmode=require")
    monkeypatch.setenv("MERIS_PG_TEST_CONFIRM", "I_UNDERSTAND_THIS_IS_ISOLATED_TEST_DB")
    with pytest.raises(RuntimeError) as e:
        g.require_isolated_pg_test_target()
    assert "production" in str(e.value).lower() or "unsafe" in str(e.value).lower()
    assert "SECRET" not in str(e.value)
    assert "prod-db.example.com" not in str(e.value)


def test_blocks_when_target_cannot_be_verified_as_test(monkeypatch):
    g = _load_guard()
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:SECRET@db.internal:5432/app?sslmode=require")
    monkeypatch.setenv("MERIS_PG_TEST_CONFIRM", "I_UNDERSTAND_THIS_IS_ISOLATED_TEST_DB")
    with pytest.raises(RuntimeError) as e:
        g.require_isolated_pg_test_target()
    assert "cannot be verified" in str(e.value).lower() or "isolated" in str(e.value).lower()
    assert "SECRET" not in str(e.value)


def test_allows_isolated_test_target_without_printing_secret(monkeypatch, capsys):
    g = _load_guard()
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:SECRET@localhost:5432/meris_test?sslmode=require")
    monkeypatch.setenv("MERIS_PG_TEST_CONFIRM", "I_UNDERSTAND_THIS_IS_ISOLATED_TEST_DB")
    assert g.require_isolated_pg_test_target() == "ok"
    out = capsys.readouterr().out + capsys.readouterr().err
    # nothing should be printed, but ensure secret not leaked if any
    assert "SECRET" not in out
