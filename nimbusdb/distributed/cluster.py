"""
Cluster & Replication
======================
Wires multiple `RaftNode`s together with an in-process `LocalTransport`
(useful for tests and single-machine demos of a "distributed" database),
and a `ReplicatedDB` that applies committed Raft log entries to a real
`LSMEngine`, giving you a small multi-node, fault-tolerant key-value store.

For a true multi-machine deployment, replace `LocalTransport` with a
network transport (e.g. sockets/gRPC) implementing the same interface --
`request_vote(peer_id, args)` and `append_entries(peer_id, args)`.
"""

from __future__ import annotations

import threading
from typing import Dict, List

from ..storage.lsm_engine import LSMEngine
from .raft import AppendEntriesArgs, AppendEntriesResult, RaftNode, RequestVoteArgs, RequestVoteResult


class LocalTransport:
    """Routes Raft RPCs directly between in-process RaftNode objects."""

    def __init__(self):
        self.nodes: Dict[str, RaftNode] = {}

    def register(self, node: RaftNode) -> None:
        self.nodes[node.node_id] = node
        node.transport = self

    def request_vote(self, peer_id: str, args: RequestVoteArgs) -> RequestVoteResult:
        return self.nodes[peer_id].handle_request_vote(args)

    def append_entries(self, peer_id: str, args: AppendEntriesArgs) -> AppendEntriesResult:
        return self.nodes[peer_id].handle_append_entries(args)


class ReplicatedDB:
    """A single replica: a RaftNode + its own LSM storage engine. Writes
    must be proposed through the cluster leader; once a majority commits
    the entry, `_apply` is called on every replica to update its engine."""

    def __init__(self, node_id: str, data_dir: str):
        self.node_id = node_id
        self.engine = LSMEngine(data_dir)
        self.raft = RaftNode(node_id, peer_ids=[], apply_callback=self._apply)

    def _apply(self, command: dict) -> None:
        op = command.get("op")
        if op == "PUT":
            self.engine.put(command["key"], command["value"])
        elif op == "DELETE":
            self.engine.delete(command["key"])

    def put(self, key: str, value) -> bool:
        return self.raft.propose({"op": "PUT", "key": key, "value": value})

    def delete(self, key: str) -> bool:
        return self.raft.propose({"op": "DELETE", "key": key})

    def get(self, key: str):
        """Reads are served locally (eventual / leader-local consistency
        depending on which node you call)."""
        return self.engine.get(key)


class Cluster:
    """Convenience wrapper that builds an N-node in-process Raft cluster,
    each backed by its own LSM engine under `<base_dir>/<node_id>/`."""

    def __init__(self, node_ids: List[str], base_dir: str):
        self.transport = LocalTransport()
        self.replicas: Dict[str, ReplicatedDB] = {}

        for node_id in node_ids:
            replica = ReplicatedDB(node_id, data_dir=f"{base_dir}/{node_id}")
            replica.raft.peer_ids = [n for n in node_ids if n != node_id]
            self.transport.register(replica.raft)
            self.replicas[node_id] = replica

        for replica in self.replicas.values():
            replica.raft.start()

    def leader(self) -> ReplicatedDB | None:
        for replica in self.replicas.values():
            if replica.raft.is_leader:
                return replica
        return None

    def put(self, key: str, value) -> bool:
        leader = self.leader()
        if leader is None:
            return False
        return leader.put(key, value)

    def get(self, key: str, from_node: str | None = None):
        replica = self.replicas[from_node] if from_node else (self.leader() or next(iter(self.replicas.values())))
        return replica.get(key)

    def shutdown(self) -> None:
        for replica in self.replicas.values():
            replica.raft.stop()
            replica.engine.close()
