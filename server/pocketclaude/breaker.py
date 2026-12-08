"""Per-provider circuit breaker: consecutive failures open a cooldown."""

from __future__ import annotations

import threading
import time
from typing import Any


class Breaker:
    FAILURE_THRESHOLD = 5
    BASE_COOLDOWN = 300.0
    MAX_COOLDOWN = 3600.0

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._state: dict[str, dict[str, Any]] = {}

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            out = {}
            now = time.time()
            for pid, st in self._state.items():
                open_until = st.get("open_until", 0.0)
                out[pid] = {
                    "consecutive_failures": st.get("consecutive_failures", 0),
                    "open": open_until > now,
                    "open_until": max(open_until, 0.0),
                    "cooldown_s": st.get("cooldown", 0.0),
                }
            return out

    def _entry(self, pid: str) -> dict[str, Any]:
        return self._state.setdefault(
            pid, {"consecutive_failures": 0, "open_until": 0.0, "cooldown": 0.0, "opens": 0}
        )

    def record_success(self, pid: str) -> None:
        with self._lock:
            self._entry(pid)["consecutive_failures"] = 0
            self._entry(pid)["open_until"] = 0.0

    def record_failure(self, pid: str) -> None:
        with self._lock:
            entry = self._entry(pid)
            entry["consecutive_failures"] += 1
            if entry["consecutive_failures"] >= self.FAILURE_THRESHOLD:
                entry["opens"] = entry.get("opens", 0) + 1
                cooldown = min(self.BASE_COOLDOWN * (2 ** (entry["opens"] - 1)), self.MAX_COOLDOWN)
                entry["cooldown"] = cooldown
                entry["open_until"] = time.time() + cooldown

    def is_open(self, pid: str) -> bool:
        with self._lock:
            entry = self._state.get(pid)
            if not entry:
                return False
            return entry.get("open_until", 0.0) > time.time()

    def remaining(self, pid: str) -> float:
        with self._lock:
            entry = self._state.get(pid)
            if not entry:
                return 0.0
            return max(0.0, entry.get("open_until", 0.0) - time.time())


breaker = Breaker()
