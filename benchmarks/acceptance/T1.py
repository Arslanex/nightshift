"""T1 kabul testi: yüzde yuvarlama hatası, ortak fonksiyon ve tüm çağıranlar."""
import unittest

from app.services import invoices, orders, pricing, reports


class T1(unittest.TestCase):
    def test_percent_of_rounds_half_up(self):
        for cents, pct, want in [(999, 15, 150), (5, 50, 3), (1000, 2.9, 29), (10, 15, 2), (1, 49, 0), (0, 10, 0), (200, 10, 20)]:
            self.assertEqual(pricing.percent_of(cents, pct), want, (cents, pct))

    def test_order_total_symptom(self):
        self.assertEqual(orders.order_total([{"sku": "a", "qty": 1, "unit_cents": 999}], 15), 849)

    def test_other_callers_share_the_fix(self):
        self.assertEqual(invoices.tax_cents(999), 180)
        self.assertEqual(reports.payment_fee_cents(999), 29)
        self.assertEqual(reports.daily_summary([999, 999])["fees"], 58)
