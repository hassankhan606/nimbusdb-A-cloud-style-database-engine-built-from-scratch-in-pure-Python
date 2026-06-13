"""
Query Executor
===============
Executes the AST produced by `query.parser` against the LSM storage
engine. Implements a tiny relational layer on top of the key-value engine:

    Schema:      key "__schema__:<table>"   -> {"columns": [...], "next_id": int}
    Row storage: key "<table>:<row_id>"     -> {col: value, ...}
    Indexes:     in-memory BTreeIndex per (table, column), rebuilt from
                 scans on startup and maintained incrementally on writes.

This mirrors how real databases layer a relational/query engine over a
generic ordered key-value store (e.g. CockroachDB & TiDB over RocksDB,
YugabyteDB over DocDB).
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from ..index.btree import BTreeIndex
from ..storage.lsm_engine import LSMEngine
from . import parser as p


class QueryError(Exception):
    pass


class QueryExecutor:
    def __init__(self, engine: LSMEngine):
        self.engine = engine
        # indexes[(table, column)] = BTreeIndex mapping value -> {row_ids}
        self.indexes: Dict[tuple, BTreeIndex] = {}
        self._rebuild_indexes_from_existing_schemas()

    # ------------------------------------------------------------------
    def _rebuild_indexes_from_existing_schemas(self) -> None:
        for key, value in self.engine.scan():
            if key.startswith("__index__:"):
                _, table, column = key.split(":")
                idx = BTreeIndex()
                for row_key, _ in self._table_rows(table):
                    row = self.engine.get(row_key)
                    if row and column in row:
                        idx.insert(row[column], row_key)
                self.indexes[(table, column)] = idx

    def _table_rows(self, table: str):
        prefix = f"{table}:"
        return [(k, v) for k, v in self.engine.scan(start_key=prefix, end_key=prefix + "\xff")]

    def _schema_key(self, table: str) -> str:
        return f"__schema__:{table}"

    def _get_schema(self, table: str) -> Dict[str, Any]:
        schema = self.engine.get(self._schema_key(table))
        if schema is None:
            raise QueryError(f"Table '{table}' does not exist")
        return schema

    # ------------------------------------------------------------------
    # Public entrypoint
    # ------------------------------------------------------------------
    def execute(self, sql: str) -> Dict[str, Any]:
        ast = p.parse(sql)
        if isinstance(ast, p.CreateTable):
            return self._create_table(ast)
        if isinstance(ast, p.CreateIndex):
            return self._create_index(ast)
        if isinstance(ast, p.Insert):
            return self._insert(ast)
        if isinstance(ast, p.Select):
            return self._select(ast)
        if isinstance(ast, p.Update):
            return self._update(ast)
        if isinstance(ast, p.Delete):
            return self._delete(ast)
        raise QueryError(f"Cannot execute AST node: {ast!r}")

    # ------------------------------------------------------------------
    def _create_table(self, ast: p.CreateTable) -> Dict[str, Any]:
        if self.engine.get(self._schema_key(ast.table)) is not None:
            raise QueryError(f"Table '{ast.table}' already exists")
        self.engine.put(self._schema_key(ast.table), {"columns": ast.columns, "next_id": 1})
        return {"status": "ok", "message": f"Table '{ast.table}' created"}

    def _create_index(self, ast: p.CreateIndex) -> Dict[str, Any]:
        schema = self._get_schema(ast.table)
        if ast.column not in schema["columns"] and ast.column != "id":
            raise QueryError(f"Unknown column '{ast.column}'")
        idx = BTreeIndex()
        for row_key, row in self._table_rows(ast.table):
            if ast.column in row:
                idx.insert(row[ast.column], row_key)
        self.indexes[(ast.table, ast.column)] = idx
        self.engine.put(f"__index__:{ast.table}:{ast.column}", True)
        return {"status": "ok", "message": f"Index '{ast.index_name}' created on {ast.table}.{ast.column}"}

    def _insert(self, ast: p.Insert) -> Dict[str, Any]:
        schema = self._get_schema(ast.table)
        for col in ast.columns:
            if col not in schema["columns"] and col != "id":
                raise QueryError(f"Unknown column '{col}' in table '{ast.table}'")

        row = dict(zip(ast.columns, ast.values))
        row_id = row.get("id", schema["next_id"])
        row["id"] = row_id
        row_key = f"{ast.table}:{row_id}"

        self.engine.put(row_key, row)

        schema["next_id"] = max(schema["next_id"], row_id + 1)
        self.engine.put(self._schema_key(ast.table), schema)

        for (tbl, col), idx in self.indexes.items():
            if tbl == ast.table and col in row:
                idx.insert(row[col], row_key)

        return {"status": "ok", "message": f"1 row inserted into '{ast.table}'", "id": row_id}

    def _matches_where(self, row: Dict[str, Any], where) -> bool:
        if where is None:
            return True
        column, op, value = where
        if column not in row:
            return False
        actual = row[column]
        if op == "=":
            return actual == value
        if op == "!=":
            return actual != value
        if op == ">":
            return actual > value
        if op == "<":
            return actual < value
        if op == ">=":
            return actual >= value
        if op == "<=":
            return actual <= value
        raise QueryError(f"Unsupported operator '{op}'")

    def _select(self, ast: p.Select) -> Dict[str, Any]:
        self._get_schema(ast.table)  # validate table exists
        where = ast.where

        candidate_rows: List[Dict[str, Any]] = []
        if where is not None and where[1] == "=" and (ast.table, where[0]) in self.indexes:
            idx = self.indexes[(ast.table, where[0])]
            for row_key in idx.get(where[2]):
                row = self.engine.get(row_key)
                if row is not None:
                    candidate_rows.append(row)
        else:
            candidate_rows = [row for _, row in self._table_rows(ast.table)]

        results = [r for r in candidate_rows if self._matches_where(r, where)]

        if ast.columns != ["*"]:
            results = [{c: r.get(c) for c in ast.columns} for r in results]

        if results and "id" in results[0]:
            results.sort(key=lambda r: r.get("id", 0))
        return {"status": "ok", "rows": results, "count": len(results)}

    def _update(self, ast: p.Update) -> Dict[str, Any]:
        self._get_schema(ast.table)
        updated = 0
        for row_key, row in self._table_rows(ast.table):
            if self._matches_where(row, ast.where):
                for (tbl, col), idx in self.indexes.items():
                    if tbl == ast.table and col in row:
                        idx.remove(row[col], row_key)
                for col, val in ast.assignments:
                    row[col] = val
                self.engine.put(row_key, row)
                for (tbl, col), idx in self.indexes.items():
                    if tbl == ast.table and col in row:
                        idx.insert(row[col], row_key)
                updated += 1
        return {"status": "ok", "message": f"{updated} row(s) updated"}

    def _delete(self, ast: p.Delete) -> Dict[str, Any]:
        self._get_schema(ast.table)
        deleted = 0
        for row_key, row in self._table_rows(ast.table):
            if self._matches_where(row, ast.where):
                self.engine.delete(row_key)
                for (tbl, col), idx in self.indexes.items():
                    if tbl == ast.table and col in row:
                        idx.remove(row[col], row_key)
                deleted += 1
        return {"status": "ok", "message": f"{deleted} row(s) deleted"}
