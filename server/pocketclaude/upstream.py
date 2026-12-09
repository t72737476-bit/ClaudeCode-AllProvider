"""Upstream execution: fallback chain, retries, error classification."""

from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass, field
from typing import Any, AsyncIterator

import httpx

from .breaker import breaker
from .events import events
from .providers import provider_keys, readiness
from .usage import usage

CONNECT_TIMEOUT = 10.0
FIRST_BYTE_TIMEOUT = 60.0
IDLE_TIMEOUT = 120.0


class UpstreamError(Exception):
    def __init__(self, kind: str, status: int = 0, detail: str = "") -> None:
        super().__init__(detail or kind)
        self.kind = kind
        self.status = status
        self.detail = detail

    def to_anthropic_error(self) -> dict[str, Any]:
        type_map = {
            "rate_limit": "rate_limit_error",
            "auth": "authentication_error",
            "bad_request": "invalid_request_error",
            "server": "api_error",
            "network": "api_error",
            "timeout": "api_error",
        }
        message = self.detail or f"Upstream error ({self.kind})"
        return {"type": "error", "error": {"type": type_map.get(self.kind, "api_error"), "message": message}}


@dataclass
class ChainEntry:
    provider_id: str
    model: str
    base_url: str
    api_format: str = "openai"
    kind: str = "cloud"
    label: str = ""
    skipped: str = ""


@dataclass
class AttemptResult:
    provider_id: str
    model: str
    ok: bool
    kind: str = ""
    status: int = 0
    detail: str = ""
    input_tokens: int = 0
    output_tokens: int = 0


GATEWAY_PREFIX = "claude-pc/"


def strip_gateway_prefix(model: str) -> str:
    """Claude Code's /model picker only surfaces ids starting with claude/anthropic,
    so gateway models are aliased as claude-pc/<provider>/<model>."""
    if model.startswith(GATEWAY_PREFIX):
        return model[len(GATEWAY_PREFIX):]
    return model


def gateway_alias(model: str) -> str:
    return GATEWAY_PREFIX + model if model else model


def resolve_tier(body: dict[str, Any], cfg: dict[str, Any]) -> str:
    requested = str(body.get("model") or "")
    stripped = strip_gateway_prefix(requested)
    if stripped != requested and "/" in stripped:
        return stripped
    tiers = cfg.get("tiers") or {}
    lowered = stripped.lower()
    for tier in ("fable", "opus", "sonnet", "haiku"):
        if tier in lowered and tiers.get(tier):
            return tiers[tier]
    if "/" in stripped:
        return stripped
    return cfg.get("model_default") or ""


def build_chain(cfg: dict[str, Any], target: str, health: dict[str, dict[str, Any]]) -> list[ChainEntry]:
    chain: list[ChainEntry] = []
    seen: set[tuple[str, str]] = set()

    def add(model: str, role: str) -> None:
        if not model or "/" not in model:
            return
        pid, model_id = model.split("/", 1)
        pcfg = (cfg.get("providers") or {}).get(pid)
        if not pcfg:
            if role == "primary":
                events.add(f"skip {pid}: provider unknown", level="warn")
            return
        key = (pid, model_id)
        if key in seen:
            return
        seen.add(key)
        ok, reason = readiness(pcfg, health.get(pid))
        if not ok:
            events.add(f"skip {pid}/{model_id}: {reason}", level="warn")
            chain.append(ChainEntry(pid, model_id, pcfg.get("base_url", ""),
                                    pcfg.get("api_format", "openai"), pcfg.get("kind", "cloud"),
                                    pcfg.get("label", pid), skipped=reason))
            return
        chain.append(ChainEntry(pid, model_id, pcfg.get("base_url", ""),
                                pcfg.get("api_format", "openai"), pcfg.get("kind", "cloud"),
                                pcfg.get("label", pid)))

    add(target, "primary")
    for fallback in cfg.get("fallbacks") or []:
        if isinstance(fallback, dict):
            fallback = fallback.get("model", "")
        add(str(fallback), "fallback")
    return chain


def classify_status(status: int) -> str:
    if status == 429:
        return "rate_limit"
    if status in (401, 403):
        return "auth"
    if status == 400 or 404 <= status < 500:
        return "bad_request"
    return "server"


def mark_key_status(cfg: dict[str, Any], provider_id: str, api_key: str, status: str, error: str = "") -> None:
    pcfg = (cfg.get("providers") or {}).get(provider_id)
    if not pcfg or not api_key:
        return
    from .secrets import encrypt

    for entry in pcfg.get("keys", []):
        if decrypt(entry.get("key", "")) == api_key:
            entry["status"] = status
            entry["error"] = error[:200]
            if status == "invalid":
                events.add(f"key invalid at {provider_id}: {error[:120]}", level="warn")
    from .config import save_config

    save_config(cfg)


def _headers(api_key: str | None, provider_id: str) -> dict[str, str]:
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    if provider_id == "open_router":
        headers["HTTP-Referer"] = "http://localhost:8082"
        headers["X-Title"] = "PocketClaude"
    return headers


def timeout() -> httpx.Timeout:
    return httpx.Timeout(IDLE_TIMEOUT, connect=CONNECT_TIMEOUT, read=FIRST_BYTE_TIMEOUT)


def record_attempt(result: AttemptResult) -> None:
    usage.record(
        result.provider_id,
        result.model,
        ok=result.ok,
        rate_limited=result.kind == "rate_limit",
        input_tokens=result.input_tokens,
        output_tokens=result.output_tokens,
    )
    if result.ok:
        breaker.record_success(result.provider_id)
    elif result.kind == "server":
        breaker.record_failure(result.provider_id)


async def iter_stream_bytes(response: httpx.Response) -> AsyncIterator[bytes]:
    last_read = time.time()
    try:
        async for chunk in response.aiter_bytes():
            last_read = time.time()
            yield chunk
    except (httpx.HTTPError, asyncio.TimeoutError) as exc:
        detail = json.dumps(
            {"type": "error", "error": {"type": "api_error", "message": f"stream interrupted: {exc}"}}
        )
        yield f"event: error\ndata: {detail}\n\n".encode("utf-8")
