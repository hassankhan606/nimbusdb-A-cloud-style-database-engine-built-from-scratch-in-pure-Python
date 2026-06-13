"""
Write-Ahead Log (WAL)
=====================
Every mutation (PUT/DELETE) is appended here BEFORE it is applied to the
in-memory memtable. If the process crashes, the WAL is replayed on startup
to reconstruct the memtable, guaranteeing durability (the "D" in ACID).

Format on disk (binary, append-only):
    [4 bytes: record length][record length bytes: pickled record]

Each record is a dict: {"op": "PUT"|"DELETE", "key": str, "value": Any,
"ts": float, "txn_id": int|None}
"""

from __future__ import annotations

import os
import pickle
import struct
import threading
import time
from typing import Any, Iterator, Optional


class WriteAheadLog:
    def __init__(self, path: str, fsync: bool = True):
        self.path = path
        self.fsync = fsync
        self._lock = threading.Lock()
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        # Open in append+binary; create if missing.
        self._fh = open(self.path, "ab+")

    def append(self, op: str, key: str, value: Any = None, txn_id: Optional[int] = None) -> int:
        """Append a record and return its byte offset (used as a log sequence number)."""
        record = {"op": op, "key": key, "value": value, "ts": time.time(), "txn_id": txn_id}
        payload = pickle.dumps(record)
        with self._lock:
            offset = self._fh.tell()
            self._fh.write(struct.pack(">I", len(payload)))
            self._fh.write(payload)
            self._fh.flush()
            if self.fsync:
                os.fsync(self._fh.fileno())
            return offset

    def replay(self) -> Iterator[dict]:
        """Yield every record in order. Used to rebuild the memtable on startup."""
        if not os.path.exists(self.path):
            return
        with open(self.path, "rb") as f:
            while True:
                size_bytes = f.read(4)
                if len(size_bytes) < 4:
                    break
                (size,) = struct.unpack(">I", size_bytes)
                payload = f.read(size)
                if len(payload) < size:
                    break  # truncated tail write from a crash mid-append
                yield pickle.loads(payload)

    def truncate(self) -> None:
        """Called after a memtable is flushed to an SSTable -- the WAL entries
        are now redundant and the log can be safely reset."""
        with self._lock:
            self._fh.close()
            os.remove(self.path)
            self._fh = open(self.path, "ab+")

    def close(self) -> None:
        with self._lock:
            self._fh.close()
