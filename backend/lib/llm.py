"""One completion call for every provider kind (Emergent universal key, OpenAI, RouteLLM, custom OpenAI-compatible).

Used by the connection test (routers/ai.py) and the real chat (routers/chat.py), so both exercise the exact same path.
Errors are raised as LlmError with a user-facing Turkish message; API keys are scrubbed from any echoed text.
"""

import asyncio
import json
from collections.abc import AsyncIterator
import os
import uuid

import time

import httpx

from lib import model_tracker as tracker
from lib.model_tracker import served_name
from lib.secrets_box import decrypt, scrub


class LlmError(Exception):
    pass


def emergent_key() -> str:
    return os.environ.get("EMERGENT_LLM_KEY", "").strip()


def provider_key(doc: dict) -> str | None:
    return emergent_key() or None if doc["kind"] == "emergent" else decrypt(doc.get("api_key_enc"))


def _http_error(status: int, body: str) -> str:
    known = {401: "API anahtarı geçersiz veya yetkisiz (401)", 403: "Erişim reddedildi (403)",
             404: "Adres veya model bulunamadı (404)", 429: "Kota veya istek sınırı aşıldı (429)"}
    return known.get(status, f"Sağlayıcı hata döndürdü ({status})") + (f": {body[:180]}" if body else "")


async def _openai_compatible(url: str, key: str, model: str, system: str, messages: list[dict], timeout: float) -> tuple[str, str | None]:
    async with httpx.AsyncClient(timeout=httpx.Timeout(timeout, connect=10.0)) as client:
        res = await client.post(url, headers={"Authorization": f"Bearer {key}"},
                                json={"model": model, "messages": [{"role": "system", "content": system}, *messages]})
    if res.status_code == 200:
        try:
            data = res.json()
            return str(data["choices"][0]["message"]["content"] or ""), served_name(data.get("model"))  # provider-reported model
        except Exception as exc:
            raise LlmError("Sağlayıcı beklenmeyen bir yanıt biçimi döndürdü") from exc
    try:
        err = res.json().get("error", {})
        detail = err.get("message", "") if isinstance(err, dict) else str(err)
    except Exception:
        detail = ""
    raise LlmError(_http_error(res.status_code, scrub(detail, key)))


async def _emergent(key: str, model: str, system: str, messages: list[dict], timeout: float) -> tuple[str, str | None]:
    from emergentintegrations.llm.chat import LlmChat, UserMessage
    if "/" not in model:
        raise LlmError("Model 'sağlayıcı/model' biçiminde olmalı (ör. openai/gpt-5.2)")
    provider, name = model.split("/", 1)
    # earlier turns travel inside the system prompt as a transcript; the last user turn is the message
    *earlier, last = messages
    transcript = "\n".join(f"{'Kullanıcı' if m['role'] == 'user' else 'JARVIS'}: {m['content']}" for m in earlier)
    full_system = system + (f"\n\nSon konuşma geçmişi:\n{transcript}" if transcript else "")
    chat = LlmChat(api_key=key, session_id=f"jarvis-{uuid.uuid4()}", system_message=full_system).with_model(provider, name)
    # send_message_with_tools (no tools configured) = same request as send_message, but exposes the raw provider response
    res = await asyncio.wait_for(chat.send_message_with_tools(UserMessage(text=last["content"])), timeout=timeout)
    return str(res.content or ""), served_name(getattr(res.raw, "model", None))


async def complete(doc: dict, model: str, system: str, messages: list[dict], timeout: float = 60.0, **track) -> str:
    return (await complete_ex(doc, model, system, messages, timeout, **track))[0]


