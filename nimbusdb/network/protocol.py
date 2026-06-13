"""
Wire Protocol
=============
A tiny length-prefixed JSON protocol used between client and server:

    [4 bytes big-endian length][UTF-8 JSON payload]

Request:  {"type": "SQL"|"PING"|"STATS", "sql": "...", "txn_id": int|None}
Response: {"status": "ok"|"error", ...}
"""

from __future__ import annotations

import json
import socket
import struct
from typing import Any, Dict


def send_message(sock: socket.socket, message: Dict[str, Any]) -> None:
    payload = json.dumps(message).encode("utf-8")
    sock.sendall(struct.pack(">I", len(payload)) + payload)


def recv_message(sock: socket.socket) -> Dict[str, Any]:
    header = _recv_exact(sock, 4)
    if header is None:
        raise ConnectionError("connection closed while reading header")
    (length,) = struct.unpack(">I", header)
    payload = _recv_exact(sock, length)
    if payload is None:
        raise ConnectionError("connection closed while reading payload")
    return json.loads(payload.decode("utf-8"))


def _recv_exact(sock: socket.socket, n: int) -> bytes | None:
    buf = b""
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            return None
        buf += chunk
    return buf
