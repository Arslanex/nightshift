"""Günlük özet ve ödeme komisyonu."""
from app.services import pricing

FEE_PERCENT = 2.9


def payment_fee_cents(total_cents: int) -> int:
    return pricing.percent_of(total_cents, FEE_PERCENT)


def daily_summary(totals: list[int]) -> dict:
    gross = sum(totals)
    fee = sum(payment_fee_cents(t) for t in totals)
    return {"orders": len(totals), "gross": gross, "fees": fee, "net": gross - fee}
