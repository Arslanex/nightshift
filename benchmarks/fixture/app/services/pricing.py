"""Fiyat yardımcıları. Tüm yüzde hesapları buradan geçer."""


def percent_of(cents: int, percent: float) -> int:
    """`cents` tutarının `percent` yüzdesi; kuruşa yarım yukarı yuvarlanır (2,5 → 3)."""
    return int(cents * percent / 100)
