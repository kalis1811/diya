"""Small in-process sliding-window limits for expensive agent endpoints."""
from __future__ import annotations

from collections import defaultdict, deque
from threading import Lock
import time


class RateLimitExceeded(RuntimeError):
    def __init__(self, retry_after: int):
        super().__init__("agent request rate limit exceeded")
        self.retry_after = max(1, retry_after)


class AgentRateLimiter:
    def __init__(self):
        self._events: dict[tuple[str, str], deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def check(self, owner_id: str, operation: str, *, limit: int, window_seconds: int = 60,
              now: float | None = None) -> None:
        if limit < 1 or window_seconds < 1:
            raise ValueError("rate limit and window must be positive")
        timestamp = time.monotonic() if now is None else now
        key = (owner_id, operation)
        with self._lock:
            events = self._events[key]
            cutoff = timestamp - window_seconds
            while events and events[0] <= cutoff:
                events.popleft()
            if len(events) >= limit:
                raise RateLimitExceeded(int(window_seconds - (timestamp - events[0])))
            events.append(timestamp)
