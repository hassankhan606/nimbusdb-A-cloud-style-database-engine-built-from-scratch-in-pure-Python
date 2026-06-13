import unittest

from nimbusdb.index.btree import BTreeIndex


class TestBTreeIndex(unittest.TestCase):
    def test_insert_and_get(self):
        idx = BTreeIndex(order=4)
        idx.insert("alice", "row1")
        idx.insert("bob", "row2")
        idx.insert("alice", "row3")
        self.assertEqual(idx.get("alice"), {"row1", "row3"})
        self.assertEqual(idx.get("bob"), {"row2"})
        self.assertEqual(idx.get("missing"), set())

    def test_many_inserts_and_splits(self):
        idx = BTreeIndex(order=4)
        for i in range(200):
            idx.insert(i, f"row{i}")
        for i in range(200):
            self.assertEqual(idx.get(i), {f"row{i}"})

    def test_remove(self):
        idx = BTreeIndex(order=4)
        idx.insert("k", "row1")
        idx.insert("k", "row2")
        idx.remove("k", "row1")
        self.assertEqual(idx.get("k"), {"row2"})

    def test_range_query(self):
        idx = BTreeIndex(order=4)
        for i in range(20):
            idx.insert(i, f"row{i}")
        results = dict(idx.range_query(5, 9))
        self.assertEqual(set(results.keys()), {5, 6, 7, 8, 9})

    def test_inorder_iteration_sorted(self):
        idx = BTreeIndex(order=4)
        values = [5, 1, 9, 3, 7, 2, 8, 4, 6, 0]
        for v in values:
            idx.insert(v, f"row{v}")
        keys = [k for k, _ in idx]
        self.assertEqual(keys, sorted(values))


if __name__ == "__main__":
    unittest.main()
