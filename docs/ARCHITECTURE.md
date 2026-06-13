# NimbusDB Architecture

This document explains how each subsystem works and how they fit together,
and maps each component to the equivalent concept in production databases.

## 1. Storage Engine -- LSM Tree (`nimbusdb/storage/`)

| Component        | File              | Role |
|-------------------|------------------|------|
| Write-Ahead Log   | `wal.py`         | Durability: every write is logged before being applied |
| MemTable          | `memtable.py`    | In-memory sorted buffer of recent writes |
| SSTable           | `sstable.py`     | Immutable, sorted, on-disk file with sparse index + bloom filter |
| Bloom Filter      | `bloom_filter.py`| Probabilistic "definitely not here" check to skip disk reads |
| LSM Engine        | `lsm_engine.py`  | Orchestrates writes, flushes, reads, and compaction |

**Write path:** `WAL.append() -> MemTable.put()`. When the MemTable is full,
it is flushed to a new SSTable (level 0) and the WAL is truncated.

**Read path:** check the active MemTable first (most recent data), then
SSTables newest-to-oldest. Each SSTable check first asks "is this key in my
key range and bloom filter?" before touching disk.

**Compaction:** merges all SSTables into one, dropping tombstones and
superseded versions of each key -- analogous to RocksDB/Cassandra's "major
compaction".

This mirrors the design of **LevelDB, RocksDB, Cassandra, ScyllaDB, and
Bigtable**.

## 2. Index -- B+Tree (`nimbusdb/index/btree.py`)

A textbook B+Tree where only leaf nodes hold values (sets of primary keys)
and internal nodes hold routing separators. Used for secondary indexes
(`CREATE INDEX ... ON table (column)`), giving O(log n) equality and range
lookups instead of full table scans -- the same shape as **MySQL InnoDB**
and **PostgreSQL** B-Tree indexes.

## 3. Query Layer (`nimbusdb/query/`)

- `parser.py`: a compact regex-based parser for a useful SQL subset
  (`CREATE TABLE`, `CREATE INDEX`, `INSERT`, `SELECT ... WHERE`, `UPDATE`,
  `DELETE`).
- `executor.py`: maps SQL onto the key-value engine. Tables are stored as
  `table:<row_id> -> {col: value}`; schemas as `__schema__:<table>`.
  This "relational layer over a KV store" mirrors **CockroachDB/TiDB over
  RocksDB** and **YugabyteDB over DocDB**.

## 4. Transactions -- MVCC (`nimbusdb/transaction/mvcc.py`)

Each committed write gets a monotonically increasing commit timestamp and
is appended to a per-key version chain. A transaction reads at the
snapshot timestamp it began with (snapshot isolation) and is rejected at
commit time if a conflicting concurrent transaction committed first
(optimistic concurrency control) -- the same family of ideas behind
**PostgreSQL's MVCC** and **Spanner/CockroachDB's transaction protocols**
(simplified, without full Serializable Snapshot Isolation).

## 5. Cache (`nimbusdb/cache/lru_cache.py`)

A thread-safe LRU cache in front of the engine for hot reads, analogous to
**RocksDB's block cache** or a **Redis** cache-aside layer.

## 6. Network Layer (`nimbusdb/network/`)

A length-prefixed JSON protocol (`protocol.py`) over TCP. `server.py` runs
a multi-threaded server exposing `PING`, `STATS`, `SQL`, and
`BEGIN/COMMIT/ROLLBACK` transaction commands. `client.py` is a small Python
client library.

## 7. Distributed Replication -- Raft (`nimbusdb/distributed/`)

`raft.py` implements core Raft: randomized-timeout leader election and
majority-quorum log replication. `cluster.py` wires N nodes together with
an in-process `LocalTransport` (swap for a real network transport for a
true multi-machine deployment) and applies committed log entries to each
node's own LSM engine -- the same algorithm underlying **etcd, Consul,
CockroachDB, and TiKV**.

## End-to-end data flow

```
Client (CLI / NimbusClient)
        |
   TCP wire protocol (network/protocol.py)
        |
   NimbusServer  ---->  QueryExecutor (SQL -> KV ops)
        |                     |
        |               BTreeIndex (secondary indexes)
        |                     |
   MVCCManager  <----  LSMEngine
                          |  |  |
                        WAL  MemTable  SSTables (+ Bloom filters)
```

For a replicated deployment, writes additionally flow through
`distributed.cluster.Cluster.put()` -> Raft leader -> majority replication
-> applied to each replica's `LSMEngine`.
