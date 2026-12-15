"""Rate limiting: how many requests one key may make per minute.

A sliding window: remember the times of each key's recent requests and count
those inside the last 60 seconds.

Known limit: the counts live in this process's memory. With several server
processes each keeps its own count, so the real limit is (limit x processes),
and a restart forgets everything. Before running more than one process, move
the counts to a shared store such as Redis.
"""

from __future__ import annotations

import threading
import time
from collections import deque

WINDOW_S = 60.0


class SlidingWindow:
    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()
        self._last_sweep = 0.0

    def allow(self, key: str, limit: int, now: float | None = None) -> tuple[bool, int]:
        """Record a request. Returns (allowed, seconds until the next one is allowed)."""
        now = time.monotonic() if now is None else now
        with self._lock:
            if now - self._last_sweep > 300:
                self._sweep(now)
            hits = self._hits.setdefault(key, deque())
            while hits and now - hits[0] >= WINDOW_S:
                hits.popleft()
            if len(hits) >= limit:
                return False, max(1, int(WINDOW_S - (now - hits[0])) + 1)
            hits.append(now)
            return True, 0

    def _sweep(self, now: float) -> None:
        """Forget keys that have been quiet, so memory does not grow forever."""
        self._last_sweep = now
        for key in [k for k, hits in self._hits.items() if not hits or now - hits[-1] >= WINDOW_S]:
            del self._hits[key]

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()
