"""Bearer-token auth for the proxy and admin APIs."""

from __future__ import annotations

from fastapi import HTTPException, Request

from .config import load_config
from .secrets import decrypt


def _bearer(request: Request) -> str:
    header = request.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        return header[7:].strip()
    return request.headers.get("x-api-key", "").strip()


async def require_proxy_auth(request: Request) -> None:
    cfg = load_config()
    token = decrypt(cfg.get("proxy_auth_token", ""))
    if not token:
        return
    if _bearer(request) != token:
        raise HTTPException(status_code=401, detail="Invalid proxy auth token")


async def require_admin_auth(request: Request) -> None:
    cfg = load_config()
    token = decrypt(cfg.get("admin_token", ""))
    if not token:
        return
    supplied = _bearer(request) or request.query_params.get("t", "")
    if supplied != token:
        raise HTTPException(status_code=401, detail="Invalid admin token")
