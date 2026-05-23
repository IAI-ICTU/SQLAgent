from __future__ import annotations

import time
from collections import deque
from threading import Lock

from src.core.configs import config


class _SlidingWindow:
    def __init__(self, capacity: int, window_seconds: int) -> None:
        self.capacity = capacity
        self.window_seconds = window_seconds
        self._buckets: dict[str, deque[float]] = {}
        self._lock = Lock()

    def hit(self, key: str) -> bool:
        """Return True when the request is allowed."""
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            q = self._buckets.setdefault(key, deque())
            while q and q[0] < cutoff:
                q.popleft()
            if len(q) >= self.capacity:
                return False
            q.append(now)
            return True


login_limiter = _SlidingWindow(config.AUTH_LOGIN_RATE_PER_MINUTE, 60)
register_limiter = _SlidingWindow(config.AUTH_REGISTER_RATE_PER_HOUR, 3600)
