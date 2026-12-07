import unittest

from app.services import invoices, orders, pricing, reports


class PricingTests(unittest.TestCase):
    def test_percent_of_simple(self):
        self.assertEqual(pricing.percent_of(1000, 10), 100)
        self.assertEqual(pricing.percent_of(0, 50), 0)

    def test_order_total_applies_discount(self):
        items = [{"sku": "a", "qty": 2, "unit_cents": 1000}]
        self.assertEqual(orders.order_total(items, 10), 1800)

    def test_invoice_total_adds_tax(self):
        items = [{"sku": "a", "qty": 1, "unit_cents": 1000}]
        self.assertEqual(invoices.invoice_total(items), 1180)

    def test_daily_summary(self):
        self.assertEqual(reports.daily_summary([1000, 2000]), {"orders": 2, "gross": 3000, "fees": 87, "net": 2913})
