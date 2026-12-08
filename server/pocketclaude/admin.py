"""Admin API: config, provider keys, custom providers, usage, events."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request

from .auth import require_admin_auth
from .breaker import breaker
from .config import bump_version, load_config, save_config
from .events import events
from .providers import provider_logo, readiness
from .secrets import decrypt, encrypt, mask
from .state import state
from .usage import usage

router = APIRouter(prefix="/admin/api")

VERSION_SCHEMA = 1


def _provider_view(cfg: dict[str, Any], pid: str, pcfg: dict[str, Any]) -> dict[str, Any]:
    health = state.health.get(pid) or {}
    ok, reason = readiness(pcfg, health)
    keys_view = []
    for entry in pcfg.get("keys", []):
        keys_view.append(
            {
                "masked": mask(entry.get("key", "")),
                "status": entry.get("status", "untested"),
                "error": entry.get("error", ""),
            }
        )
    models = list(dict.fromkeys((pcfg.get("model_ids") or []) + (health.get("models") or [])))
    return {
        "id": pid,
        "kind": pcfg.get("kind", "cloud"),
        "label": pcfg.get("label", pid),
        "base_url": pcfg.get("base_url", ""),
        "api_format": pcfg.get("api_format", "openai"),
        "enabled": pcfg.get("enabled", True),
        "signup_url": pcfg.get("signup_url", ""),
        "color": pcfg.get("color", "#FF6A00"),
        "notes": pcfg.get("notes", ""),
        "custom": pcfg.get("custom", False),
        "logo": provider_logo(pid, pcfg),
        "ready": ok,
        "ready_reason": reason,
        "keys": keys_view,
        "models": models,
        "health": {
            "ok": health.get("ok"),
            "error": health.get("error", ""),
            "latency_ms": health.get("latency_ms", 0),
            "checked_at": health.get("checked_at", 0),
        },
        "breaker": breaker.snapshot().get(pid, {}),
    }


def _config_view(cfg: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema": VERSION_SCHEMA,
        "config_version": cfg.get("config_version", 1),
        "port": cfg.get("port", 8082),
        "host": cfg.get("host", "127.0.0.1"),
        "proxy_auth_enabled": bool(cfg.get("proxy_auth_token")),
        "admin_auth_enabled": bool(cfg.get("admin_token")),
        "model_default": cfg.get("model_default", ""),
        "tiers": cfg.get("tiers", {}),
        "fallbacks": cfg.get("fallbacks", []),
        "providers": {
            pid: _provider_view(cfg, pid, pcfg)
            for pid, pcfg in cfg.get("providers", {}).items()
        },
    }


@router.get("/config")
async def get_config(request: Request) -> dict[str, Any]:
    await require_admin_auth(request)
    return _config_view(load_config())


@router.put("/config")
async def put_config(request: Request) -> dict[str, Any]:
    await require_admin_auth(request)
    incoming = await request.json()
    cfg = load_config()
    expected = incoming.get("expected_config_version")
    if expected is not None and int(expected) != int(cfg.get("config_version", 1)):
        raise HTTPException(status_code=409, detail="Config changed elsewhere; reload and retry.")
    editable = (
        "model_default",
        "tiers",
        "fallbacks",
        "port",
        "host",
    )
    for key in editable:
        if key in incoming:
            cfg[key] = incoming[key]
    if "proxy_auth_token" in incoming:
        raw = incoming["proxy_auth_token"]
        cfg["proxy_auth_token"] = encrypt(raw) if raw else ""
    if "admin_token" in incoming:
        raw = incoming["admin_token"]
        cfg["admin_token"] = encrypt(raw) if raw else ""
    bump_version(cfg)
    save_config(cfg)
    events.add("config updated from Admin UI")
    return _config_view(load_config())


@router.post("/providers/{pid}/keys")
async def add_key(pid: str, request: Request) -> dict[str, Any]:
    await require_admin_auth(request)
    body = await request.json()
    api_key = str(body.get("key", "")).strip()
    if not api_key:
        raise HTTPException(status_code=400, detail="Key is empty")
    validate = bool(body.get("validate", True))
    cfg = load_config()
    pcfg = (cfg.get("providers") or {}).get(pid)
    if not pcfg:
        raise HTTPException(status_code=404, detail="Unknown provider")
    status, error = "untested", ""
    if validate:
        from .providers import probe_provider

        test_cfg = dict(pcfg)
        test_cfg["keys"] = [{"key": encrypt(api_key), "status": "untested"}]
        result = await probe_provider(test_cfg)
        status = "valid" if result["ok"] else "invalid"
        error = result.get("error", "")
        if result["ok"]:
            existing = set(pcfg.get("model_ids") or [])
            pcfg["model_ids"] = sorted(existing | set(result.get("models") or []))
            state.health[pid] = result
    pcfg.setdefault("keys", []).append({"key": encrypt(api_key), "status": status, "error": error})
    if not cfg.get("model_default"):
        models = pcfg.get("model_ids") or []
        if models:
            cfg["model_default"] = f"{pid}/{models[0]}"
    bump_version(cfg)
    save_config(cfg)
    events.add(f"key added to {pid}: {status}" + (f" ({error[:80]})" if error else ""),
               level="info" if status == "valid" else "warn")
    return {"status": status, "error": error, "masked": mask(encrypt(api_key)), "config": _config_view(load_config())}


@router.delete("/providers/{pid}/keys/{index}")
async def delete_key(pid: str, index: int, request: Request) -> dict[str, Any]:
    await require_admin_auth(request)
    cfg = load_config()
    pcfg = (cfg.get("providers") or {}).get(pid)
    if not pcfg:
        raise HTTPException(status_code=404, detail="Unknown provider")
    keys = pcfg.get("keys", [])
    if index < 0 or index >= len(keys):
        raise HTTPException(status_code=404, detail="Key index out of range")
    keys.pop(index)
    bump_version(cfg)
    save_config(cfg)
    events.add(f"key removed from {pid}")
    return _config_view(load_config())


@router.post("/providers/{pid}/toggle")
async def toggle_provider(pid: str, request: Request) -> dict[str, Any]:
    await require_admin_auth(request)
    cfg = load_config()
    pcfg = (cfg.get("providers") or {}).get(pid)
    if not pcfg:
        raise HTTPException(status_code=404, detail="Unknown provider")
    body = await request.json()
    pcfg["enabled"] = bool(body.get("enabled", not pcfg.get("enabled", True)))
    bump_version(cfg)
    save_config(cfg)
    events.add(f"{pid} {'enabled' if pcfg['enabled'] else 'disabled'} by admin")
    return _config_view(load_config())


@router.post("/providers/{pid}/test")
async def test_provider(pid: str, request: Request) -> dict[str, Any]:
    await require_admin_auth(request)
    result = await state.probe_one(pid)
    if result.get("ok") and result.get("models"):
        cfg = load_config()
        pcfg = (cfg.get("providers") or {}).get(pid)
        if pcfg is not None:
            existing = set(pcfg.get("model_ids") or [])
            pcfg["model_ids"] = sorted(existing | set(result["models"]))
            bump_version(cfg)
            save_config(cfg)
    return result


@router.post("/providers/custom")
async def add_custom_provider(request: Request) -> dict[str, Any]:
    await require_admin_auth(request)
    body = await request.json()
    pid = str(body.get("id", "")).strip().lower().replace(" ", "_")
    label = str(body.get("label", "")).strip()
    base_url = str(body.get("base_url", "")).strip().rstrip("/")
    api_format = body.get("api_format", "openai")
    if not pid or not base_url or not label:
        raise HTTPException(status_code=400, detail="id, label, and base_url are required")
    if api_format not in ("openai", "anthropic"):
        raise HTTPException(status_code=400, detail="api_format must be openai or anthropic")
    cfg = load_config()
    if pid in cfg.get("providers", {}):
        raise HTTPException(status_code=409, detail=f"Provider id '{pid}' already exists")
    keys = []
    for raw in body.get("keys", []) or []:
        if str(raw).strip():
            keys.append({"key": encrypt(str(raw).strip()), "status": "untested", "error": ""})
    cfg["providers"][pid] = {
        "kind": "custom",
        "label": label,
        "base_url": base_url,
        "api_format": api_format,
        "enabled": True,
        "keys": keys,
        "model_ids": list(body.get("model_ids") or []),
        "signup_url": str(body.get("signup_url", "")),
        "color": str(body.get("color", "#FF6A00")),
        "notes": "Custom provider",
        "custom": True,
    }
    bump_version(cfg)
    save_config(cfg)
    events.add(f"custom provider added: {label} ({base_url})")
    return _config_view(load_config())


@router.delete("/providers/{pid}")
async def delete_custom_provider(pid: str, request: Request) -> dict[str, Any]:
    await require_admin_auth(request)
    cfg = load_config()
    pcfg = (cfg.get("providers") or {}).get(pid)
    if not pcfg or not pcfg.get("custom"):
        raise HTTPException(status_code=404, detail="Custom provider not found")
    del cfg["providers"][pid]
    if cfg.get("model_default", "").startswith(f"{pid}/"):
        cfg["model_default"] = ""
    cfg["fallbacks"] = [f for f in cfg.get("fallbacks", []) if not str(f).startswith(f"{pid}/")]
    bump_version(cfg)
    save_config(cfg)
    events.add(f"custom provider removed: {pid}")
    return _config_view(load_config())


@router.get("/status")
async def status(request: Request) -> dict[str, Any]:
    await require_admin_auth(request)
    cfg = load_config()
    from . import __version__

    return {
        "version": __version__,
        "config_version": cfg.get("config_version", 1),
        "breakers": breaker.snapshot(),
        "providers": {
            pid: {"ready": readiness(pcfg, state.health.get(pid))[0],
                  "reason": readiness(pcfg, state.health.get(pid))[1]}
            for pid, pcfg in cfg.get("providers", {}).items()
        },
    }


@router.get("/usage")
async def get_usage(request: Request, days: int = 7) -> dict[str, Any]:
    await require_admin_auth(request)
    usage.flush()
    return usage.snapshot(days=days)


@router.get("/events")
async def get_events(request: Request, limit: int = 200) -> dict[str, Any]:
    await require_admin_auth(request)
    return {"events": events.tail(limit)}


@router.post("/usage/flush")
async def flush_usage(request: Request) -> dict[str, Any]:
    await require_admin_auth(request)
    usage.flush()
    return {"ok": True}
