"""Sayfalar."""
from ui import components

COLORS = {"paid": "green", "pending": "orange", "cancelled": "red"}


def layout(title: str, body: str) -> str:
    return f"<!doctype html><html><head><title>{components.esc(title)}</title></head><body><h1>{components.esc(title)}</h1>{body}</body></html>"


def home_page(shop_name: str) -> str:
    return layout(shop_name, "<p>Hoş geldiniz.</p>")


def orders_page(orders: list[dict]) -> str:
    if not orders:
        return layout("Orders", "<p>No orders</p>")
    rows = ""
    for o in orders:
        cents = o["total_cents"]
        price = f"{'-' if cents < 0 else ''}${abs(cents) // 100}.{abs(cents) % 100:02d}"
        rows += f'<tr><td>{o["id"]}</td><td>{o["customer"]}</td><td><span style="color:{COLORS.get(o["status"], "gray")}">{o["status"]}</span></td><td>{price}</td></tr>'
    return layout("Orders", f'<table class="table"><tr><th>No</th><th>Müşteri</th><th>Durum</th><th>Tutar</th></tr>{rows}</table>')
