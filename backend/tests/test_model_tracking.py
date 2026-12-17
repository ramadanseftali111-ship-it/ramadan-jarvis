"""Live model tracking: the model shown / spoken is the one the PROVIDER reported — never guessed, never invented."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest

from lib import llm
from lib import model_tracker as mt
from lib.auth_store import get_auth_repository
from lib.core_sqlite import ModelUsageSQLiteRepository
from tests.conftest import api_url

# motor binds to the first event loop it is used on: keep every async test of this module on one session loop
pytestmark = pytest.mark.asyncio(loop_scope="session")


class _FakeProvider(BaseHTTPRequestHandler):
    """OpenAI-compatible stub. reported=None → the response carries NO model field (provider did not say)."""
    reported: str | None = None

    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        extra = {"model": _FakeProvider.reported} if _FakeProvider.reported else {}
        self.send_response(200)
        if body.get("stream"):
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for piece in ("Mer", "haba"):
                self.wfile.write(f"data: {json.dumps({'choices': [{'delta': {'content': piece}}], **extra})}\n\n".encode())
            self.wfile.write(b"data: [DONE]\n\n")
        else:
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"choices": [{"message": {"content": "OK"}}], **extra}).encode())


@pytest.fixture
def fake_provider(monkeypatch):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _FakeProvider)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setattr(llm, "provider_key", lambda doc: "test-key")
    yield {"id": "fake-provider", "name": "Sahte Sağlayıcı", "kind": "custom", "endpoint_url": f"http://127.0.0.1:{srv.server_address[1]}/v1/chat/completions"}
    srv.shutdown()


async def test_reported_model_is_used_not_the_requested_one(fake_provider, tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_SQLITE_PATH", str(tmp_path / "jarvis.sqlite3"))
    get_auth_repository.cache_clear()
    _FakeProvider.reported = "gpt-6-luna"  # e.g. RouteLLM: we ask "route-llm", the provider says which model answered
    text, served = await llm.complete_ex(fake_provider, "route-llm", "s", [{"role": "user", "content": "x"}], source="test")
    assert (text, served) == ("OK", "gpt-6-luna")
    repository = ModelUsageSQLiteRepository(get_auth_repository().runtime)
    row = next((item for item in repository.recent("pytest-model-user", 10) if item["provider_id"] == "fake-provider"), None)
    assert row is not None
    assert row["requested_model"] == "route-llm" and row["served_model"] == "gpt-6-luna" and row["verified"] is True


async def test_missing_model_field_is_never_invented(fake_provider, tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_SQLITE_PATH", str(tmp_path / "jarvis.sqlite3"))
    get_auth_repository.cache_clear()
    _FakeProvider.reported = None
    _text, served = await llm.complete_ex(fake_provider, "route-llm", "s", [{"role": "user", "content": "x"}], source="test")
    assert served is None  # NOT "route-llm": the requested name is not proof of what answered
    repository = ModelUsageSQLiteRepository(get_auth_repository().runtime)
    row = next((item for item in repository.recent("pytest-model-user", 10) if item["provider_id"] == "fake-provider"), None)
    assert row is not None
    assert row["verified"] is False and row["served_model"] is None


@pytest.mark.parametrize("reported", ["claude-sonnet-5-5", None])
async def test_stream_reports_served_model(fake_provider, reported):
    _FakeProvider.reported = reported
    meta: dict = {}
    text = "".join([p async for p in llm.stream_complete(fake_provider, "route-llm", "s", [{"role": "user", "content": "x"}], meta=meta)])
    assert text == "Merhaba" and meta["served_model"] == reported


async def test_model_question_unverified_says_so(monkeypatch, fake_provider):
    """Provider answers but does not report a model → the spoken answer starts with 'Model bilgisi doğrulanamadı.'"""
    import lib.model_router as mr
    import routers.chat as chat
    _FakeProvider.reported = None

    async def one_candidate(task, doc, model):
        return [(fake_provider, "route-llm", "simple")]

    async def default(user_id):
        return fake_provider, "route-llm", ""
    monkeypatch.setattr(mr, "candidates", one_candidate)
    monkeypatch.setattr(chat, "resolve_default", default)
    text, served = await mt.answer_model_question({"id": "pytest-model-user"})
    assert served is None and text.startswith(mt.UNVERIFIED) and "route-llm" not in text
    _FakeProvider.reported = "gpt-6-luna"
    text, served = await mt.answer_model_question({"id": "pytest-model-user"})
    assert served == "gpt-6-luna" and "gpt-6-luna" in text and "route-llm" in text  # routed: requested vs real both stated
    assert "aynı MERIS" in text  # persona is independent of the model


def test_model_question_detection():
    for t in ("Şu anda hangi yapay zekâ modelini kullanıyorsun?", "hangi modelsin", "GPT misin?", "model adın ne", "seni hangi model çalıştırıyor", "which model are you"):
        assert mt.is_model_question(t), t
    for t in ("varsayılan modeli gpt-5.4 yap", "modeli claude olarak değiştir", "hangi modeller var", "hangi modeli seçmeliyim", "Gemini ile Claude'u karşılaştır", "Bugün hava nasıl"):
        assert not mt.is_model_question(t), t


async def test_emergent_tracking_does_not_invent_missing_model(monkeypatch):
    import sys
    from types import SimpleNamespace
    calls = []
    async def completion(**_kwargs):
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="OK"))], model=None)
    async def record(*args, **kwargs):
        calls.append((args, kwargs))
    monkeypatch.setitem(sys.modules, "litellm", SimpleNamespace(acompletion=completion))
    monkeypatch.setenv("EMERGENT_LLM_KEY", "sk-emergent-fixture")
    monkeypatch.setattr(llm.tracker, "record", record)
    text, served = await llm.complete_ex({"kind": "emergent"}, "openai/requested", "s", [{"role": "user", "content": "x"}], source="chat", user_id="u")
    assert (text, served) == ("OK", None)
    assert calls[0][0][1:3] == ("openai/requested", None)
    assert calls[0][1]["source"] == "chat"


def test_served_name_rejects_junk():
    assert mt.served_name(" gpt-6-luna ") == "gpt-6-luna"
    assert mt.served_name("") is None and mt.served_name(None) is None and mt.served_name("x" * 200) is None and mt.served_name("a\nb") is None


def test_persona_is_model_independent():
    from routers.chat import build_system
    s = build_system("Ramadan", "normal", True, [], [])
    assert "MERIS" in s and "model değişse de adın MERIS" in s and "tahmin etme" in s


def test_active_model_endpoint(admin_headers):
    assert httpx.get(api_url("/chat/model")).status_code == 401
    d = httpx.get(api_url("/chat/model"), headers=admin_headers).json()
    assert d["state"] in ("verified", "unverified", "none") and isinstance(d["recent"], list)
    if d["current"]:
        assert d["current"]["source"] in mt.ANSWER_SOURCES and (d["current"]["served_model"] is not None) == d["current"]["verified"]
    r = httpx.post(api_url("/assistant/command"), headers=admin_headers, json={"message": "Şu anda hangi yapay zekâ modelini kullanıyorsun?"}, timeout=60).json()
    assert r["handled"] and r["applied"] == [] and ("doğruladım" in r["reply"] or r["reply"].startswith(mt.UNVERIFIED))


@pytest.fixture(autouse=True, scope="module")
def _cleanup():
    yield
