"""Shared runtime state: provider health cache with background probing."""

from __future__ import annotations

import asyncio
import time
from typing import Any

from .config import load_config
from .events import events
from .providers import probe_provider

INTERVAL = 60.0


class HealthManager:
    def __init__(self) -> None:
        self.health: dict[str, dict[str, Any]] = {}
        self._task: asyncio.Task | None = None

    def start(self) -> None:
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def _loop(self) -> None:
        while True:
            try:
                await self.probe_all()
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 — keep the daemon alive
                events.add(f"health probe loop error: {exc}", level="warn")
            await asyncio.sleep(INTERVAL)

    async def probe_all(self) -> None:
        cfg = load_config()
        for pid, pcfg in cfg.get("providers", {}).items():
            if pcfg.get("kind") != "local" and not pcfg.get("keys"):
                continue
            if not pcfg.get("enabled", True):
                continue
            self.health[pid] = await self._with_last_result(pcfg, pid)

    async def probe_one(self, pid: str) -> dict[str, Any]:
        cfg = load_config()
        pcfg = (cfg.get("providers") or {}).get(pid)
        if not pcfg:
            return {"ok": False, "error": "unknown provider"}
        result = await self._with_last_result(pcfg, pid)
        self.health[pid] = result
        return result

    async def _with_last_result(self, pcfg: dict[str, Any], pid: str) -> dict[str, Any]:
        result = await probe_provider(pcfg)
        result["last_result"] = result.get("ok", False)
        return result


state = HealthManager()
