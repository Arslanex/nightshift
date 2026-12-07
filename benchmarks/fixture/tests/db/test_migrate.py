import unittest

from app.db import migrate, repo
from app.db.connection import connect


class MigrateTests(unittest.TestCase):
    def test_migrate_creates_tables_and_is_idempotent(self):
        conn = connect()
        self.assertTrue(migrate.migrate(conn))
        self.assertEqual(migrate.migrate(conn), [])

    def test_order_roundtrip(self):
        conn = connect()
        migrate.migrate(conn)
        cid = repo.add_customer(conn, "Ada", "ada@example.com")
        oid = repo.add_order(conn, cid, [{"sku": "a", "qty": 2, "unit_cents": 500}])
        self.assertEqual(repo.get_order_items(conn, oid), [{"sku": "a", "qty": 2, "unit_cents": 500}])
