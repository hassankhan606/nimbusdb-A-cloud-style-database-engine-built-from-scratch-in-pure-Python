import shutil
import tempfile
import unittest

from nimbusdb.query.executor import QueryError, QueryExecutor
from nimbusdb.storage.lsm_engine import LSMEngine


class TestQueryLayer(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.engine = LSMEngine(self.tmpdir)
        self.exe = QueryExecutor(self.engine)

    def tearDown(self):
        self.engine.close()
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_create_table_and_insert_select(self):
        self.exe.execute("CREATE TABLE users (name, email)")
        self.exe.execute("INSERT INTO users (name, email) VALUES ('Ada', 'ada@example.com')")
        self.exe.execute("INSERT INTO users (name, email) VALUES ('Linus', 'linus@example.com')")

        result = self.exe.execute("SELECT * FROM users")
        self.assertEqual(result["count"], 2)
        names = {row["name"] for row in result["rows"]}
        self.assertEqual(names, {"Ada", "Linus"})

    def test_where_clause(self):
        self.exe.execute("CREATE TABLE users (name, age)")
        self.exe.execute("INSERT INTO users (name, age) VALUES ('Ada', 30)")
        self.exe.execute("INSERT INTO users (name, age) VALUES ('Bob', 25)")

        result = self.exe.execute("SELECT * FROM users WHERE age > 26")
        self.assertEqual(result["count"], 1)
        self.assertEqual(result["rows"][0]["name"], "Ada")

    def test_update(self):
        self.exe.execute("CREATE TABLE users (name, age)")
        self.exe.execute("INSERT INTO users (name, age) VALUES ('Ada', 30)")
        self.exe.execute("UPDATE users SET age = 31 WHERE name = 'Ada'")
        result = self.exe.execute("SELECT * FROM users WHERE name = 'Ada'")
        self.assertEqual(result["rows"][0]["age"], 31)

    def test_delete(self):
        self.exe.execute("CREATE TABLE users (name, age)")
        self.exe.execute("INSERT INTO users (name, age) VALUES ('Ada', 30)")
        self.exe.execute("DELETE FROM users WHERE name = 'Ada'")
        result = self.exe.execute("SELECT * FROM users")
        self.assertEqual(result["count"], 0)

    def test_index_lookup(self):
        self.exe.execute("CREATE TABLE users (name, age)")
        for i in range(20):
            self.exe.execute(f"INSERT INTO users (name, age) VALUES ('user{i}', {i})")
        self.exe.execute("CREATE INDEX idx_name ON users (name)")

        result = self.exe.execute("SELECT * FROM users WHERE name = 'user5'")
        self.assertEqual(result["count"], 1)
        self.assertEqual(result["rows"][0]["age"], 5)

    def test_unknown_table_raises(self):
        with self.assertRaises(QueryError):
            self.exe.execute("SELECT * FROM ghosts")


if __name__ == "__main__":
    unittest.main()
