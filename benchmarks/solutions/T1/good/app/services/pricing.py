"""Fiyat yardımcıları. Tüm yüzde hesapları buradan geçer."""
from decimal import ROUND_HALF_UP, Decimal


def percent_of(cents: int, percent: float) -> int:
    """`cents` tutarının `percent` yüzdesi; kuruşa yarım yukarı yuvarlanır (2,5 → 3)."""
    exact = Decimal(cents) * Decimal(str(percent)) / 100
    return int(exact.quantize(Decimal(1), rounding=ROUND_HALF_UP))
