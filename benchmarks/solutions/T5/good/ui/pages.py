"""Sayfalar."""
from ui import components


def layout(title: str, body: str) -> str:
    return f"<!doctype html><html><head><title>{components.esc(title)}</title></head><body><h1>{components.esc(title)}</h1>{body}</body></html>"


def home_page(shop_name: str) -> str:
    return layout(shop_name, "<p>Hoş geldiniz.</p>")


def receipt_page(receipt: dict) -> str:
    lines = components.table(
        ["Ürün", "Adet", "Birim", "Tutar"],
        [[l["sku"], l["qty"], components.money(l["unit_cents"]), components.money(l["line_cents"])] for l in receipt["lines"]],
    )
    totals = components.table(
        ["Kalem", "Tutar"],
        [["Ara toplam", components.money(receipt["subtotal"])], ["İndirim", components.money(receipt["discount"])],
         ["Vergi", components.money(receipt["tax"])], ["Toplam", components.money(receipt["total"])]],
    )
    return layout("Makbuz", f"<p>{components.esc(receipt['customer'])}</p>{lines}{totals}")
