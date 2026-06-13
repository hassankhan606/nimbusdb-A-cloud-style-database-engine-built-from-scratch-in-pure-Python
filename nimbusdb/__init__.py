"""
NimbusDB
========
A from-scratch, educational cloud-style database engine written in pure
Python, demonstrating:

  - LSM-tree storage engine (WAL + MemTable + SSTables + compaction + bloom filters)
  - B-Tree secondary indexes
  - A SQL subset (parser + executor)
  - MVCC transactions (snapshot isolation)
  - An LRU read cache
  - A client/server network protocol
  - Raft-based replication for fault tolerance

`Database` is the simplest entrypoint -- an embedded, single-process
instance combining the storage engine, query executor, cache, and MVCC
transaction manager.
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from .cache.lru_cache import LRUCache
from .query.executor import QueryError, QueryExecutor
from .storage.lsm_engine import LSMEngine
from .transaction.mvcc import MVCCManager, Transaction, TransactionConflictError

__version__ = "0.1.0"


class Database:
    """Embedded NimbusDB instance. Use this directly in a Python program
    for an in-process database (no server required)."""

    def __init__(self, data_dir: str = "./nimbusdb_data", cache_capacity: int = 1024):
        self.engine = LSMEngine(data_dir)
        self.executor = QueryExecutor(self.engine)
        self.mvcc = MVCCManager(self.engine)
        self.cache = LRUCache(capacity=cache_capacity)

    def execute(self, sql: str) -> Dict[str, Any]:
        """Run a SQL statement and return a result dict."""
        return self.executor.execute(sql)

    def get(self, key: str) -> Optional[Any]:
        cached = self.cache.get(key)
        if cached is not None:
            return cached
        value = self.engine.get(key)
        if value is not None:
            self.cache.put(key, value)
        return value

    def put(self, key: str, value: Any) -> None:
        self.engine.put(key, value)
        self.cache.invalidate(key)

    def delete(self, key: str) -> None:
        self.engine.delete(key)
        self.cache.invalidate(key)

    def begin(self) -> Transaction:
        return self.mvcc.begin()

    def stats(self) -> Dict[str, Any]:
        s = self.engine.stats()
        s["cache_hit_rate"] = self.cache.hit_rate
        return s

    def close(self) -> None:
        self.engine.close()

    def __enter__(self) -> "Database":
        return self

    def __exit__(self, *exc) -> None:
        self.close()


__all__ = ["Database", "QueryExecutor", "QueryError", "MVCCManager", "Transaction", "TransactionConflictError"]
