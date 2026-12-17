"""Offline LiteLLM adapter tests; executable with the Python standard library alone."""
import asyncio
import importlib.util
import os
import sys
import types
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

BACKEND = Path(__file__).resolve().parents[1]
SECRET = "sk-emergent-fixture-secret"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class AdapterTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        package = types.ModuleType("lib")
        package.__path__ = [str(BACKEND / "lib")]
        tracker = types.ModuleType("lib.model_tracker")
        self.records = []

        async def record(*args, **kwargs):
            self.records.append((args, kwargs))

        tracker.record = record
        tracker.served_name = lambda v: str(v).strip() if v and len(str(v).strip()) <= 120 and "\n" not in str(v) else None
        secrets = types.ModuleType("lib.secrets_box")
        secrets.decrypt = lambda value: value
        secrets.scrub = lambda text, *keys: _scrub(text, keys)
        httpx = types.ModuleType("httpx")
        httpx.TimeoutException = type("TimeoutException", (Exception,), {})
        httpx.RequestError = type("RequestError", (Exception,), {})
        self.litellm = types.ModuleType("litellm")
        self.litellm.acompletion = None
        self.litellm.aspeech = None
        self.openai = types.ModuleType("openai")
        self.modules = patch.dict(sys.modules, {"lib": package, "lib.model_tracker": tracker,
                                                "lib.secrets_box": secrets, "httpx": httpx,
                                                "litellm": self.litellm, "openai": self.openai})
        self.modules.start()
        self.env = patch.dict(os.environ, {"EMERGENT_LLM_KEY": SECRET}, clear=True)
        self.env.start()
        self.llm = load("lib.llm", BACKEND / "lib" / "llm.py")
        self.tts = load("lib.tts", BACKEND / "lib" / "tts.py")
        self.addCleanup(self.env.stop)
        self.addCleanup(self.modules.stop)

    async def test_completion_history_proxy_mapping_and_tracking(self):
        calls = []
        async def completion(**kwargs):
            calls.append(kwargs)
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="Merhaba"))], model="actual-model")
        self.litellm.acompletion = completion
        os.environ["APP_URL"] = "https://app.example"
        messages = [{"role": "user", "content": "ilk"}, {"role": "assistant", "content": "yanıt"}, {"role": "user", "content": "son"}]
        text, model = await self.llm.complete_ex({"kind": "emergent", "id": "1"}, "gemini/example", "sistem", messages, source="chat", user_id="u", task="simple")
        self.assertEqual((text, model), ("Merhaba", "actual-model"))
        self.assertEqual(calls[0]["model"], "gemini/example")
        self.assertEqual(calls[0]["api_base"], "https://integrations.emergentagent.com/llm")
        self.assertEqual(calls[0]["extra_headers"], {"X-App-ID": "https://app.example"})
        self.assertIn("Kullanıcı: ilk\nMERIS: yanıt", calls[0]["messages"][0]["content"])
        self.assertEqual(calls[0]["messages"][1]["content"][0]["text"], "son")
        self.assertEqual(self.records[0][0][1:3], ("gemini/example", "actual-model"))
        self.assertEqual(self.records[0][1]["user_id"], "u")
        self.assertEqual(self.llm._emergent_params(SECRET, "anthropic/name", "s", messages)["model"], "name")

    async def test_stream_usage_chunk_and_unverified_model(self):
        class Stream:
            closed = False
            def __aiter__(self):
                async def chunks():
                    for text in ("Mer", "haba"):
                        yield SimpleNamespace(model="synthetic", choices=[SimpleNamespace(delta=SimpleNamespace(content=text))])
                    yield SimpleNamespace(model="synthetic", choices=[], usage={"total_tokens": 3})
                return chunks()
            async def aclose(self):
                self.closed = True
        stream = Stream()
        async def completion(**kwargs):
            self.assertTrue(kwargs["stream"])
            self.assertEqual(kwargs["stream_options"], {"include_usage": True})
            return stream
        self.litellm.acompletion = completion
        meta = {}
        parts = [x async for x in self.llm.stream_complete({"kind": "emergent"}, "openai/x", "s", [{"role": "user", "content": "x"}], meta=meta)]
        self.assertEqual("".join(parts), "Merhaba")
        self.assertIsNone(meta["served_model"])
        self.assertTrue(stream.closed)

    async def test_errors_are_scrubbed_and_status_is_reported(self):
        for status in (401, 404, 429, 500):
            async def completion(**kwargs):
                error = RuntimeError("rejected " + SECRET)
                error.status_code = status
                raise error
            self.litellm.acompletion = completion
            with self.assertRaises(self.llm.LlmError) as error:
                await self.llm.complete_ex({"kind": "emergent"}, "openai/x", "s", [{"role": "user", "content": "x"}])
            self.assertIn(str(status), str(error.exception))
            self.assertNotIn(SECRET, str(error.exception))
            self.assertTrue(error.exception.__suppress_context__)
        self.assertEqual(self.records, [])

    async def test_redaction_happens_before_truncation(self):
        async def completion(**kwargs):
            raise RuntimeError("x" * 190 + SECRET + "tail")
        self.litellm.acompletion = completion
        with self.assertRaises(self.llm.LlmError) as raised:
            await self.llm.complete_ex({"kind": "emergent"}, "openai/x", "s", [{"role": "user", "content": "x"}])
        self.assertNotIn(SECRET[:10], str(raised.exception))

    async def test_missing_model_is_not_invented_and_invalid_model_is_rejected(self):
        async def completion(**kwargs):
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="OK"))], model=None)
        self.litellm.acompletion = completion
        doc = {"kind": "emergent"}
        messages = [{"role": "user", "content": "x"}]
        self.assertEqual(await self.llm.complete_ex(doc, "openai/x", "s", messages), ("OK", None))
        self.assertIsNone(self.records[0][0][2])
        with self.assertRaisesRegex(self.llm.LlmError, "sağlayıcı/model"):
            await self.llm.complete_ex(doc, "invalid", "s", messages)

    async def test_stream_failure_is_scrubbed_and_closes(self):
        class Stream:
            closed = False
            def __aiter__(self):
                async def chunks():
                    yield SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content="part"))])
                    error = RuntimeError("rejected " + SECRET)
                    error.status_code = 429
                    raise error
                return chunks()
            async def aclose(self):
                self.closed = True
        stream = Stream()
        async def completion(**kwargs):
            return stream
        self.litellm.acompletion = completion
        seen = []
        with self.assertRaises(self.llm.LlmError) as raised:
            async for part in self.llm.stream_complete({"kind": "emergent"}, "openai/x", "s", [{"role": "user", "content": "x"}]):
                seen.append(part)
        self.assertEqual(seen, ["part"])
        self.assertIn("429", str(raised.exception))
        self.assertNotIn(SECRET, str(raised.exception))
        self.assertTrue(stream.closed)

    async def test_timeout_and_stream_error(self):
        async def slow(**kwargs):
            await asyncio.sleep(10)
        self.litellm.acompletion = slow
        with self.assertRaisesRegex(self.llm.LlmError, "Zaman aşımı"):
            await self.llm.complete_ex({"kind": "emergent"}, "openai/x", "s", [{"role": "user", "content": "x"}], timeout=0.001)
        with self.assertRaisesRegex(self.llm.LlmError, "Zaman aşımı"):
            _ = [p async for p in self.llm.stream_complete({"kind": "emergent"}, "openai/x", "s", [{"role": "user", "content": "x"}], timeout=0.001)]

    async def test_stream_iteration_timeout_closes_stream(self):
        class Stream:
            closed = False
            def __aiter__(self):
                async def chunks():
                    await asyncio.sleep(10)
                    yield None
                return chunks()
            async def aclose(self):
                self.closed = True
        stream = Stream()
        async def completion(**kwargs):
            return stream
        self.litellm.acompletion = completion
        with self.assertRaisesRegex(self.llm.LlmError, "Zaman aşımı"):
            _ = [p async for p in self.llm.stream_complete({"kind": "emergent"}, "openai/x", "s", [{"role": "user", "content": "x"}], timeout=0.001)]
        self.assertTrue(stream.closed)

    async def test_tts_validation_and_response_read(self):
        async def speech(**kwargs):
            return SimpleNamespace(read=lambda: b"audio")
        self.litellm.aspeech = speech
        self.assertEqual(await self.tts.synthesize("direct-fixture", text="Merhaba"), b"audio")
        for kwargs in ({"text": " "}, {"text": "x", "speed": 5.0},
                       {"text": "x", "response_format": "invalid"}, {"text": "x", "voice": "invalid"}):
            with self.assertRaises(ValueError):
                await self.tts.synthesize("direct-fixture", **kwargs)

    async def test_tts_proxy_headers_and_direct_key(self):
        calls = []
        class Client:
            def __init__(self, **kwargs):
                self.kwargs = kwargs
                self.closed = False
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                self.closed = True
        self.openai.AsyncOpenAI = Client
        async def speech(**kwargs):
            calls.append(kwargs)
            return SimpleNamespace(content=b"sound")
        self.litellm.aspeech = speech
        os.environ["APP_URL"] = "https://app.example"
        audio = await self.tts.synthesize(SECRET, text="Merhaba", voice="nova", speed=1.2, response_format="wav", emergent=True)
        self.assertEqual(audio, b"sound")
        self.assertEqual(calls[0]["model"], "openai/tts-1")
        self.assertEqual(calls[0]["input"], "Merhaba")
        self.assertEqual(calls[0]["speed"], 1.2)
        self.assertEqual(calls[0]["response_format"], "wav")
        self.assertEqual(calls[0]["client"].kwargs["default_headers"], {"X-App-ID": "https://app.example"})
        self.assertEqual(calls[0]["client"].kwargs["base_url"], "https://integrations.emergentagent.com/llm")
        self.assertTrue(calls[0]["client"].closed)
        await self.tts.synthesize("direct-openai-fixture", text="Merhaba")
        self.assertNotIn("api_base", calls[1])
        self.assertNotIn("client", calls[1])
        self.assertNotIn("speed", calls[1])
        self.assertNotIn("response_format", calls[1])


def _scrub(text, keys):
    for key in keys:
        if key:
            text = text.replace(key, "••••")
    return text


if __name__ == "__main__":
    unittest.main()
