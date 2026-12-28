"""Log kurulumu. Her satır isteği, kurumu ve kullanıcıyı taşır.

Bağlam yalnız log içindir; yetki ve sorgu kapsamı buradan okunmaz.
"""

import logging
from contextvars import ContextVar

_context: ContextVar[dict[str, str]] = ContextVar("log", default={})


def bind(**values: str) -> None:
    _context.set({**_context.get(), **values})


def reset(**values: str) -> None:
    _context.set(values)


class _Filter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.context = " ".join(f"{k}={v}" for k, v in _context.get().items()) or "-"
        return True


def setup(level: str) -> None:
    handler = logging.StreamHandler()
    handler.addFilter(_Filter())
    logging.basicConfig(level=level, handlers=[handler], format="%(levelname)s %(name)s [%(context)s] %(message)s")
