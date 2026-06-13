"""
SSTable (Sorted String Table)
=============================
An immutable, sorted, on-disk file produced by flushing a MemTable.
Each SSTable has three companion artifacts:

    <name>.data    -- sorted (key, value) records, length-prefixed
    <name>.index   -- sparse index: every Nth key -> byte offset in .data
    <name>.bloom   -- serialized BloomFilter for fast "definitely absent" checks

This mirrors the design used by LevelDB / RocksDB / Cassandra.
"""

from __future__ import annotations

import os
import pickle
import struct
from typing import Any, Iterator, Optional, Tuple

from .bloom_filter import BloomFilter
from .memtable import MemTable, TOMBSTONE

SPARSE_INDEX_INTERVAL = 16  # store an index entry every 16 records


class SSTable:
    def __init__(self, base_path: str):
        self.base_path = base_path
        self.data_path = base_path + ".data"
        self.index_path = base_path + ".index"
        self.bloom_path = base_path + ".bloom"
        self._sparse_index: list[Tuple[str, int]] = []
        self._bloom: Optional[BloomFilter] = None
        self._min_key: Optional[str] = None
        self._max_key: Optional[str] = None
        if os.path.exists(self.index_path):
            self._load_metadata()

    # ------------------------------------------------------------------
    # Writing (flush from a MemTable)
    # ------------------------------------------------------------------
    @classmethod
    def flush_memtable(cls, memtable: MemTable, base_path: str) -> "SSTable":
        sst = cls(base_path)
        bloom = BloomFilter(expected_items=max(len(memtable), 1))
        sparse_index = []
        min_key = max_key = None

        with open(sst.data_path, "wb") as f:
            for i, (key, value) in enumerate(memtable.items()):
                if min_key is None:
                    min_key = key
                max_key = key
                offset = f.tell()
                if i % SPARSE_INDEX_INTERVAL == 0:
                    sparse_index.append((key, offset))
                bloom.add(key)
                payload = pickle.dumps((key, value))
                f.write(struct.pack(">I", len(payload)))
                f.write(payload)

        with open(sst.index_path, "wb") as f:
            pickle.dump(
                {"sparse_index": sparse_index, "min_key": min_key, "max_key": max_key}, f
            )
        with open(sst.bloom_path, "wb") as f:
            f.write(bloom.to_bytes())

        sst._sparse_index = sparse_index
        sst._bloom = bloom
        sst._min_key = min_key
        sst._max_key = max_key
        return sst

    def _load_metadata(self) -> None:
        with open(self.index_path, "rb") as f:
            meta = pickle.load(f)
        self._sparse_index = meta["sparse_index"]
        self._min_key = meta["min_key"]
        self._max_key = meta["max_key"]
        with open(self.bloom_path, "rb") as f:
            self._bloom = BloomFilter.from_bytes(f.read())

    # ------------------------------------------------------------------
    # Reading
    # ------------------------------------------------------------------
    def might_contain(self, key: str) -> bool:
        if self._min_key is not None and not (self._min_key <= key <= self._max_key):
            return False
        if self._bloom is not None and key not in self._bloom:
            return False
        return True

    def get(self, key: str) -> Optional[Any]:
        """Return value (or TOMBSTONE sentinel) for `key`, or None if absent."""
        if not self.might_contain(key):
            return None

        # Binary search the sparse index for the nearest offset <= key
        import bisect

        keys = [k for k, _ in self._sparse_index]
        idx = bisect.bisect_right(keys, key) - 1
        start_offset = self._sparse_index[idx][1] if idx >= 0 else 0

        with open(self.data_path, "rb") as f:
            f.seek(start_offset)
            while True:
                size_bytes = f.read(4)
                if len(size_bytes) < 4:
                    break
                (size,) = struct.unpack(">I", size_bytes)
                k, v = pickle.loads(f.read(size))
                if k == key:
                    return v
                if k > key:
                    break
        return None

    def scan(self) -> Iterator[Tuple[str, Any]]:
        """Iterate all (key, value) pairs in sorted order."""
        with open(self.data_path, "rb") as f:
            while True:
                size_bytes = f.read(4)
                if len(size_bytes) < 4:
                    break
                (size,) = struct.unpack(">I", size_bytes)
                yield pickle.loads(f.read(size))

    @property
    def key_range(self) -> Tuple[Optional[str], Optional[str]]:
        return self._min_key, self._max_key

    def delete_files(self) -> None:
        for p in (self.data_path, self.index_path, self.bloom_path):
            if os.path.exists(p):
                os.remove(p)
