import unittest

from ui import components, pages


class ComponentTests(unittest.TestCase):
    def test_badge_escapes_text(self):
        self.assertIn("&lt;b&gt;", components.badge("<b>"))

    def test_money(self):
        self.assertEqual(components.money(1234), "$12.34")

    def test_table_escapes_cells(self):
        self.assertIn("&lt;x&gt;", components.table(["a"], [["<x>"]]))

    def test_home_page(self):
        self.assertIn("Hoş geldiniz", pages.home_page("Shop"))
