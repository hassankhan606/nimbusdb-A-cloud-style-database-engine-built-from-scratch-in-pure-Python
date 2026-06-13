# NimbusDB

**A from-scratch, cloud-style database engine, built entirely in pure Python.**

NimbusDB is an educational (and genuinely usable) database that implements,
from first principles, the core ideas behind modern databases like RocksDB,
Cassandra, CockroachDB, and etcd:

- 🌲 **LSM-Tree storage engine** -- Write-Ahead Log, MemTable, SSTables, Bloom filters, compaction
- 🌳 **B+Tree secondary indexes**
- 🗣 **A SQL subset** -- `CREATE TABLE/INDEX`, `INSERT`, `SELECT ... WHERE`, `UPDATE`, `DELETE`
- 🔁 **MVCC transactions** -- snapshot isolation with conflict detection
- ⚡ **LRU cache layer**
- 🌐 **Client/server architecture** over a custom TCP wire protocol
- 🗳 **Raft consensus** -- leader election + log replication for fault tolerance

No third-party runtime dependencies -- only the Python standard library, so
every internal mechanism is fully visible and hackable.

## Project structure

```
nimbusdb/
├── nimbusdb/
│   ├── __init__.py            # Database facade (embedded entrypoint)
│   ├── cli.py                 # Interactive SQL shell
│   ├── storage/
│   │   ├── wal.py              # Write-Ahead Log
│   │   ├── memtable.py         # In-memory sorted write buffer
│   │   ├── sstable.py          # Immutable sorted on-disk files
│   │   ├── bloom_filter.py      # Probabilistic membership filter
│   │   └── lsm_engine.py        # LSM-tree orchestration + compaction
│   ├── index/
│   │   └── btree.py             # B+Tree secondary index
│   ├── query/
│   │   ├── parser.py            # SQL subset parser
│   │   └── executor.py          # SQL -> KV execution engine
│   ├── transaction/
│   │   └── mvcc.py               # MVCC transaction manager
│   ├── cache/
│   │   └── lru_cache.py          # LRU read cache
│   ├── network/
│   │   ├── protocol.py           # Length-prefixed JSON wire protocol
│   │   ├── server.py             # Multi-threaded TCP server
│   │   └── client.py             # Python client library
│   └── distributed/
│       ├── raft.py               # Raft consensus (election + replication)
│       └── cluster.py            # Multi-node replicated cluster
├── tests/                      # Unit tests (24 tests, all passing)
├── examples/                   # Runnable example scripts
├── docs/
│   └── ARCHITECTURE.md          # Deep-dive into every subsystem
├── .github/workflows/ci.yml    # GitHub Actions CI (multi-version tests + lint)
├── requirements.txt
├── setup.py
├── LICENSE                      # MIT
└── CONTRIBUTING.md
```

## Installation

```bash
git clone <https://github.com/hassankhan606/nimbusdb-A-cloud-style-database-engine-built-from-scratch-in-pure-Python.git> nimbusdb
cd nimbusdb
pip install -r requirements.txt
pip install -e .          # installs `nimbusdb` and `nimbusdb-server` CLI commands
```

Requires Python 3.10+. No other dependencies needed for core functionality.

## Quick start

### 1. Embedded mode (in-process, no server)

```python
from nimbusdb import Database

with Database("./mydata") as db:
    db.execute("CREATE TABLE users (name, email)")
    db.execute("INSERT INTO users (name, email) VALUES ('Ada', 'ada@example.com')")
    print(db.execute("SELECT * FROM users"))
```

### 2. Interactive shell

```bash
python -m nimbusdb.cli
```

```
nimbus> CREATE TABLE users (name, age);
nimbus> INSERT INTO users (name, age) VALUES ('Ada', 36);
nimbus> SELECT * FROM users WHERE age > 30;
nimbus> .stats
nimbus> .exit
```

### 3. Client/server mode

Start the server:

```bash
python -m nimbusdb.network.server --host 0.0.0.0 --port 54321 --data ./serverdata
```

Connect with the CLI or client library:

```bash
python -m nimbusdb.cli --host 127.0.0.1 --port 54321
```

```python
from nimbusdb.network.client import NimbusClient

with NimbusClient("127.0.0.1", 54321) as db:
    print(db.execute("SELECT * FROM users"))
```

### 4. Distributed Raft cluster

```python
from nimbusdb.distributed.cluster import Cluster
import time

cluster = Cluster(["node1", "node2", "node3"], base_dir="./clusterdata")
time.sleep(0.5)  # allow leader election

cluster.put("key", "value")          # routed to the leader, replicated to majority
print(cluster.replicas["node2"].get("key"))   # follower sees the replicated value

cluster.shutdown()
```

## Running the examples

```bash
python examples/01_embedded_basics.py
python examples/02_transactions.py
python examples/04_raft_cluster.py

# For example 3, run the server first in another terminal:
python -m nimbusdb.network.server --data ./example_data_server
python examples/03_client_server.py
```

## Running the tests

```bash
pip install -r requirements.txt
pytest -v               # or: python -m unittest discover -s tests -v
```

All 24 tests cover the storage engine (durability, flush, compaction, recovery),
B+Tree index, SQL query layer, MVCC transactions, and Raft cluster behaviour.

## Why this project?

This is designed as a **PhD/research-level systems project**: every file is
heavily commented to explain *why* the design choice mirrors real production
systems (LevelDB, RocksDB, Cassandra, PostgreSQL, CockroachDB, etcd). It's a
great base for:

- Benchmarking storage engine design tradeoffs (LSM vs. B-Tree)
- Experimenting with compaction strategies (size-tiered vs. leveled)
- Studying concurrency control (MVCC vs. locking)
- Exploring consensus protocols (Raft variations, leader leases, etc.)
- Extending the SQL layer (joins, aggregates, query planning)

See `docs/ARCHITECTURE.md` for a full breakdown, and `CONTRIBUTING.md` for
a list of suggested research extensions.

## License

MIT -- see `LICENSE`.
