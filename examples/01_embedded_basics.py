"""
Example 1: Embedded usage (no server required)
================================================
Run: python examples/01_embedded_basics.py
"""

from nimbusdb import Database

with Database("./example_data_embedded") as db:
    db.execute("CREATE TABLE users (name, email, age)")
    db.execute("INSERT INTO users (name, email, age) VALUES ('Ada', 'ada@example.com', 36)")
    db.execute("INSERT INTO users (name, email, age) VALUES ('Linus', 'linus@example.com', 54)")
    db.execute("INSERT INTO users (name, email, age) VALUES ('Grace', 'grace@example.com', 60)")

    print("All users:")
    print(db.execute("SELECT * FROM users"))

    print("\nUsers older than 40:")
    print(db.execute("SELECT name, age FROM users WHERE age > 40"))

    db.execute("CREATE INDEX idx_email ON users (email)")
    print("\nLookup by indexed email:")
    print(db.execute("SELECT * FROM users WHERE email = 'ada@example.com'"))

    db.execute("UPDATE users SET age = 37 WHERE name = 'Ada'")
    db.execute("DELETE FROM users WHERE name = 'Linus'")

    print("\nAfter update + delete:")
    print(db.execute("SELECT * FROM users"))

    print("\nEngine stats:")
    print(db.stats())
