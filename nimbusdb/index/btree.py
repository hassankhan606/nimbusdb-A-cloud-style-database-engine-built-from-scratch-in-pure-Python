"""
B-Tree Index
============
A B+Tree-style index used for secondary indexes (e.g. indexing a 'name' or
'email' column so equality/range queries don't require a full table scan).
Each leaf entry maps an indexed value -> set of primary keys.

Design notes (B+Tree, not a classic B-Tree):
  - Only LEAF nodes store values (sets of primary keys).
  - INTERNAL nodes store only separator keys used for routing -- this
    avoids the classic "promoted key needs a value too" bookkeeping bugs
    that plague naive B-Tree implementations, while keeping the same
    O(log n) guarantees and node-splitting behaviour real databases rely on
    (this is exactly how MySQL/InnoDB and PostgreSQL indexes are shaped).
"""

from __future__ import annotations

import bisect
from typing import Any, Iterator, List, Optional, Set, Tuple


class _BTreeNode:
    __slots__ = ("keys", "children", "values", "leaf")

    def __init__(self, leaf: bool = True):
        self.leaf = leaf
        self.keys: List[Any] = []
        self.values: List[Set[Any]] = []          # leaves only, parallel to keys
        self.children: List["_BTreeNode"] = []    # internal nodes only


class BTreeIndex:
    """A B+Tree mapping `indexed_value -> set(primary_keys)`."""

    def __init__(self, order: int = 32):
        if order < 3:
            raise ValueError("order must be >= 3")
        self.order = order  # max keys per node before splitting
        self.root = _BTreeNode(leaf=True)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def insert(self, indexed_value: Any, primary_key: Any) -> None:
        root = self.root
        if len(root.keys) == self.order - 1:
            new_root = _BTreeNode(leaf=False)
            new_root.children.append(root)
            self._split_child(new_root, 0)
            self.root = new_root
        self._insert_non_full(self.root, indexed_value, primary_key)

    def remove(self, indexed_value: Any, primary_key: Any) -> None:
        leaf, idx = self._find_leaf(self.root, indexed_value)
        if idx is not None:
            leaf.values[idx].discard(primary_key)
            if not leaf.values[idx]:
                del leaf.keys[idx]
                del leaf.values[idx]

    def get(self, indexed_value: Any) -> Set[Any]:
        leaf, idx = self._find_leaf(self.root, indexed_value)
        if idx is not None:
            return set(leaf.values[idx])
        return set()

    def range_query(self, low: Any, high: Any) -> List[Tuple[Any, Set[Any]]]:
        """Return [(indexed_value, primary_keys)] for low <= value <= high."""
        results: List[Tuple[Any, Set[Any]]] = []
        self._range_collect(self.root, low, high, results)
        return results

    def __iter__(self) -> Iterator[Tuple[Any, Set[Any]]]:
        yield from self._inorder(self.root)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------
    def _find_leaf(self, node: _BTreeNode, key: Any) -> Tuple[_BTreeNode, Optional[int]]:
        """Descend to the leaf that would contain `key`. Returns
        (leaf_node, index_in_leaf_or_None)."""
        while not node.leaf:
            i = bisect.bisect_right(node.keys, key)
            node = node.children[i]
        i = bisect.bisect_left(node.keys, key)
        if i < len(node.keys) and node.keys[i] == key:
            return node, i
        return node, None

    def _insert_non_full(self, node: _BTreeNode, key: Any, pk: Any) -> None:
        if node.leaf:
            i = bisect.bisect_left(node.keys, key)
            if i < len(node.keys) and node.keys[i] == key:
                node.values[i].add(pk)
            else:
                node.keys.insert(i, key)
                node.values.insert(i, {pk})
            return

        i = bisect.bisect_right(node.keys, key)
        if len(node.children[i].keys) == self.order - 1:
            self._split_child(node, i)
            if key > node.keys[i]:
                i += 1
        self._insert_non_full(node.children[i], key, pk)

    def _split_child(self, parent: _BTreeNode, i: int) -> None:
        order = self.order
        child = parent.children[i]
        mid = (order - 1) // 2

        new_node = _BTreeNode(leaf=child.leaf)
        if child.leaf:
            # Leaf split: both halves keep their (key, values); the first
            # key of the right half is copied up as a separator.
            new_node.keys = child.keys[mid:]
            new_node.values = child.values[mid:]
            child.keys = child.keys[:mid]
            child.values = child.values[:mid]
            separator = new_node.keys[0]
        else:
            # Internal split: the middle key moves up (not copied), since
            # internal nodes hold no values.
            new_node.keys = child.keys[mid + 1 :]
            new_node.children = child.children[mid + 1 :]
            separator = child.keys[mid]
            child.keys = child.keys[:mid]
            child.children = child.children[: mid + 1]

        parent.keys.insert(i, separator)
        parent.children.insert(i + 1, new_node)

    def _range_collect(
        self, node: _BTreeNode, low: Any, high: Any, out: List[Tuple[Any, Set[Any]]]
    ) -> None:
        if node.leaf:
            for key, values in zip(node.keys, node.values):
                if low <= key <= high:
                    out.append((key, set(values)))
            return
        for i in range(len(node.children)):
            self._range_collect(node.children[i], low, high, out)

    def _inorder(self, node: _BTreeNode) -> Iterator[Tuple[Any, Set[Any]]]:
        if node.leaf:
            for key, values in zip(node.keys, node.values):
                yield key, set(values)
            return
        for i in range(len(node.children)):
            yield from self._inorder(node.children[i])
