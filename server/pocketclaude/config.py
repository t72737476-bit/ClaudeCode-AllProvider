"""Local config storage with atomic writes, versioning, and key obfuscation."""

from __future__ import annotations

import base64
import copy
import json
import os
import tempfile
from pathlib import Path
from typing import Any

CONFIG_DIR_ENV = "POCKETCLAUDE_HOME"

DEFAULT_PROVIDERS: dict[str, dict[str, Any]] = {
    "nvidia_nim": {
        "kind": "cloud",
        "label": "NVIDIA NIM",
        "base_url": "https://integrate.api.nvidia.com/v1",
        "api_format": "openai",
        "signup_url": "https://build.nvidia.com/settings/api-keys",
        "color": "#76B900",
        "notes": "Free tier, about 40 req/min. Great default.",
    },
    "open_router": {
        "kind": "cloud",
        "label": "OpenRouter",
        "base_url": "https://openrouter.ai/api/v1",
        "api_format": "openai",
        "signup_url": "https://openrouter.ai/keys",
        "color": "#8B5CF6",
        "notes": "Hundreds of models, free ':free' variants with daily limits.",
    },
    "deepseek": {
        "kind": "cloud",
        "label": "DeepSeek",
        "base_url": "https://api.deepseek.com/v1",
        "api_format": "openai",
        "signup_url": "https://platform.deepseek.com/api_keys",
        "color": "#4D6BFE",
        "notes": "Paid, pay-as-you-go. Fast and stable.",
    },
    "groq": {
        "kind": "cloud",
        "label": "Groq",
        "base_url": "https://api.groq.com/openai/v1",
        "api_format": "openai",
        "signup_url": "https://console.groq.com/keys",
        "color": "#F55036",
        "notes": "Free tier with RPM/daily limits. Very fast inference.",
    },
    "cerebras": {
        "kind": "cloud",
        "label": "Cerebras",
        "base_url": "https://api.cerebras.ai/v1",
        "api_format": "openai",
        "signup_url": "https://cloud.cerebras.ai/",
        "color": "#F0552D",
        "notes": "Free daily quota. Very fast inference.",
    },
    "ollama": {
        "kind": "local",
        "label": "Ollama",
        "base_url": "http://127.0.0.1:11434/v1",
        "api_format": "openai",
        "signup_url": "",
        "color": "#E5E5E5",
        "notes": "Local, free, offline. Run `ollama serve` first.",
    },
    "lmstudio": {
        "kind": "local",
        "label": "LM Studio",
        "base_url": "http://127.0.0.1:1234/v1",
        "api_format": "openai",
        "signup_url": "",
        "color": "#D97757",
        "notes": "Local, free, offline. Start the LM Studio server first.",
    },
}

TIER_KEYS = ("fable", "opus", "sonnet", "haiku")


def config_dir() -> Path:
    override = os.environ.get(CONFIG_DIR_ENV)
    if override:
        return Path(override).expanduser()
    return Path.home() / ".claude-proxy"


def config_path() -> Path:
    return config_dir() / "config.json"


def default_config() -> dict[str, Any]:
    providers: dict[str, dict[str, Any]] = {}
    for pid, meta in DEFAULT_PROVIDERS.items():
        providers[pid] = {
            "kind": meta["kind"],
            "label": meta["label"],
            "base_url": meta["base_url"],
            "api_format": meta["api_format"],
            "enabled": True,
            "keys": [],
            "model_ids": [],
            "signup_url": meta.get("signup_url", ""),
            "color": meta.get("color", "#FF6A00"),
            "notes": meta.get("notes", ""),
            "custom": False,
        }
    return {
        "schema": 1,
        "config_version": 1,
        "port": 8082,
        "host": "127.0.0.1",
        "proxy_auth_token": "",
        "admin_token": "",
        "model_default": "",
        "tiers": {tier: "" for tier in TIER_KEYS},
        "fallbacks": [],
        "providers": providers,
    }


def load_config() -> dict[str, Any]:
    cfg = default_config()
    path = config_path()
    if path.exists():
        try:
            stored = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            stored = {}
        cfg = _merge(cfg, stored)
    _ensure_new_providers(cfg)
    return cfg


def _merge(base: dict[str, Any], stored: dict[str, Any]) -> dict[str, Any]:
    merged = copy.deepcopy(base)
    for key, value in stored.items():
        if key == "providers" and isinstance(value, dict):
            for pid, pcfg in value.items():
                if pid in merged["providers"] and isinstance(pcfg, dict):
                    merged["providers"][pid].update(pcfg)
                else:
                    merged["providers"][pid] = pcfg
        elif key == "tiers" and isinstance(value, dict):
            merged["tiers"].update({k: v for k, v in value.items() if k in TIER_KEYS})
        else:
            merged[key] = value
    return merged


def _ensure_new_providers(cfg: dict[str, Any]) -> None:
    for pid, meta in DEFAULT_PROVIDERS.items():
        if pid not in cfg.get("providers", {}):
            cfg["providers"][pid] = {
                "kind": meta["kind"],
                "label": meta["label"],
                "base_url": meta["base_url"],
                "api_format": meta["api_format"],
                "enabled": True,
                "keys": [],
                "model_ids": [],
                "signup_url": meta.get("signup_url", ""),
                "color": meta.get("color", "#FF6A00"),
                "notes": meta.get("notes", ""),
                "custom": False,
            }


def save_config(cfg: dict[str, Any]) -> None:
    cfg["config_version"] = int(cfg.get("config_version", 1)) + 1
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".config-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(cfg, handle, indent=2, ensure_ascii=False)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def bump_version(cfg: dict[str, Any]) -> int:
    cfg["config_version"] = int(cfg.get("config_version", 1)) + 1
    return cfg["config_version"]
