"""
Minimal thread-safe TTL cache for expensive read endpoints
(e.g., dashboard aggregates, dependency graph, global SHAP importance).

EXPLORE / EXTEND:
- In a multi-worker production deployment, replace this in-process cache
  with Redis so all API workers share invalidation events.
"""

import threading
import time
from typing import Any, Optional


class TTLCache:
    def __init__(self, default_ttl_seconds: int = 60) -> None:
        self._store: dict[str, tuple[float, Any]] = {}
        self._lock = threading.Lock()
        self._default_ttl = default_ttl_seconds

    def get(self, key: str) -> Optional[Any]:
        with self._lock:
            entry = self._store.get(key)
            if not entry:
                return None
            expires_at, value = entry
            if time.monotonic() > expires_at:
                del self._store[key]
                return None
            return value

    def set(self, key: str, value: Any, ttl_seconds: Optional[int] = None) -> None:
        ttl = ttl_seconds if ttl_seconds is not None else self._default_ttl
        with self._lock:
            self._store[key] = (time.monotonic() + ttl, value)

    def invalidate(self, prefix: Optional[str] = None) -> None:
        with self._lock:
            if prefix is None:
                self._store.clear()
                return
            for key in list(self._store.keys()):
                if key.startswith(prefix):
                    del self._store[key]


app_cache = TTLCache(default_ttl_seconds=45)
