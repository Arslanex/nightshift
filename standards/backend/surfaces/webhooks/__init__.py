"""Webhook yüzeyi: dış sağlayıcıların (ödeme, git ...) bildirimleri. Oturum ve CORS yok; imza var, hızlı 2xx döner."""

from .app import surface

__all__ = ["surface"]
