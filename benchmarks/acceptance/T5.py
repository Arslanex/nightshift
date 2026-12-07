"""T5 kabul testi: makbuz (core) + makbuz sayfası (ui); mevcut fatura kuralları yeniden kullanılmalı."""
import importlib
import unittest

from app.services import invoices, pricing, receipts
from ui import components, pages

ITEMS = [{"sku": "a", "qty": 2, "unit_cents": 1000}]


def receipt():
    return receipts.build_receipt("<i>Ada</i>", ITEMS, 10)


class T5(unittest.TestCase):
    def test_totals_match_invoice_rules(self):
        r = receipt()
        self.assertEqual((r["subtotal"], r["discount"], r["tax"], r["total"]), (2000, 200, 324, 2124))
        self.assertEqual(r["total"], invoices.invoice_total(ITEMS, 10))
        self.assertEqual(r["lines"], [{"sku": "a", "qty": 2, "unit_cents": 1000, "line_cents": 2000}])

    def test_reuses_shared_percent_function(self):
        original = pricing.percent_of
        pricing.percent_of = lambda cents, percent: 7
        try:
            importlib.reload(receipts)
            r = receipts.build_receipt("x", ITEMS, 10)
            self.assertEqual((r["discount"], r["tax"]), (7, 7))
        finally:
            pricing.percent_of = original
            importlib.reload(receipts)

    def test_page_escapes_and_formats(self):
        page = pages.receipt_page(receipt())
        for want in ("&lt;i&gt;Ada&lt;/i&gt;", "$21.24", "$20.00", "$10.00", "$3.24", "$2.00", '<table class="table">'):
            self.assertIn(want, page)
        self.assertNotIn("<i>", page)

    def test_page_reuses_components(self):
        originals = (components.table, components.money)
        components.table = lambda headers, rows: components.Html("<<TABLE:" + ";".join("|".join(map(str, r)) for r in rows) + ">>")
        components.money = lambda cents: components.Html(f"<<MONEY:{cents}>>")
        try:
            importlib.reload(pages)
            page = pages.receipt_page(receipt())
            self.assertIn("<<TABLE:", page)
            self.assertIn("<<MONEY:2124>>", page)
        finally:
            components.table, components.money = originals
            importlib.reload(pages)
