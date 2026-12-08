"""Per-provider/per-model usage aggregation with atomic, debounced persistence."""

from __future__ import annotations

import json
import os
import tempfile
import threading
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

from .config import config_dir


def _today() -> str:
    return time.strftime("%Y-%m-%d", time.localtime())


class UsageStore:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._days: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
        self._dirty = False
        self._last_flush = 0.0
        self._load()

    @property
    def path(self) -> Path:
        return config_dir() / "usage.json"

    def _load(self) -> None:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                self._days.update(data.get("days", {}))
        except (OSError, json.JSONDecodeError):
            pass

    def record(
        self,
        provider: str,
        model: str,
        *,
        ok: bool = True,
        rate_limited: bool = False,
        input_tokens: int = 0,
        output_tokens: int = 0,
    ) -> None:
        with self._lock:
            day = self._days.setdefault(_today(), {})
            entry = day.setdefault(
                provider,
                {
                    "requests": 0,
                    "errors": 0,
                    "rate_limited": 0,
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "models": {},
                },
            )
            entry["requests"] += 1
            if rate_limited:
                entry["rate_limited"] += 1
            elif not ok:
                entry["errors"] += 1
            entry["input_tokens"] += int(input_tokens or 0)
            entry["output_tokens"] += int(output_tokens or 0)
            models = entry.setdefault("models", {})
            mentry = models.setdefault(
                model,
                {"requests": 0, "input_tokens": 0, "output_tokens": 0},
            )
            mentry["requests"] += 1
            mentry["input_tokens"] += int(input_tokens or 0)
            mentry["output_tokens"] += int(output_tokens or 0)
            self._dirty = True

    def maybe_flush(self, interval: float = 5.0) -> None:
        with self._lock:
            if not self._dirty or (time.time() - self._last_flush) < interval:
                return
            self._dirty = False
            self._last_flush = time.time()
        self._write()

    def flush(self) -> None:
        with self._lock:
            self._dirty = False
            self._last_flush = time.time()
        self._write()

    def _write(self) -> None:
        path = self.path
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".usage-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump({"days": self._days}, handle, indent=2, ensure_ascii=False)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp, path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    def snapshot(self, days: int | None = None) -> dict[str, Any]:
        with self._lock:
            keys = sorted(self._days.keys(), reverse=True)
            if days is not None:
                keys = keys[:days]
            return {"days": {k: self._days[k] for k in keys}}


usage = UsageStore()
