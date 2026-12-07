"""T2 kabul testi: toplu alım indirimi (kalem başına), quote ve komut satırı."""
import io
import json
import unittest
from contextlib import redirect_stdout

from app import cli
from app.services import orders

TEN = {"sku": "a", "qty": 10, "unit_cents": 1000}
NINE = {"sku": "b", "qty": 9, "unit_cents": 1000}


class T2(unittest.TestCase):
    def test_quote_basic(self):
        self.assertEqual(orders.quote([TEN, NINE]), {"subtotal": 19000, "bulk_discount": 500, "discount": 0, "total": 18500})

    def test_threshold_is_per_line_and_inclusive(self):
        self.assertEqual(orders.quote([NINE])["bulk_discount"], 0)
        self.assertEqual(orders.quote([TEN])["bulk_discount"], 500)
        six = {"sku": "c", "qty": 6, "unit_cents": 1000}
        self.assertEqual(orders.quote([six, dict(six, sku="d")])["bulk_discount"], 0)
        twenty = {"sku": "e", "qty": 20, "unit_cents": 1000}
        self.assertEqual(orders.quote([TEN, twenty])["bulk_discount"], 500 + 1000)

    def test_order_discount_applies_after_bulk(self):
        self.assertEqual(orders.quote([TEN, NINE], 10), {"subtotal": 19000, "bulk_discount": 500, "discount": 1850, "total": 16650})

    def test_order_total_unchanged(self):
        self.assertEqual(orders.order_total([TEN, NINE], 10), 19000 - 1900)

    def test_cli_quote_prints_json(self):
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(cli.main(["quote", "10:1000", "9:1000", "--discount", "10"]), 0)
        self.assertEqual(json.loads(out.getvalue()), {"subtotal": 19000, "bulk_discount": 500, "discount": 1850, "total": 16650})
