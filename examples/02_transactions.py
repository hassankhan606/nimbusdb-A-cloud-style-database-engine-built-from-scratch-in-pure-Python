"""
Example 2: MVCC Transactions (snapshot isolation)
==================================================
Run: python examples/02_transactions.py
"""

from nimbusdb import Database
from nimbusdb.transaction.mvcc import TransactionConflictError

with Database("./example_data_txn") as db:
    db.put("balance:alice", 100)
    db.put("balance:bob", 50)

    # Transfer $30 from Alice to Bob inside a transaction
    txn = db.begin()
    alice = txn.get("balance:alice")
    bob = txn.get("balance:bob")
    txn.put("balance:alice", alice - 30)
    txn.put("balance:bob", bob + 30)
    txn.commit()

    print("After transfer:")
    print("alice:", db.get("balance:alice"))
    print("bob:  ", db.get("balance:bob"))

    # Demonstrate a write-write conflict
    txn1 = db.begin()
    txn2 = db.begin()
    txn1.put("balance:alice", 999)
    txn2.put("balance:alice", 111)
    txn1.commit()
    try:
        txn2.commit()
    except TransactionConflictError as e:
        print("\nConflict detected as expected:", e)
