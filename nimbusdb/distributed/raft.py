"""
Raft-Lite Consensus
===================
A simplified but faithful implementation of the core Raft algorithm:
leader election (with randomized timeouts) and log replication with a
majority-commit rule. This is the same algorithm used by etcd, CockroachDB,
TiKV, and Consul to keep replicas consistent.

This implementation is transport-agnostic: nodes communicate through a
`Transport` object (see `cluster.py`), which can be:
  - an in-process `LocalTransport` (great for tests / single-machine demos)
  - a real network transport (sockets/HTTP) for a true multi-process cluster

States: FOLLOWER -> CANDIDATE -> LEADER (and back to FOLLOWER on higher term)
"""

from __future__ import annotations

import random
import threading
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Dict, List, Optional


class NodeState(Enum):
    FOLLOWER = "follower"
    CANDIDATE = "candidate"
    LEADER = "leader"


@dataclass
class LogEntry:
    term: int
    index: int
    command: Any  # e.g. {"op": "PUT", "key": ..., "value": ...}


@dataclass
class RequestVoteArgs:
    term: int
    candidate_id: str
    last_log_index: int
    last_log_term: int


@dataclass
class RequestVoteResult:
    term: int
    vote_granted: bool


@dataclass
class AppendEntriesArgs:
    term: int
    leader_id: str
    prev_log_index: int
    prev_log_term: int
    entries: List[LogEntry]
    leader_commit: int


@dataclass
class AppendEntriesResult:
    term: int
    success: bool
    match_index: int = 0


