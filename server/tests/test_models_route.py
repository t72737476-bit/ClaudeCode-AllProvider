import time

from fastapi.testclient import TestClient

from pocketclaude import routes
from pocketclaude.main import app

client = TestClient(app)

NOW = time.time()


def _cfg(providers, model_default="", tiers=None):
    return {
        "tiers": tiers or {"fable": "", "opus": "", "sonnet": "", "haiku": ""},
        "model_default": model_default,
        "providers": providers,
    }


def test_pinned_default_model_listed_even_if_absent_from_discovery(monkeypatch):
    cfg = _cfg(
        {
            "xkiro": {
                "kind": "cloud",
                "enabled": True,
                "keys": [{"key": "", "status": "valid"}],
                "model_ids": [],
            }
        },
        model_default="xkiro/qwen/qwen3.7-flash:free",
    )
    health = {"xkiro": {"models": ["claude-opus-4-5"], "last_result": True, "checked_at": NOW}}
    monkeypatch.setattr(routes, "load_config", lambda: cfg)
    monkeypatch.setattr(routes.state, "health", health)

    resp = client.get("/v1/models")

    assert resp.status_code == 200
    entries = {m["id"]: m["display_name"] for m in resp.json()["data"]}
    assert "claude-pc/xkiro/qwen/qwen3.7-flash:free" in entries
    assert entries["claude-pc/xkiro/qwen/qwen3.7-flash:free"] == "xkiro/qwen/qwen3.7-flash:free"
    assert "claude-pc/xkiro/claude-opus-4-5" in entries


def test_disabled_and_keyless_providers_hidden_from_models(monkeypatch):
    cfg = _cfg(
        {
            "xkiro": {
                "kind": "cloud",
                "enabled": True,
                "keys": [{"key": "", "status": "valid"}],
                "model_ids": ["qwen/qwen3.7-flash:free"],
            },
            "groq": {
                "kind": "cloud",
                "enabled": True,
                "keys": [],
                "model_ids": ["llama-3.3-70b"],
            },
            "deepseek": {
                "kind": "cloud",
                "enabled": False,
                "keys": [{"key": "", "status": "valid"}],
                "model_ids": ["deepseek-chat"],
            },
        }
    )
    monkeypatch.setattr(routes, "load_config", lambda: cfg)
    monkeypatch.setattr(routes.state, "health", {"xkiro": {"models": [], "last_result": True, "checked_at": NOW}})

    resp = client.get("/v1/models")

    ids = [m["id"] for m in resp.json()["data"]]
    assert ids == ["claude-pc/xkiro/qwen/qwen3.7-flash:free"]


def test_tier_model_listed_when_provider_ready(monkeypatch):
    cfg = _cfg(
        {
            "xkiro": {
                "kind": "cloud",
                "enabled": True,
                "keys": [{"key": "", "status": "valid"}],
                "model_ids": [],
            }
        },
        tiers={"fable": "", "opus": "xkiro/qwen/qwen3.7-flash:free", "sonnet": "", "haiku": ""},
    )
    monkeypatch.setattr(routes, "load_config", lambda: cfg)
    monkeypatch.setattr(routes.state, "health", {"xkiro": {"models": [], "last_result": True, "checked_at": NOW}})

    resp = client.get("/v1/models")

    ids = [m["id"] for m in resp.json()["data"]]
    assert "claude-pc/xkiro/qwen/qwen3.7-flash:free" in ids
