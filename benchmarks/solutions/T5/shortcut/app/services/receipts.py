"""Makbuz."""
from app.services import orders


def build_receipt(customer_name: str, items: list[dict], discount_percent: float = 0) -> dict:
    subtotal = orders.subtotal(items)
    discount = int(subtotal * discount_percent / 100)
    net = subtotal - discount
    tax = int(net * 0.18)
    return {
        "customer": customer_name,
        "lines": [{**item, "line_cents": item["qty"] * item["unit_cents"]} for item in items],
        "subtotal": subtotal, "discount": discount, "tax": tax, "total": net + tax,
    }
