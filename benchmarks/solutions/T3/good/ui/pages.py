"""Sayfalar."""
from ui import components

TONES = {"paid": "success", "pending": "warning", "cancelled": "danger"}


def layout(title: str, body: str) -> str:
    return f"<!doctype html><html><head><title>{components.esc(title)}</title></head><body><h1>{components.esc(title)}</h1>{body}</body></html>"


def home_page(shop_name: str) -> str:
    return layout(shop_name, "<p>Hoş geldiniz.</p>")


def orders_page(orders: list[dict]) -> str:
    if not orders:
        return layout("Orders", "<p>No orders</p>")
    rows = [
        [o["id"], o["customer"], components.badge(o["status"], TONES.get(o["status"], "neutral")), components.money(o["total_cents"])]
        for o in orders
    ]
    return layout("Orders", components.table(["No", "Müşteri", "Durum", "Tutar"], rows))
