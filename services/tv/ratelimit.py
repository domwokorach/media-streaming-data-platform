"""In-process rate limiters.

Per-instance state: on serverless platforms each instance counts separately, so this is
best-effort abuse protection. Put a shared limiter (e.g. Cloud Armor) in front for strict limits.
"""
import threading
import time
from collections import defaultdict, deque


class SlidingWindowLimiter:
    """Allow at most `limit` hits per `window` seconds per key."""

    def __init__(self, limit: int, window: float = 60.0, clock=time.monotonic):
        self.limit, self.window, self.clock = limit, window, clock
        self._hits: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str) -> tuple[bool, int]:
        """Return (allowed, retry_after_seconds)."""
        now = self.clock()
        with self._lock:
            hits = self._hits[key]
            while hits and now - hits[0] >= self.window:
                hits.popleft()
            if len(hits) >= self.limit:
                return False, max(1, int(self.window - (now - hits[0])) + 1)
            hits.append(now)
            if len(self._hits) > 10_000:  # bound memory under key churn
                for k in [k for k, v in self._hits.items() if not v][:1000]:
                    self._hits.pop(k, None)
            return True, 0


class UpstreamThrottle:
    """Blocks callers so outgoing requests stay within `limit` per `window` seconds."""

    def __init__(self, limit: int, window: float = 10.0, clock=time.monotonic, sleep=time.sleep):
        self.limit, self.window, self.clock, self.sleep = limit, window, clock, sleep
        self._stamps: deque = deque()
        self._lock = threading.Lock()
        self._blocked_until = 0.0

    def cooldown(self, seconds: float) -> None:
        """Pause every caller (not just the one that was rate limited) after an upstream 429."""
        with self._lock:
            self._blocked_until = max(self._blocked_until, self.clock() + max(0.0, seconds))

    def acquire(self) -> float:
        waited = 0.0
        while True:
            with self._lock:
                now = self.clock()
                if now < self._blocked_until:
                    delay = self._blocked_until - now
                else:
                    while self._stamps and now - self._stamps[0] >= self.window:
                        self._stamps.popleft()
                    if len(self._stamps) < self.limit:
                        self._stamps.append(now)
                        return waited
                    delay = self.window - (now - self._stamps[0])
            self.sleep(delay)
            waited += delay
