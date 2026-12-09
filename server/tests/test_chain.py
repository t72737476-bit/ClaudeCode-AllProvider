import time

from pocketclaude.breaker import Breaker
from pocketclaude.upstream import build_chain, resolve_tier


def _cfg():
    return {
        "model_default": "deepseek/deepseek-chat",
        "tiers": {"opus": "deepseek/deepseek-reasoner", "sonnet": "", "haiku": "", "fable": ""},
        "fallbacks": ["open_router/deepseek-r1:free", "ollama/llama3.1", "qwen_cloud/qwen-max"],
        "providers": {
            "deepseek": {"kind": "cloud", "enabled": True, "base_url": "https://api.deepseek.com/v1",
                         "keys": [{"key": "enc:abc", "status": "valid"}]},
            "open_router": {"kind": "cloud", "enabled": True, "base_url": "https://openrouter.ai/api/v1",
                            "keys": [{"key": "enc:def", "status": "valid"}]},
            "ollama": {"kind": "local", "enabled": True, "base_url": "http://127.0.0.1:11434/v1", "keys": []},
            "qwen_cloud": {"kind": "cloud", "enabled": True, "base_url": "https://x/v1", "keys": []},
        },
    }


def test_resolve_tier_maps_by_name():
    cfg = _cfg()
    assert resolve_tier({"model": "claude-opus-4-1"}, cfg) == "deepseek/deepseek-reasoner"
    assert resolve_tier({"model": "claude-sonnet-4-5"}, cfg) == "deepseek/deepseek-chat"
    assert resolve_tier({"model": "deepseek/deepseek-chat"}, cfg) == "deepseek/deepseek-chat"


def test_resolve_tier_strips_gateway_alias():
    cfg = _cfg()
    assert (
        resolve_tier({"model": "claude-pc/open_router/deepseek-r1:free"}, cfg)
        == "open_router/deepseek-r1:free"
    )
    assert (
        resolve_tier({"model": "claude-pc/deepseek/deepseek-chat"}, cfg)
        == "deepseek/deepseek-chat"
    )


def test_chain_skips_provider_without_key():
    chain = build_chain(_cfg(), "deepseek/deepseek-chat", {})
    ids = [(e.provider_id, e.skipped) for e in chain]
    assert ("deepseek", "") in ids
    assert ("open_router", "") in ids
    assert ("ollama", "") in ids
    # qwen_cloud has no keys -> skipped without an attempt entry
    qwen = [e for e in chain if e.provider_id == "qwen_cloud"]
    assert qwen and qwen[0].skipped == "no api key"


def test_chain_skips_disabled_provider():
    cfg = _cfg()
    cfg["providers"]["open_router"]["enabled"] = False
    chain = build_chain(cfg, "deepseek/deepseek-chat", {})
    or_entry = [e for e in chain if e.provider_id == "open_router"]
    assert or_entry and or_entry[0].skipped == "disabled"


def test_chain_skips_unreachable_local():
    cfg = _cfg()
    health = {"ollama": {"last_result": False, "checked_at": time.time()}}
    chain = build_chain(cfg, "deepseek/deepseek-chat", health)
    ollama = [e for e in chain if e.provider_id == "ollama"]
    assert ollama and ollama[0].skipped == "server unreachable"


def test_chain_dedupes_primary_and_fallback():
    cfg = _cfg()
    cfg["fallbacks"] = ["deepseek/deepseek-chat"]
    chain = build_chain(cfg, "deepseek/deepseek-chat", {})
    assert len([e for e in chain if e.provider_id == "deepseek"]) == 1


def test_breaker_opens_after_threshold():
    b = Breaker()
    for _ in range(5):
        b.record_failure("p")
    assert b.is_open("p")
    assert b.remaining("p") > 0
    b.record_success("p")
    assert not b.is_open("p")
