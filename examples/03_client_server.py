"""
Example 3: Client/Server mode
==============================
Terminal 1:
    python -m nimbusdb.network.server --data ./example_data_server

Terminal 2:
    python examples/03_client_server.py
"""

from nimbusdb.network.client import NimbusClient

with NimbusClient(host="127.0.0.1", port=54321) as db:
    print("Ping:", db.ping())

    db.execute("CREATE TABLE products (name, price)")
    db.execute("INSERT INTO products (name, price) VALUES ('Widget', 9.99)")
    db.execute("INSERT INTO products (name, price) VALUES ('Gadget', 19.99)")

    result = db.execute("SELECT * FROM products WHERE price < 15")
    print("Cheap products:", result)

    print("Server stats:", db.stats())