async def complete_ex(doc: dict, model: str, system: str, messages: list[dict], timeout: float = 60.0, *,
                      source: str = "system", user_id: str | None = None, task: str = "") -> tuple[str, str | None]:
    """(text, provider-reported model or None). Every successful request is recorded in model_usage."""
    key = provider_key(doc)
    if not key:
        raise LlmError("API anahtarı girilmemiş" if doc["kind"] != "emergent" else "Emergent anahtarı sunucuda tanımlı değil")
    started = time.perf_counter()
    try:
        if doc["kind"] == "emergent":
            text, served = await _emergent(key, model, system, messages, timeout)
        else:
            text, served = await _openai_compatible(doc["endpoint_url"], key, model, system, messages, timeout)
        await tracker.record(doc, model, served, source=source, user_id=user_id, task=task, latency_ms=int((time.perf_counter() - started) * 1000))
        return text, served
    except LlmError:
        raise
    except (httpx.TimeoutException, asyncio.TimeoutError) as exc:
        raise LlmError("Zaman aşımı: sağlayıcı yanıt vermedi") from exc
    except httpx.RequestError as exc:
        raise LlmError("Sağlayıcı adresine ulaşılamadı") from exc
    except Exception as exc:
        raise LlmError(scrub(f"Bağlantı hatası: {str(exc)[:200]}", key)) from exc


async def stream_complete(doc: dict, model: str, system: str, messages: list[dict], timeout: float = 90.0, meta: dict | None = None) -> AsyncIterator[str]:
    """Token stream (first words arrive long before the full answer). Errors before the first token raise LlmError.
    meta (optional dict) receives "served_model": the provider-reported model (None when not reported) once the stream ends.
    The caller records the request (it knows user / task / whether the answer was kept)."""
    meta = meta if meta is not None else {}
    meta["served_model"] = None
    key = provider_key(doc)
    if not key:
        raise LlmError("API anahtarı girilmemiş" if doc["kind"] != "emergent" else "Emergent anahtarı sunucuda tanımlı değil")
    try:
        if doc["kind"] == "emergent":
            from emergentintegrations.llm.chat import LlmChat, StreamDone, TextDelta, UserMessage
            if "/" not in model:
                raise LlmError("Model 'sağlayıcı/model' biçiminde olmalı (ör. openai/gpt-5.2)")
            provider, name = model.split("/", 1)
            *earlier, last = messages
            transcript = "\n".join(f"{'Kullanıcı' if m['role'] == 'user' else 'JARVIS'}: {m['content']}" for m in earlier)
            full_system = system + (f"\n\nSon konuşma geçmişi:\n{transcript}" if transcript else "")
            chat = LlmChat(api_key=key, session_id=f"jarvis-{uuid.uuid4()}", system_message=full_system).with_model(provider, name)
            async with asyncio.timeout(timeout):
                async for ev in chat.stream_message(UserMessage(text=last["content"])):
                    if isinstance(ev, TextDelta) and ev.content:
                        yield ev.content
                    elif isinstance(ev, StreamDone):
                        meta["served_model"] = served_name(getattr(ev.raw, "model", None))
                        break
            return
        async with httpx.AsyncClient(timeout=httpx.Timeout(timeout, connect=10.0)) as client:
            async with client.stream("POST", doc["endpoint_url"], headers={"Authorization": f"Bearer {key}"},
                                     json={"model": model, "stream": True, "messages": [{"role": "system", "content": system}, *messages]}) as res:
                if res.status_code != 200:
                    body = (await res.aread()).decode(errors="ignore")
                    raise LlmError(_http_error(res.status_code, scrub(body[:300], key)))
                async for line in res.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data)
                        meta["served_model"] = meta["served_model"] or served_name(chunk.get("model"))
                        delta = chunk["choices"][0].get("delta", {}).get("content") if chunk.get("choices") else None
                    except Exception:
                        continue
                    if delta:
                        yield delta
    except LlmError:
        raise
    except (httpx.TimeoutException, asyncio.TimeoutError, TimeoutError) as exc:
        raise LlmError("Zaman aşımı: sağlayıcı yanıt vermedi") from exc
    except httpx.RequestError as exc:
        raise LlmError("Sağlayıcı adresine ulaşılamadı") from exc
    except Exception as exc:
        raise LlmError(scrub(f"Bağlantı hatası: {str(exc)[:200]}", key)) from exc
