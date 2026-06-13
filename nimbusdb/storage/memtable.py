"""
Memtable
========
An in-memory, sorted (by key) structure that holds the most recent writes.
Implemented as a balanced structure using Python's `sortedcontainers`-free
approach: a simple red-black-ish balance is overkill, so we use a sorted
list with bisect for O(log n) lookups and O(n) inserts -- acceptable for a
teaching engine, and easily swappable for a real skip-list later.

A tombstone (value=TOMBSTONE) marks a deleted key until compaction removes
the underlying entries for good.
"""

from __future__ import annotations

import bisect
from typing import Any, Iterator, Optional, Tuple

TOMBSTONE = object()  # sentinel marking a deleted key


class MemTable:
    def __init__(self, max_size_bytes: int = 4 * 1024 * 1024):
        self._keys: list[str] = []          # always sorted
        self._store: dict[str, Any] = {}
        self.max_size_bytes = max_size_bytes
        self._approx_size = 0

    def put(self, key: str, value: Any) -> None:
        if key not in self._store:
            bisect.insort(self._keys, key)
        else:
            self._approx_size -= self._entry_size(key, self._store[key])
        self._store[key] = value
        self._approx_size += self._entry_size(key, value)

    def delete(self, key: str) -> None:
        self.put(key, TOMBSTONE)

    def get(self, key: str) -> Optional[Any]:
        return self._store.get(key)

    def __contains__(self, key: str) -> bool:
        return key in self._store

    def items(self) -> Iterator[Tuple[str, Any]]:
        """Iterate in sorted key order -- exactly the order SSTables need."""
        for k in self._keys:
            yield k, self._store[k]

    def __len__(self) -> int:
        return len(self._keys)

    @property
    def size_bytes(self) -> int:
        return self._approx_size

    @property
    def is_full(self) -> bool:
        return self._approx_size >= self.max_size_bytes

    @staticmethod
    def _entry_size(key: str, value: Any) -> int:
        try:
            value_size = len(repr(value))
        except Exception:
            value_size = 8
        return len(key) + value_size + 16  # rough overhead estimate

    def clear(self) -> None:
        self._keys.clear()
        self._store.clear()
        self._approx_size = 0
