import shutil
import tempfile
import unittest

from nimbusdb.storage.lsm_engine import LSMEngine
from nimbusdb.transaction.mvcc import MVCCManager, TransactionConflictError


class TestMVCC(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.engine = LSMEngine(self.tmpdir)
        self.mvcc = MVCCManager(self.engine)

    def tearDown(self):
        self.engine.close()
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_basic_commit(self):
        txn = self.mvcc.begin()
        txn.put("k", "v1")
        txn.commit()
        self.assertEqual(self.engine.get("k"), "v1")

    def test_snapshot_isolation(self):
        self.engine.put("k", "initial")
        txn1 = self.mvcc.begin()

        txn2 = self.mvcc.begin()
        txn2.put("k", "updated")
        txn2.commit()

        # txn1 took its snapshot before txn2 committed
        self.assertEqual(txn1.get("k"), "initial")

    def test_write_conflict_detected(self):
        self.engine.put("k", "initial")
        txn1 = self.mvcc.begin()
        txn2 = self.mvcc.begin()

        txn1.put("k", "from_txn1")
        txn2.put("k", "from_txn2")

        txn1.commit()
        with self.assertRaises(TransactionConflictError):
            txn2.commit()

    def test_rollback(self):
        txn = self.mvcc.begin()
        txn.put("k", "v")
        txn.rollback()
        self.assertIsNone(self.engine.get("k"))


if __name__ == "__main__":
    unittest.main()
