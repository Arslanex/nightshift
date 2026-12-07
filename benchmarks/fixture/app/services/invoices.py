"""Fatura hesapları."""
from app.services import orders, pricing

TAX_PERCENT = 18


def tax_cents(net_cents: int) -> int:
    return pricing.percent_of(net_cents, TAX_PERCENT)


def invoice_total(items: list[dict], discount_percent: float = 0) -> int:
    net = orders.order_total(items, discount_percent)
    return net + tax_cents(net)
