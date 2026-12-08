"""In-memory event log for the Admin UI."""

from __future__ import annotations

import threading
import time
from collections import deque
from typing import Any

_MAX_EVENTS = 500


class EventLog:
    def __init__(self) -> None:
        self._events: deque[dict[str, Any]] = deque(maxlen=_MAX_EVENTS)
        self._lock = threading.Lock()

    def add(self, message: str, level: str = "info", **fields: Any) -> None:
        entry = {"ts": time.time(), "level": level, "msg": message, **fields}
        with self._lock:
            self._events.appendleft(entry)

    def tail(self, limit: int = 200) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._events)[:limit]


events = EventLog()
