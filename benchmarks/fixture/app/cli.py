"""Komut satırı: `python3 -m app.cli total 2:1000 1:500 --discount 10`  (parça: adet:birim_kuruş)."""
import argparse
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
    total = sub.add_parser("total")
    total.add_argument("items", nargs="+")
    total.add_argument("--discount", type=float, default=0)
    args = parser.parse_args(argv)
    if args.cmd == "total":
        print(orders.order_total(parse_items(args.items), args.discount))
    return 0


if __name__ == "__main__":
    sys.exit(main())
