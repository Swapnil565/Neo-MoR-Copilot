"""
Layer 9: Lightweight in-memory TTL cache for market snapshots and options chains.
Redis is intentionally deferred until horizontal multi-instance scaling is needed.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Optional


@dataclass
class _CacheEntry:
    value: Any
    expires_at: float
    created_at: float


class InMemoryTtlCache:
    def __init__(self, max_entries: int = 250) -> None:
        self._store: dict[str, _CacheEntry] = {}
        self._max_entries = max(1, max_entries)
        self._hits = 0
        self._misses = 0
        self._evictions = 0

    def get(self, key: str) -> Optional[Any]:
        entry = self._store.get(key)
        if entry is None:
            self._misses += 1
            return None
        if time.time() >= entry.expires_at:
            del self._store[key]
            self._evictions += 1
            self._misses += 1
            return None
        self._hits += 1
        return entry.value

    def set(self, key: str, value: Any, ttl_seconds: float) -> None:
        if len(self._store) >= self._max_entries and key not in self._store:
            oldest_key = next(iter(self._store), None)
            if oldest_key is not None:
                del self._store[oldest_key]
                self._evictions += 1
        now = time.time()
        self._store[key] = _CacheEntry(
            value=value,
            created_at=now,
            expires_at=now + max(1.0, float(ttl_seconds)),
        )

    def clear(self) -> None:
        self._store.clear()

    def get_stats(self) -> dict[str, Any]:
        now = time.time()
        expired_keys = [k for k, v in self._store.items() if now >= v.expires_at]
        for k in expired_keys:
            del self._store[k]
            self._evictions += 1
        total = self._hits + self._misses
        hit_rate = round((self._hits / total) * 1000.0) / 10.0 if total > 0 else 0.0
        return {
            "entries": len(self._store),
            "hits": self._hits,
            "misses": self._misses,
            "evictions": self._evictions,
            "hit_rate_pct": hit_rate,
        }


app_cache = InMemoryTtlCache(250)
