# Contributing to NimbusDB

NimbusDB is a research/educational project exploring how modern databases
work internally. Contributions, experiments, and benchmarks are welcome.

## Getting started

```bash
git clone https://github.com/yourusername/nimbusdb.git
cd nimbusdb
pip install -r requirements.txt
pip install -e .
pytest -v
```

## Project layout

See `README.md` for the architecture overview and `docs/ARCHITECTURE.md`
for a deeper dive into each subsystem.

## Guidelines

- Keep modules focused: storage, index, query, transaction, network, and
  distributed concerns are deliberately separated.
- Add or update tests under `tests/` for any new behaviour.
- Run `black nimbusdb tests` and `flake8 nimbusdb` before submitting.
- Prefer clear, well-commented "textbook" implementations over clever
  one-liners -- readability is a primary goal of this project.

## Ideas for contributions / research extensions

- Replace the sorted-list MemTable with a skip list.
- Add a cost-based query planner / `EXPLAIN`.
- Implement leveled compaction (size-tiered vs. leveled comparison).
- Add a real network transport for the Raft cluster (gRPC/sockets).
- Add JOINs and aggregate functions (COUNT, SUM, GROUP BY) to the SQL layer.
- Add WAL checksums and corruption detection.
- Benchmark suite comparing read/write throughput vs. SQLite.

## Pull requests

1. Fork the repo and create a feature branch.
2. Make your changes with tests.
3. Ensure `pytest` and `flake8` pass.
4. Open a PR describing the change and its motivation.
