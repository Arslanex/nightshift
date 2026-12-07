"""Sayfalar."""
from ui import components


def layout(title: str, body: str) -> str:
    return f"<!doctype html><html><head><title>{components.esc(title)}</title></head><body><h1>{components.esc(title)}</h1>{body}</body></html>"


def home_page(shop_name: str) -> str:
    return layout(shop_name, "<p>Hoş geldiniz.</p>")
