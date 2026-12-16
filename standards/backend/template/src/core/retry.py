"""
Sağlayıcı çağrısının iki standardı: Retry-After başlığı ve deneme bütçesi.

İstemci hız sınırında RateLimited(provider, retry_after=retry_after(başlık, clock.now())) yükseltir. Her dış çağrı
run_attempts ile tek noktadan geçer. Saf: saat argümanla gelir, ağ yok.
"""

import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

from app.core.errors import ProviderError, RateLimited, Unavailable

LONGEST = 10.0**9   # saniye; daha uzun değer bu sayılır


def retry_after(value: str | None, now: datetime, cap: float | None = None) -> float | None:
    """
    Başlıktan bekleme süresi (saniye). Değer saniye sayısı ("120") ya da HTTP tarihidir.
    Yoksa, okunamıyorsa ya da negatifse None; geçmiş tarih 0; cap verilirse en çok cap.
    """
    if now.tzinfo is None:
        raise ValueError("now saat dilimsiz: core.clock UTC verir")
    text = (value or "").strip()
    if not text:
        return None
    if re.fullmatch(r"[0-9]+", text):
        seconds = float(text)   # çok uzun sayı inf olur, aşağıda LONGEST'e iner
    else:
        try:
            when = parsedate_to_datetime(text)
        except (TypeError, ValueError, IndexError):
            return None
        if when is None:
            return None
        if when.tzinfo is None:   # HTTP tarihi GMT'dir; "-0000" saat dilimsiz döner
            when = when.replace(tzinfo=timezone.utc)
        seconds = max((when - now).total_seconds(), 0.0)
    return min(seconds, LONGEST if cap is None else max(float(cap), 0.0))


# Yeniden deneme sayısı. İlk çağrı buna dahil değildir.
ATTEMPT_BUDGET = {"lock": 0, "request": 1, "worker": 2}


def attempt_budget(place: str) -> int:
    """Çağrı yerinin yeniden deneme hakkı: kilit altında 0, istekte 1, worker'da 2."""
    try:
        return ATTEMPT_BUDGET[place]
    except KeyError:
        raise ValueError(f"deneme yeri yok: {place}") from None


def run_attempts(place: str, op, translate):
    """
    Tek dış çağrı noktası. op sağlayıcıyı çağırır. translate istisnayı ProviderError ailesine çevirir.
    Unavailable ve RateLimited bütçe bitene kadar yeniden denenir. Rejected ve Misconfigured ilk seferde çıkar.
    Beklenen sağlayıcı sonucu (red, başarısız iade) op'un dönüş değeridir, istisna değildir.
    """
    retries = attempt_budget(place)
    for i in range(retries + 1):
        try:
            return op()
        except Exception as exc:
            err = exc if isinstance(exc, ProviderError) else translate(exc)
            if i == retries or not isinstance(err, (Unavailable, RateLimited)):
                raise err
    raise AssertionError("deneme döngüsü")
