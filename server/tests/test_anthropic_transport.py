import pytest

import pocketclaude.runner as runner
from pocketclaude.config import default_config
from pocketclaude.providers import catalog_for
from pocketclaude.runner import _anthropic_url, open_stream, run_non_stream
from pocketclaude.secrets import encrypt


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("POCKETCLAUDE_HOME", str(tmp_path / "home"))


def _cfg(api_format="anthropic", extra_providers=None):
    cfg = default_config()
    cfg["model_default"] = "xkiro/claude-3-5-sonnet"
    cfg["providers"]["xkiro"] = {
        "kind": "cloud",
        "enabled": True,
        "base_url": "https://relay.example",
        "api_format": api_format,
        "keys": [{"key": encrypt("sk-test"), "status": "valid"}],
        "model_ids": ["claude-3-5-sonnet"],
    }
    for pid, pcfg in (extra_providers or {}).items():
        cfg["providers"][pid] = pcfg
    return cfg


def test_anthropic_url():
    assert _anthropic_url("https://relay.example") == "https://relay.example/v1/messages"
    assert _anthropic_url("https://relay.example/") == "https://relay.example/v1/messages"
    assert _anthropic_url("https://relay.example/v1") == "https://relay.example/v1/messages"
    assert _anthropic_url("https://relay.example/v1/") == "https://relay.example/v1/messages"


class _FakeResponse:
    def __init__(self, status_code=200, content=b"", json_data=None):
        self.status_code = status_code
        self._content = content
        self._json = json_data
        self.closed = False

    async def aiter_bytes(self):
        yield self._content

    async def aread(self):
        return self._content

    async def aclose(self):
        self.closed = True

    @property
    def text(self):
        return self._content.decode("utf-8", errors="replace")

    def json(self):
        if self._json is None:
            raise ValueError("no json")
        return self._json


def _patch_stream_client(monkeypatch, response, captured):
    class FakeClient:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

        async def send(self, request, stream=False):
            captured.append(request)
            return response

    monkeypatch.setattr(runner.httpx, "AsyncClient", FakeClient)


def _patch_post_client(monkeypatch, response, captured):
    class FakeClient:
        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def post(self, url, json=None, headers=None):
            captured.append({"url": url, "json": json, "headers": headers})
            return response

    monkeypatch.setattr(runner.httpx, "AsyncClient", FakeClient)


_SSE = (
    b'event: message_start\ndata: {"type":"message_start","message":{"usage":{"input_tokens":12}}}\n\n'
    b'event: content_block_delta\ndata: {"type":"content_block_delta","delta":{"type":"text_delta","text":"Hi"}}\n\n'
    b'event: message_delta\ndata: {"type":"message_delta","usage":{"output_tokens":3}}\n\n'
    b'event: message_stop\ndata: {"type":"message_stop"}\n\n'
)


@pytest.mark.anyio
async def test_stream_anthropic_passthrough(monkeypatch):
    response = _FakeResponse(content=_SSE)
    captured = []
    _patch_stream_client(monkeypatch, response, captured)

    body = {"model": "claude-3-5-sonnet-20241022", "max_tokens": 64, "stream": True,
            "messages": [{"role": "user", "content": "hello"}]}
    reply, error = await open_stream(_cfg(), body, {})

    assert error == {}
    assert reply is not None
    request = captured[0]
    assert str(request.url) == "https://relay.example/v1/messages"
    assert request.headers["x-api-key"] == "sk-test"
    assert request.headers["anthropic-version"] == "2023-06-01"
    sent = json_loads(request.content)
    assert sent["model"] == "claude-3-5-sonnet"
    assert sent["stream"] is True

    chunks = [chunk async for chunk in reply.stream]
    assert b"".join(chunks) == _SSE
    assert response.closed


@pytest.mark.anyio
async def test_non_stream_anthropic_returns_payload(monkeypatch):
    payload = {"id": "msg_1", "type": "message", "role": "assistant",
               "content": [{"type": "text", "text": "Hi"}],
               "usage": {"input_tokens": 5, "output_tokens": 2}}
    captured = []
    _patch_post_client(monkeypatch, _FakeResponse(json_data=payload), captured)

    body = {"model": "claude-3-5-sonnet-20241022", "max_tokens": 64, "stream": False,
            "messages": [{"role": "user", "content": "hello"}]}
    anthropic, headers, error = await run_non_stream(_cfg(), body, {})

    assert error is None
    assert anthropic == payload
    assert headers["X-Proxy-Provider"] == "xkiro/claude-3-5-sonnet"
    assert captured[0]["url"] == "https://relay.example/v1/messages"
    assert captured[0]["headers"]["x-api-key"] == "sk-test"
    assert captured[0]["json"]["model"] == "claude-3-5-sonnet"


@pytest.mark.anyio
async def test_non_stream_openai_model_rewritten(monkeypatch):
    payload = {"choices": [{"message": {"role": "assistant", "content": "Hi"}}],
               "usage": {"prompt_tokens": 5, "completion_tokens": 2}}
    captured = []
    _patch_post_client(monkeypatch, _FakeResponse(json_data=payload), captured)

    body = {"model": "claude-3-5-sonnet-20241022", "max_tokens": 64, "stream": False,
            "messages": [{"role": "user", "content": "hello"}]}
    anthropic, _headers, error = await run_non_stream(_cfg(api_format="openai"), body, {})

    assert error is None
    assert anthropic["model"] == "claude-3-5-sonnet"
    assert captured[0]["url"] == "https://relay.example/chat/completions"
    assert captured[0]["json"]["model"] == "claude-3-5-sonnet"


def test_catalog_only_ready_providers():
    cfg = default_config()
    cfg["providers"]["groq"]["keys"] = [{"key": encrypt("sk-g"), "status": "valid"}]
    cfg["providers"]["groq"]["model_ids"] = ["llama-3.3-70b"]
    cfg["providers"]["deepseek"]["enabled"] = False
    cfg["providers"]["deepseek"]["model_ids"] = ["deepseek-chat"]
    cfg["providers"]["cerebras"]["model_ids"] = ["llama3.1-8b"]
    health = {"ollama": {"last_result": False, "checked_at": __import__("time").time(), "models": ["qwen2.5:7b"]}}
    cfg["providers"]["ollama"]["model_ids"] = ["qwen2.5:7b"]

    catalog = catalog_for(cfg, health)

    assert list(catalog) == ["groq"]


def json_loads(raw: bytes) -> dict:
    import json

    return json.loads(raw.decode("utf-8"))
