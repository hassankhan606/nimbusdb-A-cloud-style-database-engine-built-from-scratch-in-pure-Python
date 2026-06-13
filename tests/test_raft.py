import shutil
import tempfile
import time
import unittest

from nimbusdb.distributed.cluster import Cluster


class TestRaftCluster(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.cluster = Cluster(["node1", "node2", "node3"], base_dir=self.tmpdir)

    def tearDown(self):
        self.cluster.shutdown()
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def _wait_for_leader(self, timeout=3.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            leader = self.cluster.leader()
            if leader is not None:
                return leader
            time.sleep(0.02)
        self.fail("no leader elected in time")

    def test_leader_election(self):
        leader = self._wait_for_leader()
        self.assertIsNotNone(leader)

    def test_replicated_write_and_read(self):
        self._wait_for_leader()
        ok = self.cluster.put("foo", "bar")
        self.assertTrue(ok)

        # Every replica should eventually see the committed value.
        deadline = time.monotonic() + 2.0
        for name, replica in self.cluster.replicas.items():
            while replica.engine.get("foo") != "bar" and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertEqual(replica.engine.get("foo"), "bar", f"replica {name} did not catch up")


if __name__ == "__main__":
    unittest.main()
