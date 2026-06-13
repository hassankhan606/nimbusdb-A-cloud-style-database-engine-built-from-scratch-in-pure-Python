"""
LSM-Tree Storage Engine
========================
This module ties together the WAL, MemTable, and SSTables into a complete
Log-Structured Merge-Tree storage engine -- the same family of design used
by RocksDB, Cassandra, ScyllaDB, and Bigtable.

Write path:
    1. Append to WAL (durability)
    2. Insert into active MemTable (speed)
    3. When MemTable is full -> flush to an immutable SSTable on disk (level 0)
    4. Background compaction merges SSTables across levels, dropping
       tombstones and superseded versions.

Read path:
    1. Check active MemTable (most recent data)
    2. Check immutable MemTables awaiting flush
    3. Check SSTables newest -> oldest, level 0 -> N
       (bloom filter + sparse index make "not found" checks cheap)
"""

from __future__ import annotations

import os
import threading
import time
from typing import Any, List, Optional

from .memtable import MemTable, TOMBSTONE
from .sstable import SSTable
from .wal import WriteAheadLog


class LSMEngine:
    def __init__(
        self,
        data_dir: str,
        memtable_size_bytes: int = 1 * 1024 * 1024,
        compaction_threshold: int = 4,
    ):
        self.data_dir = data_dir
        self.memtable_size_bytes = memtable_size_bytes
        self.compaction_threshold = compaction_threshold

        os.makedirs(data_dir, exist_ok=True)
        self.wal_path = os.path.join(data_dir, "wal.log")
        self.wal = WriteAheadLog(self.wal_path)

        self.memtable = MemTable(max_size_bytes=memtable_size_bytes)
        self.sstables: List[SSTable] = []  # newest first
        self._sst_counter = 0
        self._lock = threading.RLock()

        self._recover()
        self._load_existing_sstables()

    # ------------------------------------------------------------------
    # Startup recovery
    # ------------------------------------------------------------------
    def _recover(self) -> None:
        """Replay the WAL into the memtable -- crash recovery."""
        for record in self.wal.replay():
            if record["op"] == "PUT":
                self.memtable.put(record["key"], record["value"])
            elif record["op"] == "DELETE":
                self.memtable.delete(record["key"])

    def _load_existing_sstables(self) -> None:
        if not os.path.exists(self.data_dir):
            return
        names = sorted(
            {f[: -len(".data")] for f in os.listdir(self.data_dir) if f.endswith(".data")}
        )
        for name in reversed(names):  # newest (highest number) first
            base = os.path.join(self.data_dir, name)
            self.sstables.insert(0, SSTable(base))
            try:
                self._sst_counter = max(self._sst_counter, int(name.split("_")[-1]) + 1)
            except ValueError:
                pass

    # ------------------------------------------------------------------
    # Public write API
    # ------------------------------------------------------------------
    def put(self, key: str, value: Any) -> None:
        with self._lock:
            self.wal.append("PUT", key, value)
            self.memtable.put(key, value)
            if self.memtable.is_full:
                self._flush()

    def delete(self, key: str) -> None:
        with self._lock:
            self.wal.append("DELETE", key)
            self.memtable.delete(key)
            if self.memtable.is_full:
                self._flush()

    # ------------------------------------------------------------------
    # Public read API
    # ------------------------------------------------------------------
    def get(self, key: str) -> Optional[Any]:
        with self._lock:
            if key in self.memtable:
                v = self.memtable.get(key)
                return None if v is TOMBSTONE else v

            for sst in self.sstables:  # newest first
                v = sst.get(key)
                if v is not None:
                    return None if v is TOMBSTONE else v
        return None

    def scan(self, start_key: Optional[str] = None, end_key: Optional[str] = None):
        """Return all live (key, value) pairs in [start_key, end_key), merging
        memtable + SSTables and resolving overwrites by recency."""
        with self._lock:
            merged: dict[str, Any] = {}
            # Oldest first so newer sources overwrite older ones.
            for sst in reversed(self.sstables):
                for k, v in sst.scan():
                    merged[k] = v
            for k, v in self.memtable.items():
                merged[k] = v

        result = []
        for k in sorted(merged.keys()):
            if start_key is not None and k < start_key:
                continue
            if end_key is not None and k >= end_key:
                continue
            v = merged[k]
            if v is not TOMBSTONE:
                result.append((k, v))
        return result

    # ------------------------------------------------------------------
    # Flush & compaction
    # ------------------------------------------------------------------
    def _flush(self) -> None:
        if len(self.memtable) == 0:
            return
        name = f"sstable_{self._sst_counter:06d}"
        self._sst_counter += 1
        base_path = os.path.join(self.data_dir, name)
        sst = SSTable.flush_memtable(self.memtable, base_path)
        self.sstables.insert(0, sst)  # newest first
        self.memtable.clear()
        self.wal.truncate()

        if len(self.sstables) >= self.compaction_threshold:
            self.compact()

    def flush(self) -> None:
        """Force-flush the active memtable (e.g. on graceful shutdown)."""
        with self._lock:
            self._flush()

    def compact(self) -> None:
        """Merge all current SSTables into a single new one, dropping
        tombstones and superseded (older) versions of each key -- the
        classic LSM 'major compaction'."""
        with self._lock:
            if len(self.sstables) <= 1:
                return

            merged: dict[str, Any] = {}
            for sst in reversed(self.sstables):  # oldest -> newest
                for k, v in sst.scan():
                    merged[k] = v

            live = {k: v for k, v in merged.items() if v is not TOMBSTONE}

            temp_mt = MemTable(max_size_bytes=float("inf"))
            for k in sorted(live.keys()):
                temp_mt.put(k, live[k])

            name = f"sstable_{self._sst_counter:06d}"
            self._sst_counter += 1
            new_sst = SSTable.flush_memtable(temp_mt, os.path.join(self.data_dir, name))

            for sst in self.sstables:
                sst.delete_files()
            self.sstables = [new_sst]

    # ------------------------------------------------------------------
    def stats(self) -> dict:
        with self._lock:
            return {
                "memtable_entries": len(self.memtable),
                "memtable_bytes": self.memtable.size_bytes,
                "sstable_count": len(self.sstables),
                "sstables": [
                    {"path": s.base_path, "key_range": s.key_range} for s in self.sstables
                ],
            }

    def close(self) -> None:
        with self._lock:
            self._flush()
            self.wal.close()
