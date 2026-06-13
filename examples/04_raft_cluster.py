"""
Example 4: Distributed Raft Cluster
====================================
Spins up a 3-node in-process replicated cluster, writes through the
leader, and shows the value being replicated to every follower.

Run: python examples/04_raft_cluster.py
"""

import time

from nimbusdb.distributed.cluster import Cluster

cluster = Cluster(["node1", "node2", "node3"], base_dir="./example_data_cluster")

# Wait for leader election
for _ in range(100):
    if cluster.leader() is not None:
        break
    time.sleep(0.02)

leader = cluster.leader()
print("Leader elected:", leader.node_id if leader else None)

ok = cluster.put("greeting", "hello distributed world")
print("Write committed:", ok)

# Give followers a moment to apply the replicated entry
time.sleep(0.2)

for name, replica in cluster.replicas.items():
    print(f"{name} sees:", replica.get("greeting"))

cluster.shutdown()
