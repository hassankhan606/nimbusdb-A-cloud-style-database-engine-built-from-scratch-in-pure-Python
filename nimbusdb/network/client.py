"""
NimbusDB Client
===============
A small Python client for talking to a running NimbusDB server.

Example:
    from nimbusdb.network.client import NimbusClient

    db = NimbusClient(host="127.0.0.1", port=54321)
    db.execute("CREATE TABLE users (name, email)")
    db.execute("INSERT INTO users (name, email) VALUES ('Ada', 'ada@example.com')")
    print(db.execute("SELECT * FROM users"))
    db.close()
"""

from __future__ import annotations

import socket
from typing import Any, Dict, Optional

from . import protocol


class NimbusClient:
    def __init__(self, host: str = "127.0.0.1", port: int = 54321, timeout: float = 10.0):
        self.host = host
        self.port = port
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock.settimeout(timeout)
        self._sock.connect((host, port))

    def _request(self, message: Dict[str, Any]) -> Dict[str, Any]:
        protocol.send_message(self._sock, message)
        return protocol.recv_message(self._sock)

    def ping(self) -> bool:
        return self._request({"type": "PING"}).get("status") == "ok"

    def execute(self, sql: str) -> Dict[str, Any]:
        return self._request({"type": "SQL", "sql": sql})

    def stats(self) -> Dict[str, Any]:
        return self._request({"type": "STATS"})

    # -- Transactions ---------------------------------------------------
    def begin(self) -> int:
        resp = self._request({"type": "BEGIN"})
        return resp["txn_id"]

    def commit(self, txn_id: int) -> Dict[str, Any]:
        return self._request({"type": "COMMIT", "txn_id": txn_id})

    def rollback(self, txn_id: int) -> Dict[str, Any]:
        return self._request({"type": "ROLLBACK", "txn_id": txn_id})

    def close(self) -> None:
        self._sock.close()

    def __enter__(self) -> "NimbusClient":
        return self

    def __exit__(self, *exc) -> None:
        self.close()
