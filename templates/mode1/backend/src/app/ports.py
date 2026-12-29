"""Dış servis sözleşmeleri. Yalnız ikinci bir uygulaması olan şey buraya girer (testteki sahte gibi).

Veritabanı için sözleşme yazılmaz; depolar ve transaction sınıfı somuttur.
"""

from abc import ABC, abstractmethod


class Mailer(ABC):
    @abstractmethod
    async def send(self, to: str, subject: str, body: str) -> None: ...
