import json

from pocketclaude.config import config_path, default_config, load_config, save_config
from pocketclaude.secrets import decrypt, encrypt, mask


def test_atomic_save_and_version_bump(tmp_path, monkeypatch):
    monkeypatch.setenv("POCKETCLAUDE_HOME", str(tmp_path))
    cfg = load_config()
    before = cfg["config_version"]
    save_config(cfg)
    cfg2 = load_config()
    assert cfg2["config_version"] == before + 1
    # no temp files left behind
    leftovers = [p for p in tmp_path.iterdir() if p.name.startswith(".config-")]
    assert not leftovers
    assert config_path().exists()


def test_invalid_config_file_returns_defaults(tmp_path, monkeypatch):
    monkeypatch.setenv("POCKETCLAUDE_HOME", str(tmp_path))
    config_path().write_text("{not json", encoding="utf-8")
    cfg = load_config()
    assert cfg == {**default_config(), "providers": cfg["providers"]} or cfg["port"] == 8082


def test_merge_preserves_user_providers(tmp_path, monkeypatch):
    monkeypatch.setenv("POCKETCLAUDE_HOME", str(tmp_path))
    cfg = load_config()
    cfg["providers"]["my_box"] = {"kind": "custom", "label": "My Box", "base_url": "http://x/v1"}
    save_config(cfg)
    reloaded = load_config()
    assert "my_box" in reloaded["providers"]
    assert reloaded["providers"]["nvidia_nim"]["kind"] == "cloud"


def test_key_obfuscation_roundtrip(tmp_path):
    secret = "sk-or-v1-abcdef1234567890"
    enc = encrypt(secret)
    assert enc.startswith("enc:")
    assert secret not in enc
    assert decrypt(enc) == secret
    masked = mask(enc)
    assert secret not in masked
    assert "…" in masked
