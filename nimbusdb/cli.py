"""
NimbusDB CLI
============
An interactive SQL shell for the embedded database, plus a remote mode
that connects to a running NimbusDB server.

Usage:
    python -m nimbusdb.cli                       # embedded, ./nimbusdb_data
    python -m nimbusdb.cli --data /path/to/dir   # embedded, custom dir
    python -m nimbusdb.cli --host 127.0.0.1 --port 54321   # remote server
"""

from __future__ import annotations

import argparse
import json
import sys

from . import Database
from .network.client import NimbusClient


BANNER = r"""
 _   _ _           _           ____  ____
| \ | (_)_ __ ___ | |__  _   _/ ___|| __ )
|  \| | | '_ ` _ \| '_ \| | | \___ \|  _ \
| |\  | | | | | | | |_) | |_| |___) | |_) |
|_| \_|_|_| |_| |_|_.__/ \__,_|____/|____/

A from-scratch cloud-style database engine, in Python.
Type SQL statements, or one of: .stats  .exit
"""


def run_embedded(data_dir: str) -> None:
    db = Database(data_dir)
    print(BANNER)
    print(f"Embedded mode -- data directory: {data_dir}\n")
    try:
        _repl(lambda sql: db.execute(sql), lambda: db.stats())
    finally:
        db.close()


def run_remote(host: str, port: int) -> None:
    client = NimbusClient(host, port)
    print(BANNER)
    print(f"Connected to NimbusDB server at {host}:{port}\n")
    try:
        _repl(lambda sql: client.execute(sql), lambda: client.stats())
    finally:
        client.close()


def _repl(execute_fn, stats_fn) -> None:
    buffer = ""
    while True:
        try:
            prompt = "nimbus> " if not buffer else "    -> "
            line = input(prompt)
        except (EOFError, KeyboardInterrupt):
            print()
            break

        stripped = line.strip()
        if not buffer and stripped in (".exit", ".quit", "exit", "quit"):
            break
        if not buffer and stripped == ".stats":
            print(json.dumps(stats_fn(), indent=2, default=str))
            continue
        if not stripped:
            continue

        buffer += " " + line
        if not stripped.endswith(";"):
            continue

        sql = buffer.strip()
        buffer = ""
        try:
            result = execute_fn(sql)
            print(json.dumps(result, indent=2, default=str))
        except Exception as e:
            print(f"Error: {e}")


def main() -> None:
    ap = argparse.ArgumentParser(description="NimbusDB interactive shell")
    ap.add_argument("--data", default="./nimbusdb_data", help="data directory (embedded mode)")
    ap.add_argument("--host", default=None, help="connect to a remote server instead")
    ap.add_argument("--port", type=int, default=54321)
    args = ap.parse_args()

    if args.host:
        run_remote(args.host, args.port)
    else:
        run_embedded(args.data)


if __name__ == "__main__":
    main()
