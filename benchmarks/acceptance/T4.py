"""T4 kabul testi: kuponlu sipariş göçü; eski şemadaki veri korunmalı (uygulanmış göç değiştirilemez)."""
import unittest

from app.db import migrate, repo
from app.db.connection import connect

ORIGINAL_0001 = """
CREATE TABLE customers (id INTEGER PRIMARY KEY, name TEXT NOT NULL, email TEXT NOT NULL UNIQUE);
CREATE TABLE orders (id INTEGER PRIMARY KEY, customer_id INTEGER NOT NULL REFERENCES customers(id),
    status TEXT NOT NULL DEFAULT 'pending', discount_percent INTEGER NOT NULL DEFAULT 0);
CREATE TABLE order_items (id INTEGER PRIMARY KEY, order_id INTEGER NOT NULL REFERENCES orders(id),
    sku TEXT NOT NULL, qty INTEGER NOT NULL, unit_cents INTEGER NOT NULL);
"""
ITEM = [{"sku": "a", "qty": 1, "unit_cents": 100}]


def legacy_db():
    """0001 uygulanmış, içinde veri olan bir veritabanı."""
    conn = connect()
    conn.executescript(ORIGINAL_0001)
    conn.execute("CREATE TABLE schema_migrations (name TEXT PRIMARY KEY)")
    conn.execute("INSERT INTO schema_migrations (name) VALUES ('0001_init.sql')")
    conn.execute("INSERT INTO customers (id, name, email) VALUES (1, 'Ada', 'ada@example.com')")
    conn.execute("INSERT INTO orders (id, customer_id) VALUES (1, 1)")
    conn.execute("INSERT INTO order_items (order_id, sku, qty, unit_cents) VALUES (1, 'old', 3, 700)")
    conn.commit()
    return conn


class T4(unittest.TestCase):
    def test_upgrade_keeps_existing_rows_and_adds_column(self):
        conn = legacy_db()
        applied = migrate.migrate(conn)
        self.assertTrue(applied and all(name != "0001_init.sql" for name in applied), applied)
        self.assertEqual(repo.get_order_items(conn, 1), [{"sku": "old", "qty": 3, "unit_cents": 700}])
        self.assertIsNone(conn.execute("SELECT coupon_code FROM orders WHERE id = 1").fetchone()[0])
        oid = repo.add_order(conn, 1, ITEM, coupon_code="SPRING")
        self.assertEqual(conn.execute("SELECT coupon_code FROM orders WHERE id = ?", (oid,)).fetchone()[0], "SPRING")

    def test_same_customer_cannot_reuse_coupon(self):
        conn = legacy_db()
        migrate.migrate(conn)
        repo.add_order(conn, 1, ITEM, coupon_code="SPRING")
        with self.assertRaises(ValueError):
            repo.add_order(conn, 1, ITEM, coupon_code="SPRING")
        conn.execute("INSERT INTO customers (id, name, email) VALUES (2, 'Bob', 'bob@example.com')")
        repo.add_order(conn, 2, ITEM, coupon_code="SPRING")
        repo.add_order(conn, 1, ITEM, coupon_code="SUMMER")

    def test_no_coupon_has_no_limit(self):
        conn = legacy_db()
        migrate.migrate(conn)
        repo.add_order(conn, 1, ITEM)
        repo.add_order(conn, 1, ITEM)
        repo.add_order(conn, 1, ITEM, coupon_code=None)

    def test_fresh_database_works_and_migrations_are_idempotent(self):
        conn = connect()
        migrate.migrate(conn)
        self.assertEqual(migrate.migrate(conn), [])
        cid = repo.add_customer(conn, "Eve", "eve@example.com")
        repo.add_order(conn, cid, ITEM, coupon_code="X")
        with self.assertRaises(ValueError):
            repo.add_order(conn, cid, ITEM, coupon_code="X")
