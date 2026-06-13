"""
Mini SQL Parser
===============
A small parser for a useful subset of SQL, supporting:

    CREATE TABLE name (col1, col2, ...)
    INSERT INTO table (col1, col2) VALUES (v1, v2)
    SELECT col1, col2 FROM table WHERE col = value
    SELECT * FROM table WHERE col = value
    UPDATE table SET col = value WHERE col = value
    DELETE FROM table WHERE col = value
    CREATE INDEX idx_name ON table (col)

The parser produces simple dataclass-based AST nodes consumed by
`query.executor.QueryExecutor`. This is intentionally compact: it covers
enough SQL to demonstrate how a query layer sits on top of a storage
engine, without pulling in a full grammar/parsing library.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, List, Optional, Tuple


class SQLSyntaxError(Exception):
    pass


@dataclass
class CreateTable:
    table: str
    columns: List[str]


@dataclass
class CreateIndex:
    index_name: str
    table: str
    column: str


@dataclass
class Insert:
    table: str
    columns: List[str]
    values: List[Any]


@dataclass
class Select:
    table: str
    columns: List[str]            # ["*"] for all
    where: Optional[Tuple[str, str, Any]] = None  # (column, operator, value)


@dataclass
class Update:
    table: str
    assignments: List[Tuple[str, Any]]
    where: Optional[Tuple[str, str, Any]] = None


@dataclass
class Delete:
    table: str
    where: Optional[Tuple[str, str, Any]] = None


_WHERE_RE = re.compile(
    r"WHERE\s+(\w+)\s*(=|!=|>=|<=|>|<)\s*(.+)$", re.IGNORECASE
)


def _strip_quotes(token: str) -> Any:
    token = token.strip()
    if (token.startswith("'") and token.endswith("'")) or (
        token.startswith('"') and token.endswith('"')
    ):
        return token[1:-1]
    if re.match(r"^-?\d+$", token):
        return int(token)
    if re.match(r"^-?\d+\.\d+$", token):
        return float(token)
    if token.upper() == "NULL":
        return None
    if token.upper() == "TRUE":
        return True
    if token.upper() == "FALSE":
        return False
    return token


def _split_top_level(s: str) -> List[str]:
    """Split a comma-separated list, respecting quotes and parentheses."""
    parts, depth, current, in_quote = [], 0, [], None
    for ch in s:
        if in_quote:
            current.append(ch)
            if ch == in_quote:
                in_quote = None
            continue
        if ch in ("'", '"'):
            in_quote = ch
            current.append(ch)
        elif ch == "(":
            depth += 1
            current.append(ch)
        elif ch == ")":
            depth -= 1
            current.append(ch)
        elif ch == "," and depth == 0:
            parts.append("".join(current).strip())
            current = []
        else:
            current.append(ch)
    if current:
        parts.append("".join(current).strip())
    return [p for p in parts if p]


def _extract_where(remainder: str) -> Tuple[str, Optional[Tuple[str, str, Any]]]:
    match = _WHERE_RE.search(remainder)
    if not match:
        return remainder, None
    column, op, value = match.groups()
    return remainder[: match.start()].strip(), (column, op, _strip_quotes(value.strip()))


def parse(sql: str):
    sql = sql.strip().rstrip(";").strip()
    upper = sql.upper()

    if upper.startswith("CREATE TABLE"):
        m = re.match(r"CREATE TABLE\s+(\w+)\s*\((.*)\)\s*$", sql, re.IGNORECASE | re.DOTALL)
        if not m:
            raise SQLSyntaxError(f"Invalid CREATE TABLE: {sql}")
        table, cols = m.groups()
        columns = [c.strip().split()[0] for c in _split_top_level(cols)]
        return CreateTable(table=table, columns=columns)

    if upper.startswith("CREATE INDEX"):
        m = re.match(
            r"CREATE INDEX\s+(\w+)\s+ON\s+(\w+)\s*\((\w+)\)\s*$", sql, re.IGNORECASE
        )
        if not m:
            raise SQLSyntaxError(f"Invalid CREATE INDEX: {sql}")
        idx, table, col = m.groups()
        return CreateIndex(index_name=idx, table=table, column=col)

    if upper.startswith("INSERT INTO"):
        m = re.match(
            r"INSERT INTO\s+(\w+)\s*\((.*?)\)\s*VALUES\s*\((.*)\)\s*$",
            sql,
            re.IGNORECASE | re.DOTALL,
        )
        if not m:
            raise SQLSyntaxError(f"Invalid INSERT: {sql}")
        table, cols, vals = m.groups()
        columns = [c.strip() for c in _split_top_level(cols)]
        values = [_strip_quotes(v) for v in _split_top_level(vals)]
        if len(columns) != len(values):
            raise SQLSyntaxError("Column/value count mismatch in INSERT")
        return Insert(table=table, columns=columns, values=values)

    if upper.startswith("SELECT"):
        m = re.match(r"SELECT\s+(.*?)\s+FROM\s+(\w+)(.*)$", sql, re.IGNORECASE | re.DOTALL)
        if not m:
            raise SQLSyntaxError(f"Invalid SELECT: {sql}")
        cols_str, table, remainder = m.groups()
        columns = ["*"] if cols_str.strip() == "*" else _split_top_level(cols_str)
        _, where = _extract_where(remainder)
        return Select(table=table, columns=columns, where=where)

    if upper.startswith("UPDATE"):
        m = re.match(
            r"UPDATE\s+(\w+)\s+SET\s+(.*?)(?:\s+WHERE\s+.*)?$", sql, re.IGNORECASE | re.DOTALL
        )
        if not m:
            raise SQLSyntaxError(f"Invalid UPDATE: {sql}")
        table, assigns_str = m.groups()
        _, where = _extract_where(sql)
        assignments = []
        for assign in _split_top_level(assigns_str):
            col, _, val = assign.partition("=")
            assignments.append((col.strip(), _strip_quotes(val.strip())))
        return Update(table=table, assignments=assignments, where=where)

    if upper.startswith("DELETE FROM"):
        m = re.match(r"DELETE FROM\s+(\w+)(.*)$", sql, re.IGNORECASE | re.DOTALL)
        if not m:
            raise SQLSyntaxError(f"Invalid DELETE: {sql}")
        table, remainder = m.groups()
        _, where = _extract_where(remainder)
        return Delete(table=table, where=where)

    raise SQLSyntaxError(f"Unsupported statement: {sql}")
