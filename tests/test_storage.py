import shutil
import tempfile
import unittest

from nimbusdb.storage.lsm_engine import LSMEngine


class TestLSMEngine(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.engine = LSMEngine(self.tmpdir, memtable_size_bytes=512)

    def tearDown(self):
        self.engine.close()
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_put_and_get(self):
        self.engine.put("a", 1)
        self.engine.put("b", "hello")
        self.assertEqual(self.engine.get("a"), 1)
        self.assertEqual(self.engine.get("b"), "hello")
        self.assertIsNone(self.engine.get("missing"))

    def test_delete(self):
        self.engine.put("k", "v")
        self.engine.delete("k")
        self.assertIsNone(self.engine.get("k"))

    def test_flush_to_sstable(self):
        for i in range(100):
            self.engine.put(f"key{i:04d}", i)
        self.assertGreater(len(self.engine.sstables), 0)
        for i in range(100):
            self.assertEqual(self.engine.get(f"key{i:04d}"), i)

    def test_overwrite_across_sstables(self):
        self.engine.put("x", "old")
        for i in range(50):
            self.engine.put(f"filler{i}", "x" * 50)
        self.engine.put("x", "new")
        self.assertEqual(self.engine.get("x"), "new")

    def test_recovery_after_restart(self):
        self.engine.put("durable", 42)
        self.engine.close()
        engine2 = LSMEngine(self.tmpdir, memtable_size_bytes=512)
        self.assertEqual(engine2.get("durable"), 42)
        engine2.close()

    def test_compaction_drops_tombstones(self):
        for i in range(80):
            self.engine.put(f"item{i}", i)
        self.engine.delete("item0")
        self.engine.compact()
        self.assertIsNone(self.engine.get("item0"))
        self.assertEqual(self.engine.get("item1"), 1)

    def test_scan_range(self):
        for i in range(10):
            self.engine.put(f"k{i}", i)
        results = self.engine.scan(start_key="k2", end_key="k5")
        keys = [k for k, _ in results]
        self.assertEqual(keys, ["k2", "k3", "k4"])


if __name__ == "__main__":
    unittest.main()
