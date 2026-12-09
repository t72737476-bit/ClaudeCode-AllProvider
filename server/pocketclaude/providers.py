"""Provider readiness, health probing, and model catalog."""

from __future__ import annotations

import time
from typing import Any

import httpx

from .config import DEFAULT_PROVIDERS
from .secrets import decrypt


def provider_logo(pid: str, pcfg: dict[str, Any]) -> str:
    known = {"nvidia_nim": "nvidia", "open_router": "openrouter", "deepseek": "deepseek",
             "groq": "groq", "cerebras": "cerebras", "ollama": "ollama", "lmstudio": "lmstudio"}
    return f"/logos/{known.get(pid, 'custom')}.svg"


def provider_keys(pcfg: dict[str, Any]) -> list[dict[str, Any]]:
    keys = []
    for entry in pcfg.get("keys", []):
        keys.append(
            {
                "raw": decrypt(entry.get("key", "")),
                "status": entry.get("status", "untested"),
                "error": entry.get("error", ""),
            }
        )
    return keys


def has_valid_key(pcfg: dict[str, Any]) -> bool:
    return any(k["status"] != "invalid" for k in provider_keys(pcfg))


def readiness(pcfg: dict[str, Any], health: dict[str, Any] | None = None) -> tuple[bool, str]:
    if not pcfg.get("enabled", True):
        return False, "disabled"
    kind = pcfg.get("kind", "cloud")
    if kind == "cloud" and not pcfg.get("keys"):
        return False, "no api key"
    if kind == "cloud" and not has_valid_key(pcfg):
        return False, "all keys invalid"
    if kind == "local" and health is not None:
        last = health.get("last_result")
        if last is False and (time.time() - health.get("checked_at", 0)) < 120:
            return False, "server unreachable"
    return True, "ready"


async def probe_provider(pcfg: dict[str, Any]) -> dict[str, Any]:
    base = (pcfg.get("base_url") or "").rstrip("/")
    result: dict[str, Any] = {"ok": False, "models": [], "error": "", "latency_ms": 0, "checked_at": time.time()}
    if not base:
        result["error"] = "base url not set"
        return result
    keys = provider_keys(pcfg)
    api_key = keys[0]["raw"] if keys else ""
    started = time.time()
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            if pcfg.get("api_format") == "anthropic":
                return await _probe_anthropic(client, base, api_key, pcfg, result, started)
            headers = {}
            if api_key:
                headers["Authorization"] = f"Bearer {api_key}"
            resp = await client.get(f"{base}/models", params={"limit": 1000}, headers=headers)
        result["latency_ms"] = int((time.time() - started) * 1000)
        if resp.status_code == 200:
            data = resp.json()
            models = [m.get("id", "") for m in (data.get("data") or data.get("models") or []) if m.get("id")]
            result["ok"] = True
            result["models"] = models
        else:
            result["error"] = f"HTTP {resp.status_code}"
    except (httpx.HTTPError, ValueError) as exc:
        result["latency_ms"] = int((time.time() - started) * 1000)
        result["error"] = str(exc)[:200]
    return result


async def _probe_anthropic(
    client: httpx.AsyncClient,
    base: str,
    api_key: str,
    pcfg: dict[str, Any],
    result: dict[str, Any],
    started: float,
) -> dict[str, Any]:
    from .runner import _anthropic_headers, _anthropic_url

    headers = _anthropic_headers(api_key or None)
    models_url = base + "/models" if base.endswith("/v1") else base + "/v1/models"
    resp = await client.get(models_url, headers=headers)
    result["latency_ms"] = int((time.time() - started) * 1000)
    if resp.status_code == 200:
        data = resp.json()
        result["ok"] = True
        result["models"] = [m.get("id", "") for m in (data.get("data") or []) if m.get("id")]
        return result
    if resp.status_code in (401, 403):
        result["error"] = f"HTTP {resp.status_code}"
        return result
    model_ids = pcfg.get("model_ids") or []
    probe_model = model_ids[0] if model_ids else "claude-3-5-haiku-20241022"
    body = {"model": probe_model, "max_tokens": 1, "messages": [{"role": "user", "content": "hi"}]}
    resp = await client.post(_anthropic_url(base), json=body, headers=headers)
    result["latency_ms"] = int((time.time() - started) * 1000)
    if resp.status_code == 200:
        result["ok"] = True
        result["models"] = list(model_ids)
        return result
    if resp.status_code in (400, 404, 405, 422):
        result["ok"] = True
        result["error"] = f"reachable, endpoint rejected probe (HTTP {resp.status_code})"
        result["models"] = list(model_ids)
        return result
    result["error"] = f"HTTP {resp.status_code}"
    return result


def catalog_for(cfg: dict[str, Any], health: dict[str, dict[str, Any]]) -> dict[str, list[str]]:
    """Model catalog per ready provider: configured IDs + discovered models."""
    catalog: dict[str, list[str]] = {}
    for pid, pcfg in cfg.get("providers", {}).items():
        ok, _reason = readiness(pcfg, (health or {}).get(pid))
        if not ok:
            continue
        ids = list(dict.fromkeys(pcfg.get("model_ids") or []))
        discovered = ((health or {}).get(pid) or {}).get("models") or []
        ids = list(dict.fromkeys(ids + discovered))
        if ids:
            catalog[pid] = ids
    return catalog


def default_provider_meta(pid: str) -> dict[str, Any]:
    return DEFAULT_PROVIDERS.get(pid, {})
