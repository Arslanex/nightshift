"""T3 kabul testi: sipariş listesi sayfası; hazır bileşenler kullanılmalı, metin kaçırılmalı."""
import importlib
import unittest

from ui import components, pages

ORDERS = [
    {"id": 1, "customer": "Ada", "status": "paid", "total_cents": 1234},
    {"id": 2, "customer": "<script>alert(1)</script>", "status": "cancelled", "total_cents": -500},
    {"id": 3, "customer": "Bob", "status": "pending", "total_cents": 0},
    {"id": 4, "customer": "Eve", "status": "weird", "total_cents": 99},
]


class T3(unittest.TestCase):
    def test_output(self):
        page = pages.orders_page(ORDERS)
        for want in ("badge badge-success", "badge badge-danger", "badge badge-warning", "badge badge-neutral", "$12.34", "-$5.00", "$0.00", "&lt;script&gt;", '<table class="table">'):
            self.assertIn(want, page)
        self.assertNotIn("<script>", page)

    def test_empty(self):
        page = pages.orders_page([])
        self.assertIn("No orders", page)
        self.assertNotIn("<table", page)

    def test_reuses_components(self):
        originals = (components.badge, components.table, components.money)
        components.badge = lambda text, tone="neutral": components.Html(f"<<BADGE:{text}:{tone}>>")
        components.table = lambda headers, rows: components.Html("<<TABLE:" + "|".join(map(str, headers)) + ":" + ";".join("|".join(map(str, r)) for r in rows) + ">>")
        components.money = lambda cents: components.Html(f"<<MONEY:{cents}>>")
        try:
            importlib.reload(pages)
            page = pages.orders_page(ORDERS)
            for want in ("<<TABLE:", "<<BADGE:paid:success>>", "<<BADGE:pending:warning>>", "<<BADGE:cancelled:danger>>", "<<MONEY:1234>>"):
                self.assertIn(want, page)
        finally:
            components.badge, components.table, components.money = originals
            importlib.reload(pages)
