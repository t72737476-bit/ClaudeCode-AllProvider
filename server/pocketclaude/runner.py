"""Executes the fallback chain for a /v1/messages request.

Streaming contract: we open the upstream connection and wait for the first
byte *before* returning, so the final provider is known and can be reported
via the X-Proxy-Provider header. Errors before the first streamed byte may
trigger fallback; after that, failures are passed through to the client.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, AsyncIterator

import httpx

from .breaker import breaker
from .config import save_config
from .events import events
from .secrets import decrypt
from .translate import SseEncoder, anthropic_to_openai, decode_sse_lines, estimate_tokens, openai_to_anthropic
from .upstream import (
    ChainEntry,
    AttemptResult,
    UpstreamError,
    _headers,
    build_chain,
    classify_status,
    iter_stream_bytes,
    mark_key_status,
    record_attempt,
    resolve_tier,
    timeout,
)


@dataclass
class UpstreamReply:
    provider_id: str
    model: str
    status: int
    headers: dict[str, str]
    stream: AsyncIterator[bytes] | None = None
    payload: dict[str, Any] | None = None


def _anthropic_url(base_url: str) -> str:
    base = base_url.rstrip("/")
    if base.endswith("/v1"):
        return base + "/messages"
    return base + "/v1/messages"


def _anthropic_headers(api_key: str | None) -> dict[str, str]:
    headers = {"Content-Type": "application/json", "anthropic-version": "2023-06-01"}
    if api_key:
        headers["x-api-key"] = api_key
        headers["Authorization"] = f"Bearer {api_key}"
    return headers


async def _open_upstream(
    entry: ChainEntry,
    api_key: str | None,
    oai_body: dict[str, Any],
    anthropic_body: dict[str, Any],
) -> httpx.Response:
    if entry.api_format == "anthropic":
        url = _anthropic_url(entry.base_url)
        headers = _anthropic_headers(api_key)
        payload = anthropic_body
    else:
        url = entry.base_url.rstrip("/") + "/chat/completions"
        headers = _headers(api_key, entry.provider_id)
        payload = oai_body
    return await httpx.AsyncClient(
        timeout=timeout(),
    ).send(
        httpx.Request("POST", url, json=payload, headers=headers),
        stream=True,
    )


async def open_stream(cfg: dict[str, Any], body: dict[str, Any], health: dict[str, Any]) -> tuple[UpstreamReply | None, dict[str, Any]]:
    """Returns (reply, anthropic_error). reply.stream yields raw SSE bytes."""
    target = resolve_tier(body, cfg)
    if not target:
        return None, {"type": "error", "error": {"type": "invalid_request_error",
                      "message": "No model configured. Open the Admin UI and set a default model."}}
    stream = bool(body.get("stream"))
    chain = build_chain(cfg, target, health)
    if not chain:
        return None, {"type": "error", "error": {"type": "api_error",
                      "message": "No available provider in the fallback chain. Check keys in the Admin UI."}}

    oai_body = anthropic_to_openai(body, target, stream=True)
    last_error: dict[str, Any] | None = None

    for entry in chain:
        if entry.skipped:
            continue
        oai_body["model"] = entry.model
        anth_body = {**body, "model": entry.model, "stream": True}
        if breaker.is_open(entry.provider_id):
            events.add(f"skip {entry.provider_id}: circuit open ({breaker.remaining(entry.provider_id):.0f}s left)",
                       level="warn")
            continue
        keys = [k["raw"] for k in _entry_keys(cfg, entry.provider_id)]
        if not keys:
            keys = [None]
        for api_key in keys:
            for attempt in range(2):
                result = AttemptResult(provider_id=entry.provider_id, model=entry.model, ok=False)
                try:
                    response = await _open_upstream(entry, api_key, oai_body, anth_body)
                except (httpx.TimeoutException, httpx.TransportError) as exc:
                    result.kind = "timeout" if isinstance(exc, httpx.TimeoutException) else "network"
                    result.detail = f"{entry.provider_id}: {type(exc).__name__}: {exc}"
                    events.add(result.detail, level="warn")
                    record_attempt(result)
                    last_error = result
                    if attempt == 0:
                        await _sleep_backoff(attempt)
                    continue

                if response.status_code != 200:
                    raw = (await response.aread()).decode("utf-8", errors="replace")[:400]
                    kind = classify_status(response.status_code)
                    result.kind = kind
                    result.status = response.status_code
                    result.detail = f"{entry.provider_id} HTTP {response.status_code}: {raw}"
                    events.add(result.detail, level="warn")
                    record_attempt(result)
                    await response.aclose()
                    if kind == "auth":
                        mark_key_status(cfg, entry.provider_id, api_key or "", "invalid", raw)
                        break
                    if kind == "rate_limit":
                        break
                    if attempt == 0 and kind == "server":
                        await _sleep_backoff(attempt)
                        continue
                    last_error = result
                    break

                if entry.api_format == "anthropic":
                    stream = _passthrough_stream(response, entry, result)
                else:
                    stream = _convert_stream(response, SseEncoder(target), entry, result)
                reply = UpstreamReply(
                    provider_id=entry.provider_id,
                    model=entry.model,
                    status=200,
                    headers={"X-Proxy-Provider": f"{entry.provider_id}/{entry.model}"},
                    stream=stream,
                )
                events.add(f"serving via {entry.provider_id}/{entry.model}")
                return reply, {}

    if last_error is None:
        return None, {"type": "error", "error": {"type": "api_error",
                      "message": "All providers in the fallback chain are unavailable."}}
    return None, last_error.to_anthropic_error()


def _entry_keys(cfg: dict[str, Any], provider_id: str) -> list[dict[str, Any]]:
    pcfg = (cfg.get("providers") or {}).get(provider_id) or {}
    entries = []
    for item in pcfg.get("keys", []):
        raw = decrypt(item.get("key", ""))
        if item.get("status") != "invalid" and raw:
            entries.append({"raw": raw, "status": item.get("status", "untested")})
    return entries


_RX_INPUT_TOKENS = re.compile(r'"input_tokens"\s*:\s*(\d+)')
_RX_OUTPUT_TOKENS = re.compile(r'"output_tokens"\s*:\s*(\d+)')


async def _passthrough_stream(
    response: httpx.Response,
    entry: ChainEntry,
    result: AttemptResult,
) -> AsyncIterator[bytes]:
    input_tokens = 0
    output_tokens = 0
    try:
        async for chunk in iter_stream_bytes(response):
            text = chunk.decode("utf-8", errors="replace")
            for match in _RX_INPUT_TOKENS.finditer(text):
                input_tokens = max(input_tokens, int(match.group(1)))
            for match in _RX_OUTPUT_TOKENS.finditer(text):
                output_tokens = max(output_tokens, int(match.group(1)))
            yield chunk
    finally:
        result.ok = True
        result.input_tokens = input_tokens
        result.output_tokens = output_tokens
        record_attempt(result)
        await response.aclose()


async def _sleep_backoff(attempt: int) -> None:
    await __import__("asyncio").sleep(0.5 + attempt)


async def _convert_stream(
    response: httpx.Response,
    encoder: SseEncoder,
    entry: ChainEntry,
    result: AttemptResult,
) -> AsyncIterator[bytes]:
    input_chars = 0
    try:
        async for line in decode_sse_lines(iter_stream_bytes(response)):
            if line.startswith(":") or not line.strip():
                continue
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            try:
                chunk = json.loads(data)
            except json.JSONDecodeError:
                continue
            if not encoder.started:
                yield encoder.start().encode("utf-8")
            input_chars += len(json.dumps(chunk))
            event = encoder.feed(chunk)
            if event:
                yield event.encode("utf-8")
    finally:
        tail = encoder.finish()
        if tail:
            yield tail.encode("utf-8")
        result.ok = encoder.finished
        result.input_tokens = estimate_tokens("x" * input_chars)
        result.output_tokens = encoder.output_tokens or estimate_tokens("x" * encoder.output_chars)
        record_attempt(result)
        await response.aclose()


async def run_non_stream(cfg: dict[str, Any], body: dict[str, Any], health: dict[str, Any]) -> tuple[dict[str, Any] | None, dict[str, str] | None, dict[str, Any] | None]:
    """Returns (anthropic_response, headers, anthropic_error)."""
    target = resolve_tier(body, cfg)
    if not target:
        return None, None, {"type": "error", "error": {"type": "invalid_request_error",
                            "message": "No model configured. Open the Admin UI and set a default model."}}
    chain = build_chain(cfg, target, health)
    if not chain:
        return None, None, {"type": "error", "error": {"type": "api_error",
                            "message": "No available provider in the fallback chain. Check keys in the Admin UI."}}
    oai_body = anthropic_to_openai(body, target, stream=False)
    last_error: UpstreamError | None = None

    for entry in chain:
        if entry.skipped:
            continue
        oai_body["model"] = entry.model
        if breaker.is_open(entry.provider_id):
            events.add(f"skip {entry.provider_id}: circuit open ({breaker.remaining(entry.provider_id):.0f}s left)",
                       level="warn")
            continue
        keys = [k["raw"] for k in _entry_keys(cfg, entry.provider_id)] or [None]
        for api_key in keys:
            for attempt in range(2):
                result = AttemptResult(provider_id=entry.provider_id, model=entry.model, ok=False)
                try:
                    if entry.api_format == "anthropic":
                        url = _anthropic_url(entry.base_url)
                        payload = {**body, "model": entry.model, "stream": False}
                        req_headers = _anthropic_headers(api_key)
                    else:
                        url = entry.base_url.rstrip("/") + "/chat/completions"
                        payload = oai_body
                        req_headers = _headers(api_key, entry.provider_id)
                    async with httpx.AsyncClient(timeout=timeout()) as client:
                        response = await client.post(url, json=payload, headers=req_headers)
                except (httpx.TimeoutException, httpx.TransportError) as exc:
                    result.kind = "timeout" if isinstance(exc, httpx.TimeoutException) else "network"
                    result.detail = f"{entry.provider_id}: {type(exc).__name__}: {exc}"
                    events.add(result.detail, level="warn")
                    record_attempt(result)
                    last_error = UpstreamError(result.kind, detail=result.detail)
                    if attempt == 0:
                        await _sleep_backoff(attempt)
                    continue

                if response.status_code != 200:
                    raw = response.text[:400]
                    kind = classify_status(response.status_code)
                    result.kind = kind
                    result.status = response.status_code
                    result.detail = f"{entry.provider_id} HTTP {response.status_code}: {raw}"
                    events.add(result.detail, level="warn")
                    record_attempt(result)
                    if kind == "auth":
                        mark_key_status(cfg, entry.provider_id, api_key or "", "invalid", raw)
                        break
                    if kind == "rate_limit":
                        last_error = UpstreamError(kind, response.status_code, result.detail)
                        break
                    if attempt == 0 and kind == "server":
                        await _sleep_backoff(attempt)
                        continue
                    last_error = UpstreamError(kind, response.status_code, result.detail)
                    break

                try:
                    payload = response.json()
                except ValueError:
                    result.kind = "server"
                    result.detail = f"{entry.provider_id}: invalid JSON from upstream"
                    record_attempt(result)
                    last_error = UpstreamError("server", detail=result.detail)
                    break
                if entry.api_format == "anthropic":
                    anthropic = payload
                    used = payload.get("usage") or {}
                    result.input_tokens = used.get("input_tokens", 0)
                    result.output_tokens = used.get("output_tokens", 0)
                else:
                    anthropic = openai_to_anthropic(payload, entry.model)
                    used = payload.get("usage") or {}
                    result.input_tokens = used.get("prompt_tokens", 0)
                    result.output_tokens = used.get("completion_tokens", 0)
                result.ok = True
                record_attempt(result)
                events.add(f"serving via {entry.provider_id}/{entry.model}")
                headers = {"X-Proxy-Provider": f"{entry.provider_id}/{entry.model}"}
                return anthropic, headers, None

    if last_error is None:
        return None, None, {"type": "error", "error": {"type": "api_error",
                            "message": "All providers in the fallback chain are unavailable."}}
    return None, None, last_error.to_anthropic_error()