class RaftNode:
    """
    A single Raft participant. `apply_callback(command)` is invoked once
    a log entry is committed (i.e. replicated to a majority), and is where
    the state machine (our LSM engine) actually applies the write.
    """

    ELECTION_TIMEOUT_RANGE = (0.15, 0.30)  # seconds
    HEARTBEAT_INTERVAL = 0.05              # seconds

    def __init__(self, node_id: str, peer_ids: List[str], apply_callback: Callable[[Any], None]):
        self.node_id = node_id
        self.peer_ids = [p for p in peer_ids if p != node_id]
        self.apply_callback = apply_callback

        self.state = NodeState.FOLLOWER
        self.current_term = 0
        self.voted_for: Optional[str] = None
        self.log: List[LogEntry] = []

        self.commit_index = 0
        self.last_applied = 0

        # Leader-only volatile state
        self.next_index: Dict[str, int] = {}
        self.match_index: Dict[str, int] = {}

        self.transport = None  # set by Cluster
        self._lock = threading.RLock()
        self._last_heartbeat = time.monotonic()
        self._election_deadline = self._new_election_deadline()
        self._running = False
        self._thread: Optional[threading.Thread] = None

    # ------------------------------------------------------------------
    def _new_election_deadline(self) -> float:
        return time.monotonic() + random.uniform(*self.ELECTION_TIMEOUT_RANGE)

    def start(self) -> None:
        self._running = True
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running = False

    def _run_loop(self) -> None:
        while self._running:
            with self._lock:
                state = self.state
            if state == NodeState.LEADER:
                self._send_heartbeats()
                time.sleep(self.HEARTBEAT_INTERVAL)
            else:
                if time.monotonic() >= self._election_deadline:
                    self._start_election()
                time.sleep(0.01)

    # ------------------------------------------------------------------
    # Leader election
    # ------------------------------------------------------------------
    def _start_election(self) -> None:
        with self._lock:
            self.state = NodeState.CANDIDATE
            self.current_term += 1
            self.voted_for = self.node_id
            term = self.current_term
            last_index = self.log[-1].index if self.log else 0
            last_term = self.log[-1].term if self.log else 0
            self._election_deadline = self._new_election_deadline()

        votes = 1  # vote for self
        args = RequestVoteArgs(term, self.node_id, last_index, last_term)
        for peer in self.peer_ids:
            result: RequestVoteResult = self.transport.request_vote(peer, args)
            with self._lock:
                if result.term > self.current_term:
                    self._become_follower(result.term)
                    return
                if result.vote_granted and self.current_term == term:
                    votes += 1

        majority = (len(self.peer_ids) + 1) // 2 + 1
        with self._lock:
            if votes >= majority and self.state == NodeState.CANDIDATE and self.current_term == term:
                self._become_leader()

    def _become_follower(self, term: int) -> None:
        self.state = NodeState.FOLLOWER
        self.current_term = term
        self.voted_for = None
        self._election_deadline = self._new_election_deadline()

    def _become_leader(self) -> None:
        self.state = NodeState.LEADER
        next_idx = (self.log[-1].index + 1) if self.log else 1
        for peer in self.peer_ids:
            self.next_index[peer] = next_idx
            self.match_index[peer] = 0

    # ------------------------------------------------------------------
    # RPC handlers (called by transport when a peer contacts us)
    # ------------------------------------------------------------------
    def handle_request_vote(self, args: RequestVoteArgs) -> RequestVoteResult:
        with self._lock:
            if args.term < self.current_term:
                return RequestVoteResult(self.current_term, False)
            if args.term > self.current_term:
                self._become_follower(args.term)

            last_index = self.log[-1].index if self.log else 0
            last_term = self.log[-1].term if self.log else 0
            log_ok = (args.last_log_term > last_term) or (
                args.last_log_term == last_term and args.last_log_index >= last_index
            )

            if (self.voted_for in (None, args.candidate_id)) and log_ok:
                self.voted_for = args.candidate_id
                self._election_deadline = self._new_election_deadline()
                return RequestVoteResult(self.current_term, True)
            return RequestVoteResult(self.current_term, False)

    def handle_append_entries(self, args: AppendEntriesArgs) -> AppendEntriesResult:
        with self._lock:
            if args.term < self.current_term:
                return AppendEntriesResult(self.current_term, False)

            self._become_follower(args.term) if args.term > self.current_term else None
            self.state = NodeState.FOLLOWER
            self._election_deadline = self._new_election_deadline()

            # Consistency check
            if args.prev_log_index > 0:
                if len(self.log) < args.prev_log_index:
                    return AppendEntriesResult(self.current_term, False)
                if self.log[args.prev_log_index - 1].term != args.prev_log_term:
                    return AppendEntriesResult(self.current_term, False)

            # Truncate conflicting entries & append new ones
            self.log = self.log[: args.prev_log_index]
            self.log.extend(args.entries)

            if args.leader_commit > self.commit_index:
                self.commit_index = min(args.leader_commit, len(self.log))
                self._apply_committed()

            match_index = self.log[-1].index if self.log else 0
            return AppendEntriesResult(self.current_term, True, match_index)

    # ------------------------------------------------------------------
    # Leader operations
    # ------------------------------------------------------------------
    def propose(self, command: Any) -> bool:
        """Leader-only: append a command to the log and replicate it.
        Returns True once committed to a majority, False if not leader
        or replication failed to reach quorum."""
        with self._lock:
            if self.state != NodeState.LEADER:
                return False
            entry = LogEntry(term=self.current_term, index=len(self.log) + 1, command=command)
            self.log.append(entry)

        self._send_heartbeats()  # replicate immediately

        with self._lock:
            return self.commit_index >= entry.index

    def _send_heartbeats(self) -> None:
        with self._lock:
            term = self.current_term
            commit_index = self.commit_index

        acked = 1  # self
        for peer in self.peer_ids:
            with self._lock:
                next_idx = self.next_index.get(peer, len(self.log) + 1)
                prev_index = next_idx - 1
                prev_term = self.log[prev_index - 1].term if prev_index > 0 and prev_index <= len(self.log) else 0
                entries = self.log[prev_index:]

            args = AppendEntriesArgs(term, self.node_id, prev_index, prev_term, entries, commit_index)
            result: AppendEntriesResult = self.transport.append_entries(peer, args)

            with self._lock:
                if result.term > self.current_term:
                    self._become_follower(result.term)
                    return
                if result.success:
                    self.next_index[peer] = result.match_index + 1
                    self.match_index[peer] = result.match_index
                else:
                    self.next_index[peer] = max(1, self.next_index.get(peer, 1) - 1)

        # Advance commit index if a majority has replicated entry N
        with self._lock:
            if self.state != NodeState.LEADER:
                return
            for n in range(len(self.log), self.commit_index, -1):
                replicated = 1 + sum(1 for p in self.peer_ids if self.match_index.get(p, 0) >= n)
                majority = (len(self.peer_ids) + 1) // 2 + 1
                if replicated >= majority and self.log[n - 1].term == self.current_term:
                    self.commit_index = n
                    break
            self._apply_committed()

    def _apply_committed(self) -> None:
        while self.last_applied < self.commit_index:
            self.last_applied += 1
            entry = self.log[self.last_applied - 1]
            self.apply_callback(entry.command)

    # ------------------------------------------------------------------
    @property
    def is_leader(self) -> bool:
        with self._lock:
            return self.state == NodeState.LEADER
