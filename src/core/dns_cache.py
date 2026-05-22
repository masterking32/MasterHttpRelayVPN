from __future__ import annotations

import time
from dataclasses import dataclass


@dataclass(slots=True)
class DnsEntry:
    families: list[tuple[int, str]]
    expires_at: float


class DnsCache:
    def __init__(self, ttl_s: float = 120.0, max_items: int = 4096):
        self.ttl_s = max(1.0, ttl_s)
        self.max_items = max(64, max_items)
        self._cache: dict[str, DnsEntry] = {}

    def get(self, host: str) -> list[tuple[int, str]] | None:
        item = self._cache.get(host)
        now = time.time()
        if not item:
            return None
        if item.expires_at <= now:
            self._cache.pop(host, None)
            return None
        return list(item.families)

    def set(self, host: str, families: list[tuple[int, str]]) -> None:
        if len(self._cache) >= self.max_items:
            # bounded memory: evict oldest inserted key
            oldest = next(iter(self._cache.keys()), None)
            if oldest is not None:
                self._cache.pop(oldest, None)
        self._cache[host] = DnsEntry(families=list(families), expires_at=time.time() + self.ttl_s)
