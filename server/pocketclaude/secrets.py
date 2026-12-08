"""Lightweight obfuscation for provider keys at rest (not cryptographic)."""

from __future__ import annotations

import base64
import os
from pathlib import Path

PREFIX = "enc:"


def _salt() -> bytes:
    path = Path.home() / ".claude-proxy" / ".salt"
    try:
        if path.exists():
            data = path.read_bytes()
            if data:
                return data
        path.parent.mkdir(parents=True, exist_ok=True)
        data = os.urandom(32)
        path.write_bytes(data)
        try:
            path.chmod(0o600)
        except OSError:
            pass
        return data
    except OSError:
        return b"pocketclaude-fallback-salt"


def encrypt(value: str) -> str:
    if not value or value.startswith(PREFIX):
        return value
    raw = value.encode("utf-8")
    salt = _salt()
    xored = bytes(b ^ salt[i % len(salt)] for i, b in enumerate(raw))
    return PREFIX + base64.urlsafe_b64encode(xored).decode("ascii")


def decrypt(value: str) -> str:
    if not value.startswith(PREFIX):
        return value
    try:
        salt = _salt()
        raw = base64.urlsafe_b64decode(value[len(PREFIX):].encode("ascii"))
        return bytes(b ^ salt[i % len(salt)] for i, b in enumerate(raw)).decode("utf-8")
    except Exception:
        return ""


def mask(value: str) -> str:
    if not value:
        return ""
    if value.startswith(PREFIX):
        value = decrypt(value)
    if len(value) <= 10:
        return value[:2] + "…" + value[-2:] if len(value) > 4 else "…"
    return value[:6] + "…" + value[-4:]
