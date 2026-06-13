"""
MVCC Transaction Manager
========================
A simplified Multi-Version Concurrency Control layer providing
snapshot-isolation-style transactions on top of the LSM engine.

Design:
- Every committed write gets a monotonically increasing commit timestamp.
- Each key stores a small version chain: [(commit_ts, value_or_tombstone), ...]
- A transaction reads using a snapshot timestamp captured at BEGIN, so it
  never sees writes committed after it started (snapshot isolation).
- Write-write conflicts between concurrent transactions on the same key
  are detected at COMMIT time (first-committer-wins / optimistic concurrency).

This is intentionally simplified compared to production MVCC (no garbage
collection of old versions, no SSI), but demonstrates the core concepts
clearly for study/research purposes.
"""

from __future__ import annotations

import itertools
import threading
from typing import Any, Dict, List, Optional, Tuple

from ..storage.lsm_engine import LSMEngine
from ..storage.memtable import TOMBSTONE


class TransactionConflictError(Exception):
    """Raised when a transaction's writes conflict with a concurrent commit."""


class Transaction:
    def __init__(self, manager: "MVCCManager", txn_id: int, snapshot_ts: int):
        self.manager = manager
        self.txn_id = txn_id
        self.snapshot_ts = snapshot_ts
        self.write_set: Dict[str, Any] = {}   # key -> value or TOMBSTONE
        self.read_set: set[str] = set()
        self.active = True

    def get(self, key: str) -> Optional[Any]:
        if not self.active:
            raise RuntimeError("transaction is no longer active")
        self.read_set.add(key)
        if key in self.write_set:
            v = self.write_set[key]
            return None if v is TOMBSTONE else v
        return self.manager.read_at(key, self.snapshot_ts)

    def put(self, key: str, value: Any) -> None:
        if not self.active:
            raise RuntimeError("transaction is no longer active")
        self.write_set[key] = value

    def delete(self, key: str) -> None:
        if not self.active:
            raise RuntimeError("transaction is no longer active")
        self.write_set[key] = TOMBSTONE

    def commit(self) -> int:
        return self.manager.commit(self)

    def rollback(self) -> None:
        self.active = False
        self.write_set.clear()


class MVCCManager:
    def __init__(self, engine: LSMEngine):
        self.engine = engine
        self._lock = threading.RLock()
        self._txn_id_counter = itertools.count(1)
        self._clock = itertools.count(1)  # logical commit-timestamp generator
        self._committed_ts = 0
        # versions[key] = list of (commit_ts, value_or_tombstone), newest last
        self._versions: Dict[str, List[Tuple[int, Any]]] = {}
        # Tracks which keys were written by transactions committed since
        # each open txn's snapshot, for conflict detection.
        self._write_log: List[Tuple[int, set]] = []  # (commit_ts, keys)

    # ------------------------------------------------------------------
    def begin(self) -> Transaction:
        with self._lock:
            txn_id = next(self._txn_id_counter)
            snapshot_ts = self._committed_ts
            return Transaction(self, txn_id, snapshot_ts)

    def read_at(self, key: str, snapshot_ts: int) -> Optional[Any]:
        with self._lock:
            versions = self._versions.get(key)
            if versions:
                for commit_ts, value in reversed(versions):
                    if commit_ts <= snapshot_ts:
                        return None if value is TOMBSTONE else value
            # Fall back to the durable engine for data committed before
            # the MVCC manager was created / for cold-started keys.
            value = self.engine.get(key)
            return value

    def commit(self, txn: Transaction) -> int:
        with self._lock:
            if not txn.active:
                raise RuntimeError("transaction already finished")

            # Conflict detection: did any key in our read/write set get
            # committed by someone else after our snapshot?
            for commit_ts, keys in self._write_log:
                if commit_ts > txn.snapshot_ts and (
                    keys & txn.write_set.keys() or keys & txn.read_set
                ):
                    txn.active = False
                    raise TransactionConflictError(
                        f"transaction {txn.txn_id} conflicts with commit {commit_ts}"
                    )

            commit_ts = next(self._clock)
            for key, value in txn.write_set.items():
                if key not in self._versions:
                    # Seed a ts=0 baseline from whatever is currently in the
                    # engine, so snapshots taken before this transaction
                    # still see the pre-existing value.
                    baseline = self.engine.get(key)
                    self._versions[key] = [(0, TOMBSTONE if baseline is None else baseline)]
                self._versions[key].append((commit_ts, value))
                if value is TOMBSTONE:
                    self.engine.delete(key)
                else:
                    self.engine.put(key, value)

            self._write_log.append((commit_ts, set(txn.write_set.keys())))
            self._committed_ts = commit_ts
            txn.active = False
            return commit_ts

    def gc_old_versions(self, keep_last: int = 5) -> None:
        """Drop old versions beyond `keep_last` per key -- simplified GC."""
        with self._lock:
            for key, versions in self._versions.items():
                if len(versions) > keep_last:
                    self._versions[key] = versions[-keep_last:]
