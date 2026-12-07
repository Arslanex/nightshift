"""Makbuz: fatura kurallarıyla aynı indirim ve vergi."""
from app.services import invoices, orders, pricing


def build_receipt(customer_name: str, items: list[dict], discount_percent: float = 0) -> dict:
    subtotal = orders.subtotal(items)
    discount = pricing.percent_of(subtotal, discount_percent)
    net = subtotal - discount
    tax = pricing.percent_of(net, invoices.TAX_PERCENT)
    return {
        "customer": customer_name,
        "lines": [{**item, "line_cents": item["qty"] * item["unit_cents"]} for item in items],
        "subtotal": subtotal, "discount": discount, "tax": tax, "total": net + tax,
    }
