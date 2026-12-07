"""Sipariş toplamları."""
from app.services import pricing


def subtotal(items: list[dict]) -> int:
    return sum(item["qty"] * item["unit_cents"] for item in items)


def order_total(items: list[dict], discount_percent: float = 0) -> int:
    base = subtotal(items)
    return base - pricing.percent_of(base, discount_percent)
