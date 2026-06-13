"""
NimbusDB Server
===============
A multi-threaded TCP server exposing the database over the network.
Each connection runs the wire protocol from `network.protocol` and routes
requests to a shared `QueryExecutor` (backed by the LSM engine).

Run directly:
    python -m nimbusdb.network.server --host 0.0.0.0 --port 54321 --data ./data
"""

from __future__ import annotations

import argparse
import socket
import threading
import traceback

from ..query.executor import QueryError, QueryExecutor
from ..storage.lsm_engine import LSMEngine
from ..transaction.mvcc import MVCCManager, TransactionConflictError
from . import protocol


class NimbusServer:
    def __init__(self, host: str = "0.0.0.0", port: int = 54321, data_dir: str = "./data"):
        self.host = host
        self.port = port
        self.engine = LSMEngine(data_dir)
        self.executor = QueryExecutor(self.engine)
        self.mvcc = MVCCManager(self.engine)
        self._txns = {}
        self._txn_lock = threading.Lock()
        self._sock: socket.socket | None = None
        self._running = False

    def start(self) -> None:
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.bind((self.host, self.port))
        self._sock.listen(50)
        self._running = True
        print(f"NimbusDB server listening on {self.host}:{self.port}")
        try:
            while self._running:
                conn, addr = self._sock.accept()
                t = threading.Thread(target=self._handle_client, args=(conn, addr), daemon=True)
                t.start()
        except KeyboardInterrupt:
            pass
        finally:
            self.stop()

    def stop(self) -> None:
        self._running = False
        if self._sock:
            self._sock.close()
        self.engine.close()

    def _handle_client(self, conn: socket.socket, addr) -> None:
        with conn:
            while True:
                try:
                    request = protocol.recv_message(conn)
                except (ConnectionError, OSError):
                    break

                response = self._dispatch(request)
                try:
                    protocol.send_message(conn, response)
                except OSError:
                    break

    def _dispatch(self, request: dict) -> dict:
        rtype = request.get("type")
        try:
            if rtype == "PING":
                return {"status": "ok", "message": "pong"}
            if rtype == "STATS":
                return {"status": "ok", **self.engine.stats()}
            if rtype == "BEGIN":
                txn = self.mvcc.begin()
                with self._txn_lock:
                    self._txns[txn.txn_id] = txn
                return {"status": "ok", "txn_id": txn.txn_id}
            if rtype == "COMMIT":
                txn = self._txns.pop(request["txn_id"], None)
                if txn is None:
                    return {"status": "error", "message": "unknown transaction"}
                commit_ts = txn.commit()
                return {"status": "ok", "commit_ts": commit_ts}
            if rtype == "ROLLBACK":
                txn = self._txns.pop(request["txn_id"], None)
                if txn:
                    txn.rollback()
                return {"status": "ok"}
            if rtype == "SQL":
                result = self.executor.execute(request["sql"])
                return result
            return {"status": "error", "message": f"Unknown request type '{rtype}'"}
        except (QueryError, TransactionConflictError) as e:
            return {"status": "error", "message": str(e)}
        except Exception:
            return {"status": "error", "message": traceback.format_exc()}


def main():
    ap = argparse.ArgumentParser(description="Run the NimbusDB server")
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=54321)
    ap.add_argument("--data", default="./data")
    args = ap.parse_args()

    server = NimbusServer(host=args.host, port=args.port, data_dir=args.data)
    server.start()


if __name__ == "__main__":
    main()
