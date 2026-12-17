"""Small thread-safe TTL cache for responses."""
import threading
import time
from typing import Any


class TTLCache:
    def __init__(self, ttl: float, clock=time.monotonic, max_items: int = 512):
        self.ttl, self.clock, self.max_items = ttl, clock, max_items
        self._data: dict[str, tuple[float, Any]] = {}
        self._lock = threading.Lock()
        self.hits = self.misses = 0

    def get(self, key: str) -> Any | None:
        with self._lock:
            item = self._data.get(key)
            if item and self.clock() - item[0] < self.ttl:
                self.hits += 1
                return item[1]
            self.misses += 1
            return None

    def get_stale(self, key: str) -> Any | None:
        """Return a value even if expired (used when upstream is failing)."""
        with self._lock:
            item = self._data.get(key)
            return item[1] if item else None

    def set(self, key: str, value: Any) -> None:
        with self._lock:
            if len(self._data) >= self.max_items:
                oldest = min(self._data, key=lambda k: self._data[k][0])
                self._data.pop(oldest, None)
            self._data[key] = (self.clock(), value)

    def clear(self) -> None:
        with self._lock:
            self._data.clear()
