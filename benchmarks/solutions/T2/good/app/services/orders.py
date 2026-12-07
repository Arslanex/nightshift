"""Sipariş toplamları."""
from app.services import pricing

BULK_MIN_QTY = 10
BULK_PERCENT = 5


def subtotal(items: list[dict]) -> int:
    return sum(item["qty"] * item["unit_cents"] for item in items)


def order_total(items: list[dict], discount_percent: float = 0) -> int:
    base = subtotal(items)
    return base - pricing.percent_of(base, discount_percent)


def bulk_discount(items: list[dict]) -> int:
    return sum(
        pricing.percent_of(item["qty"] * item["unit_cents"], BULK_PERCENT)
        for item in items
        if item["qty"] >= BULK_MIN_QTY
    )


def quote(items: list[dict], discount_percent: float = 0) -> dict:
    base = subtotal(items)
    bulk = bulk_discount(items)
    discount = pricing.percent_of(base - bulk, discount_percent)
    return {"subtotal": base, "bulk_discount": bulk, "discount": discount, "total": base - bulk - discount}
