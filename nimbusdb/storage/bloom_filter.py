"""
Bloom Filter
============
A probabilistic membership structure used by each SSTable to quickly answer
"is this key definitely NOT in this file?" without doing disk I/O.

False positives are possible (we may say "maybe present" for a key that
isn't there), but false negatives are impossible (if it says "absent",
the key is guaranteed absent). This is the same trick used by Cassandra,
RocksDB, and LevelDB to avoid wasted disk reads.
"""

from __future__ import annotations

import hashlib
import math
import pickle
from typing import Iterable


class BloomFilter:
    def __init__(self, expected_items: int = 1000, false_positive_rate: float = 0.01):
        self.expected_items = max(1, expected_items)
        self.false_positive_rate = false_positive_rate

        # Optimal bit-array size: m = -(n * ln(p)) / (ln(2)^2)
        self.size = max(
            8,
            int(-(self.expected_items * math.log(self.false_positive_rate)) / (math.log(2) ** 2)),
        )
        # Optimal number of hash functions: k = (m/n) * ln(2)
        self.hash_count = max(1, int((self.size / self.expected_items) * math.log(2)))

        self.bit_array = bytearray((self.size // 8) + 1)
        self.count = 0

    def _hashes(self, item: str) -> Iterable[int]:
        """Generate `hash_count` independent-ish positions using double hashing."""
        data = item.encode("utf-8")
        h1 = int(hashlib.sha256(data).hexdigest(), 16)
        h2 = int(hashlib.md5(data).hexdigest(), 16)
        for i in range(self.hash_count):
            yield (h1 + i * h2) % self.size

    def add(self, item: str) -> None:
        for pos in self._hashes(item):
            self.bit_array[pos // 8] |= 1 << (pos % 8)
        self.count += 1

    def __contains__(self, item: str) -> bool:
        return all(self.bit_array[pos // 8] & (1 << (pos % 8)) for pos in self._hashes(item))

    def to_bytes(self) -> bytes:
        return pickle.dumps(
            {
                "size": self.size,
                "hash_count": self.hash_count,
                "bit_array": bytes(self.bit_array),
                "count": self.count,
                "expected_items": self.expected_items,
                "false_positive_rate": self.false_positive_rate,
            }
        )

    @classmethod
    def from_bytes(cls, data: bytes) -> "BloomFilter":
        state = pickle.loads(data)
        bf = cls(state["expected_items"], state["false_positive_rate"])
        bf.size = state["size"]
        bf.hash_count = state["hash_count"]
        bf.bit_array = bytearray(state["bit_array"])
        bf.count = state["count"]
        return bf

    @property
    def estimated_fpr(self) -> float:
        """Current estimated false-positive probability given items inserted."""
        if self.count == 0:
            return 0.0
        return (1 - math.exp(-self.hash_count * self.count / self.size)) ** self.hash_count
