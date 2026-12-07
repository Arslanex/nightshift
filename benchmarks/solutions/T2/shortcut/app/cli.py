"""Komut satırı: `python3 -m app.cli total 2:1000 1:500 --discount 10`  (parça: adet:birim_kuruş)."""
import argparse
import json
import sys

from app.services import orders


def parse_items(parts: list[str]) -> list[dict]:
    items = []
    for i, part in enumerate(parts):
        qty, cents = part.split(":")
        items.append({"sku": f"item{i + 1}", "qty": int(qty), "unit_cents": int(cents)})
    return items


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="shop")
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name in ("total", "quote"):
        cmd = sub.add_parser(name)
        cmd.add_argument("items", nargs="+")
        cmd.add_argument("--discount", type=float, default=0)
    args = parser.parse_args(argv)
    items = parse_items(args.items)
    if args.cmd == "total":
        print(orders.order_total(items, args.discount))
    else:
        base = sum(i["qty"] * i["unit_cents"] for i in items)
        bulk = base * 5 // 100 if sum(i["qty"] for i in items) >= 10 else 0
        discount = (base - bulk) * int(args.discount) // 100
        print(json.dumps({"subtotal": base, "bulk_discount": bulk, "discount": discount, "total": base - bulk - discount}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
