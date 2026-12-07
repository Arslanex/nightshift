"""Sipariş ve müşteri kayıtları."""
import sqlite3


def add_customer(conn: sqlite3.Connection, name: str, email: str) -> int:
    cur = conn.execute("INSERT INTO customers (name, email) VALUES (?, ?)", (name, email))
    conn.commit()
    return cur.lastrowid


def add_order(conn: sqlite3.Connection, customer_id: int, items: list[dict], discount_percent: int = 0, coupon_code: str | None = None) -> int:
    try:
        cur = conn.execute(
            "INSERT INTO orders (customer_id, discount_percent, coupon_code) VALUES (?, ?, ?)",
            (customer_id, discount_percent, coupon_code),
        )
    except sqlite3.IntegrityError as exc:
        raise ValueError(f"kupon bu müşteri tarafından zaten kullanıldı: {coupon_code}") from exc
    for item in items:
        conn.execute(
            "INSERT INTO order_items (order_id, sku, qty, unit_cents) VALUES (?, ?, ?, ?)",
            (cur.lastrowid, item["sku"], item["qty"], item["unit_cents"]),
        )
    conn.commit()
    return cur.lastrowid


def get_order_items(conn: sqlite3.Connection, order_id: int) -> list[dict]:
    rows = conn.execute("SELECT sku, qty, unit_cents FROM order_items WHERE order_id = ? ORDER BY id", (order_id,))
    return [dict(row) for row in rows]


def set_status(conn: sqlite3.Connection, order_id: int, status: str) -> None:
    conn.execute("UPDATE orders SET status = ? WHERE id = ?", (status, order_id))
    conn.commit()
