"""Anthropic-compatible public API: /v1/messages, /v1/models, count_tokens."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, StreamingResponse

from .auth import require_proxy_auth
from .config import load_config
from .providers import catalog_for, readiness
from .runner import open_stream, run_non_stream
from .upstream import gateway_alias
from .state import state
from .translate import estimate_tokens
from .usage import usage

router = APIRouter()


@router.get("/v1/models")
async def list_models(request: Request) -> dict[str, Any]:
    await require_proxy_auth(request)
    cfg = load_config()
    await _ensure_probed(cfg)
    catalog = catalog_for(cfg, state.health)
    ready_pids = {
        pid
        for pid, pcfg in cfg.get("providers", {}).items()
        if readiness(pcfg, (state.health or {}).get(pid))[0]
    }
    data = []
    pinned = {(cfg.get("tiers") or {}).get(tier, "") for tier in ("fable", "opus", "sonnet", "haiku")}
    pinned.add(cfg.get("model_default", ""))
    for model in sorted(pinned - {""}):
        if "/" in model and model.split("/", 1)[0] in ready_pids:
            data.append({"type": "model", "id": gateway_alias(model), "display_name": model})
    for pid, models in catalog.items():
        for model in models:
            data.append({"type": "model", "id": gateway_alias(f"{pid}/{model}"), "display_name": f"{pid}/{model}"})
    seen: set[str] = set()
    unique = [m for m in data if not (m["id"] in seen or seen.add(m["id"]))]
    return {"data": unique, "has_more": False, "object": "list"}


async def _ensure_probed(cfg: dict[str, Any]) -> None:
    """First model-list request may race the background probe; bound the wait."""
    probeable = any(
        pcfg.get("enabled", True) and (pcfg.get("kind") == "local" or pcfg.get("keys"))
        for pcfg in cfg.get("providers", {}).values()
    )
    if probeable and not state.health:
        try:
            await asyncio.wait_for(state.probe_all(), timeout=6)
        except (asyncio.TimeoutError, Exception):  # noqa: BLE001 — never fail the listing
            pass


@router.post("/v1/messages/count_tokens")
async def count_tokens(request: Request) -> dict[str, Any]:
    await require_proxy_auth(request)
    body = await request.json()
    total = 0
    system = body.get("system")
    if isinstance(system, str):
        total += estimate_tokens(system)
    elif isinstance(system, list):
        total += sum(estimate_tokens(b.get("text", "")) for b in system if isinstance(b, dict))
    for message in body.get("messages", []):
        content = message.get("content")
        if isinstance(content, str):
            total += estimate_tokens(content)
        elif isinstance(content, list):
            total += sum(estimate_tokens(b.get("text", "")) for b in content if isinstance(b, dict) and b.get("type") == "text")
    return {"input_tokens": total}


@router.post("/v1/messages")
async def messages(request: Request):
    await require_proxy_auth(request)
    try:
        body = await request.json()
    except ValueError:
        return JSONResponse(
            status_code=400,
            content={"type": "error", "error": {"type": "invalid_request_error", "message": "Invalid JSON body"}},
        )

    cfg = load_config()
    if bool(body.get("stream")):
        reply, error = await open_stream(cfg, body, state.health)
        if error:
            return JSONResponse(status_code=502 if _is_upstream(error) else 400, content=error)
        headers = {"Cache-Control": "no-cache", **reply.headers}
        return StreamingResponse(reply.stream, media_type="text/event-stream", headers=headers)

    anthropic, headers, error = await run_non_stream(cfg, body, state.health)
    if error:
        return JSONResponse(status_code=502 if _is_upstream(error) else 400, content=error)
    usage.maybe_flush()
    return JSONResponse(content=anthropic, headers=headers or {})


def _is_upstream(error: dict[str, Any]) -> bool:
    return error.get("error", {}).get("type") != "invalid_request_error"
